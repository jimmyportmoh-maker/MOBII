"""MOBII enterprise platform foundations.

This module provides guarded, additive primitives for ledger journals, idempotency,
hash-chained audit events, feature flags, API credentials, and an event outbox.
It does not move real money, certify compliance, or guarantee immutable storage:
database administrators can still alter rows, so production hardening is required.
"""
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import hmac
import json
import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, String, Text, DateTime, Numeric, Boolean, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Session

from .db import Base, get_db
from .models import User, AuditLog
from .security import current_user

router = APIRouter(prefix="/api/platform", tags=["MOBII Platform Foundations"])


class IdempotencyRecord(Base):
    __tablename__ = "platform_idempotency"
    id = Column(Integer, primary_key=True)
    scope = Column(String(100), nullable=False, index=True)
    key_hash = Column(String(64), nullable=False)
    request_hash = Column(String(64), nullable=False)
    response_json = Column(Text, nullable=False, default="{}")
    status = Column(String(20), nullable=False, default="processing")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("scope", "key_hash", name="uq_platform_idempotency_scope_key"),)


class LedgerAccount(Base):
    __tablename__ = "platform_ledger_accounts"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, nullable=False, index=True)
    code = Column(String(80), nullable=False)
    currency = Column(String(5), nullable=False, default="KES")
    name = Column(String(160), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("tenant_id", "code", "currency", name="uq_platform_ledger_account"),)


class LedgerJournal(Base):
    __tablename__ = "platform_ledger_journals"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, nullable=False, index=True)
    reference = Column(String(120), nullable=False, unique=True)
    description = Column(Text, default="")
    currency = Column(String(5), nullable=False, default="KES")
    idempotency_key = Column(String(64), nullable=False, unique=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class LedgerLine(Base):
    __tablename__ = "platform_ledger_lines"
    id = Column(Integer, primary_key=True)
    journal_id = Column(Integer, ForeignKey("platform_ledger_journals.id"), nullable=False, index=True)
    account_id = Column(Integer, ForeignKey("platform_ledger_accounts.id"), nullable=False)
    side = Column(String(6), nullable=False)
    amount = Column(Numeric(18, 2), nullable=False)


class AuditEvent(Base):
    __tablename__ = "platform_audit_events"
    id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    tenant_id = Column(Integer, nullable=True, index=True)
    action = Column(String(100), nullable=False)
    resource = Column(String(100), nullable=False)
    resource_id = Column(String(100), default="")
    before_json = Column(Text, default="{}")
    after_json = Column(Text, default="{}")
    previous_hash = Column(String(64), nullable=False)
    event_hash = Column(String(64), nullable=False, unique=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class FeatureFlag(Base):
    __tablename__ = "platform_feature_flags"
    id = Column(Integer, primary_key=True)
    key = Column(String(100), unique=True, nullable=False)
    enabled = Column(Boolean, default=False, nullable=False)
    rollout_pct = Column(Integer, default=0, nullable=False)
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class DeveloperAPIKey(Base):
    __tablename__ = "platform_api_keys"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    key_prefix = Column(String(16), nullable=False)
    key_hash = Column(String(64), nullable=False, unique=True)
    active = Column(Boolean, default=True, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class EventOutbox(Base):
    __tablename__ = "platform_event_outbox"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, nullable=True, index=True)
    event_type = Column(String(120), nullable=False)
    payload_json = Column(Text, nullable=False)
    status = Column(String(20), default="pending", nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    delivered_at = Column(DateTime, nullable=True)


def _staff(user: User, *roles):
    if user.role != "super" and user.role not in roles:
        raise HTTPException(403, "Insufficient permissions")


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _money(value) -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        raise HTTPException(400, "Invalid monetary amount")
    if not amount.is_finite() or amount <= 0:
        raise HTTPException(400, "Amount must be greater than zero")
    return amount


class AccountIn(BaseModel):
    tenant_id: int = Field(gt=0)
    code: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=160)
    currency: str = Field(default="KES", min_length=3, max_length=5)


class JournalLineIn(BaseModel):
    account_id: int
    side: str
    amount: Decimal


class JournalIn(BaseModel):
    tenant_id: int = Field(gt=0)
    reference: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=1000)
    currency: str = Field(default="KES", min_length=3, max_length=5)
    idempotency_key: str = Field(min_length=12, max_length=200)
    lines: list[JournalLineIn] = Field(min_length=2, max_length=50)


class FlagIn(BaseModel):
    enabled: bool
    rollout_pct: int = Field(default=100, ge=0, le=100)


class APIKeyIn(BaseModel):
    tenant_id: int = Field(gt=0)
    name: str = Field(min_length=2, max_length=120)


class EventIn(BaseModel):
    tenant_id: int | None = None
    event_type: str = Field(min_length=3, max_length=120)
    payload: dict


@router.get("/health")
def platform_health():
    return {
        "status": "ok",
        "capabilities": {
            "double_entry_journals": "available",
            "idempotency_records": "available",
            "hash_chained_audit": "available",
            "feature_flags": "available",
            "developer_api_keys": "issuance_only",
            "event_outbox": "queue_only",
            "external_webhook_delivery": "not_configured",
            "automated_reconciliation": "not_configured",
            "circuit_breaker": "not_configured",
            "sso": "not_configured",
            "regional_data_residency": "not_configured",
            "compliance_certifications": "not_claimed",
        },
    }


@router.post("/ledger/accounts")
def create_ledger_account(data: AccountIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _staff(user, "finance")
    code = data.code.strip().upper()
    currency = data.currency.strip().upper()
    existing = db.query(LedgerAccount).filter_by(tenant_id=data.tenant_id, code=code, currency=currency).first()
    if existing:
        raise HTTPException(409, "Ledger account already exists")
    account = LedgerAccount(tenant_id=data.tenant_id, code=code, name=data.name.strip(), currency=currency)
    db.add(account)
    db.add(AuditLog(admin_id=user.id, action="ledger_account_create", resource="ledger_account",
                    detail=f"tenant={data.tenant_id};code={code};currency={currency}"))
    db.commit()
    db.refresh(account)
    return {"id": account.id, "tenant_id": account.tenant_id, "code": account.code, "currency": account.currency}


@router.post("/ledger/journals")
def post_journal(data: JournalIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _staff(user, "finance")
    key_hash = _sha(data.idempotency_key)
    existing = db.query(LedgerJournal).filter_by(idempotency_key=key_hash).first()
    if existing:
        return {"id": existing.id, "reference": existing.reference, "status": "already_posted"}
    if db.query(LedgerJournal).filter_by(reference=data.reference).first():
        raise HTTPException(409, "Journal reference already exists")
    debit = Decimal("0.00")
    credit = Decimal("0.00")
    normalized = []
    for line in data.lines:
        side = line.side.lower()
        if side not in ("debit", "credit"):
            raise HTTPException(400, "Each line side must be debit or credit")
        amount = _money(line.amount)
        account = db.query(LedgerAccount).filter_by(
            id=line.account_id, tenant_id=data.tenant_id, currency=data.currency.upper()
        ).first()
        if not account:
            raise HTTPException(400, "Every ledger account must belong to this tenant and currency")
        debit += amount if side == "debit" else Decimal("0.00")
        credit += amount if side == "credit" else Decimal("0.00")
        normalized.append((account, side, amount))
    if debit != credit:
        raise HTTPException(400, "Journal is unbalanced: total debits must equal total credits")
    journal = LedgerJournal(tenant_id=data.tenant_id, reference=data.reference,
        description=data.description, currency=data.currency.upper(),
        idempotency_key=key_hash, created_by=user.id)
    db.add(journal)
    db.flush()
    for account, side, amount in normalized:
        db.add(LedgerLine(journal_id=journal.id, account_id=account.id, side=side, amount=amount))
    db.add(AuditLog(admin_id=user.id, action="ledger_journal_post", resource="ledger_journal",
                    target_id=journal.id, detail=f"tenant={data.tenant_id};reference={data.reference}"))
    db.commit()
    return {"id": journal.id, "reference": journal.reference, "status": "posted",
            "debits": str(debit), "credits": str(credit), "currency": journal.currency}


@router.get("/ledger/journals")
def list_journals(tenant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _staff(user, "finance")
    return [{"id": j.id, "reference": j.reference, "description": j.description,
             "currency": j.currency, "created_at": j.created_at.isoformat()}
            for j in db.query(LedgerJournal).filter_by(tenant_id=tenant_id).order_by(LedgerJournal.id.desc()).limit(500)]


@router.post("/audit/events")
def append_audit_event(body: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _staff(user, "super", "operations", "finance", "verification", "support")
    tenant_id = body.get("tenant_id")
    action = str(body.get("action", "")).strip()
    resource = str(body.get("resource", "")).strip()
    if not action or not resource:
        raise HTTPException(400, "action and resource are required")
    previous = db.query(AuditEvent).order_by(AuditEvent.id.desc()).first()
    previous_hash = previous.event_hash if previous else "0" * 64
    before = json.dumps(body.get("before", {}), sort_keys=True, separators=(",", ":"))
    after = json.dumps(body.get("after", {}), sort_keys=True, separators=(",", ":"))
    event_time = datetime.utcnow()
    timestamp = event_time.isoformat()
    material = "|".join([previous_hash, str(user.id), str(tenant_id), action, resource, before, after, timestamp])
    event_hash = _sha(material)
    event = AuditEvent(actor_id=user.id, tenant_id=tenant_id, action=action, resource=resource,
        resource_id=str(body.get("resource_id", "")), before_json=before, after_json=after,
        previous_hash=previous_hash, event_hash=event_hash, created_at=event_time)
    db.add(event)
    db.commit()
    return {"id": event.id, "event_hash": event_hash, "previous_hash": previous_hash}


@router.get("/audit/verify")
def verify_audit_chain(user: User = Depends(current_user), db: Session = Depends(get_db)):
    _staff(user, "super", "operations", "finance")
    events = db.query(AuditEvent).order_by(AuditEvent.id.asc()).all()
    previous_hash = "0" * 64
    for event in events:
        material = "|".join([previous_hash, str(event.actor_id), str(event.tenant_id),
            event.action, event.resource, event.before_json, event.after_json,
            event.created_at.isoformat()])
        if event.previous_hash != previous_hash or not hmac.compare_digest(_sha(material), event.event_hash):
            return {"valid": False, "failed_event_id": event.id}
        previous_hash = event.event_hash
    return {"valid": True, "events_checked": len(events)}


@router.put("/feature-flags/{key}")
def set_feature_flag(key: str, data: FlagIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _staff(user, "super", "operations")
    flag = db.query(FeatureFlag).filter_by(key=key).first()
    if not flag:
        flag = FeatureFlag(key=key, updated_by=user.id)
        db.add(flag)
    flag.enabled = data.enabled
    flag.rollout_pct = data.rollout_pct
    flag.updated_by = user.id
    flag.updated_at = datetime.utcnow()
    db.add(AuditLog(admin_id=user.id, action="feature_flag_update", resource="feature_flag",
                    detail=f"key={key};enabled={data.enabled};rollout={data.rollout_pct}"))
    db.commit()
    return {"key": key, "enabled": flag.enabled, "rollout_pct": flag.rollout_pct}


@router.get("/feature-flags")
def get_feature_flags(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"key": f.key, "enabled": f.enabled, "rollout_pct": f.rollout_pct}
            for f in db.query(FeatureFlag).order_by(FeatureFlag.key).all()]


@router.post("/developer-keys")
def issue_developer_key(data: APIKeyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _staff(user, "super", "operations")
    secret = "mobii_" + secrets.token_urlsafe(32)
    record = DeveloperAPIKey(tenant_id=data.tenant_id, name=data.name.strip(),
        key_prefix=secret[:14], key_hash=_sha(secret), created_by=user.id)
    db.add(record)
    db.add(AuditLog(admin_id=user.id, action="developer_api_key_issue", resource="api_key",
                    detail=f"tenant={data.tenant_id};prefix={record.key_prefix};secret_not_logged"))
    db.commit()
    return {"id": record.id, "name": record.name, "api_key": secret,
            "warning": "Copy now. The full key is shown once and cannot be retrieved."}


@router.post("/events")
def enqueue_event(data: EventIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _staff(user, "super", "operations", "finance", "support")
    event = EventOutbox(tenant_id=data.tenant_id, event_type=data.event_type,
                        payload_json=json.dumps(data.payload, sort_keys=True))
    db.add(event)
    db.commit()
    db.refresh(event)
    return {"id": event.id, "status": event.status,
            "note": "Queued only. A secured worker and registered webhook destinations are required for delivery."}
