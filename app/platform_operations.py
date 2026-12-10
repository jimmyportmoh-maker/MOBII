"""Operational services: API metering, guarded API access, webhook delivery and reconciliation.

This module deliberately does not claim to provide a distributed rate limiter, production
payment custody, or regional data residency. Those require shared infrastructure and
provider contracts/configuration.
"""
from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
import csv
import io
import hmac
import ipaddress
import json
import secrets
import socket
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, UploadFile, File, Form
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import Column, Integer, String, Text, DateTime, Numeric, Boolean, ForeignKey, Index
from sqlalchemy.orm import Session

from .db import Base, get_db
from .models import User, AuditLog
from .platform_foundations import DeveloperAPIKey, EventOutbox, LedgerJournal, LedgerLine
from .security import current_user
from .ops_runtime import enforce_rate_limit, record_circuit

router = APIRouter(prefix="/api/platform/ops", tags=["MOBII Platform Operations"])


class APIUsage(Base):
    __tablename__ = "platform_api_usage"
    id = Column(Integer, primary_key=True)
    api_key_id = Column(Integer, ForeignKey("platform_api_keys.id"), nullable=False, index=True)
    tenant_id = Column(Integer, nullable=False, index=True)
    route = Column(String(200), nullable=False)
    status_code = Column(Integer, nullable=False)
    units = Column(Integer, nullable=False, default=1)
    occurred_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class WebhookDestination(Base):
    __tablename__ = "platform_webhook_destinations"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, nullable=False, index=True)
    url = Column(String(1000), nullable=False)
    secret_hash = Column(String(64), nullable=False)
    secret_ciphertext = Column(Text, nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class WebhookAttempt(Base):
    __tablename__ = "platform_webhook_attempts"
    id = Column(Integer, primary_key=True)
    destination_id = Column(Integer, ForeignKey("platform_webhook_destinations.id"), nullable=False, index=True)
    event_id = Column(Integer, ForeignKey("platform_event_outbox.id"), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="pending")
    response_code = Column(Integer, nullable=True)
    error = Column(String(500), default="")
    attempts = Column(Integer, default=0, nullable=False)
    next_attempt_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    delivered_at = Column(DateTime, nullable=True)


class CircuitState(Base):
    __tablename__ = "platform_circuit_states"
    id = Column(Integer, primary_key=True)
    dependency = Column(String(120), unique=True, nullable=False)
    state = Column(String(12), default="closed", nullable=False)
    failures = Column(Integer, default=0, nullable=False)
    opened_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class ReconciliationRun(Base):
    __tablename__ = "platform_reconciliation_runs"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, nullable=False, index=True)
    source = Column(String(80), nullable=False)
    matched = Column(Integer, nullable=False)
    unmatched_external = Column(Integer, nullable=False)
    unmatched_internal = Column(Integer, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


def staff(user: User, *roles):
    if user.role != "super" and user.role not in roles:
        raise HTTPException(403, "Insufficient permissions")


def _key_record(raw: str, db: Session):
    digest = hashlib.sha256(raw.encode()).hexdigest()
    key = db.query(DeveloperAPIKey).filter_by(key_hash=digest, active=True).first()
    if not key:
        raise HTTPException(401, "Invalid or inactive MOBII API key")
    return key


def _safe_webhook_url(url: str):
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise HTTPException(400, "Webhook URLs must use HTTPS and cannot contain embedded credentials")
    host = parsed.hostname.lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise HTTPException(400, "Local webhook destinations are not allowed")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except OSError:
        raise HTTPException(400, "Webhook hostname could not be resolved")
    if not addresses:
        raise HTTPException(400, "Webhook hostname has no addresses")
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise HTTPException(400, "Webhook destination resolves to a non-public address")
    return url


class DestinationIn(BaseModel):
    tenant_id: int = Field(gt=0)
    url: HttpUrl


class CircuitIn(BaseModel):
    dependency: str = Field(min_length=2, max_length=120)
    success: bool


class ReconcileLine(BaseModel):
    reference: str = Field(min_length=1, max_length=120)
    amount: Decimal = Field(gt=0)


class ReconcileIn(BaseModel):
    tenant_id: int = Field(gt=0)
    source: str = Field(min_length=2, max_length=80)
    lines: list[ReconcileLine] = Field(min_length=1, max_length=5000)


@router.get("/public/ping")
def metered_ping(x_mobii_api_key: str = Header(default=""), db: Session = Depends(get_db)):
    key = _key_record(x_mobii_api_key, db)
    try:
        rate = enforce_rate_limit(str(key.id), limit=60, window=60)
    except HTTPException as exc:
        if exc.status_code == 429:
            db.add(APIUsage(api_key_id=key.id, tenant_id=key.tenant_id,
                            route="/public/ping", status_code=429, units=1))
            db.commit()
        raise
    db.add(APIUsage(api_key_id=key.id, tenant_id=key.tenant_id, route="/public/ping",
                    status_code=200, units=1))
    db.commit()
    return {"ok": True, "tenant_id": key.tenant_id,
            "remaining_this_minute": rate["remaining"],
            "rate_limit_backend": rate["backend"]}


@router.get("/usage")
def usage(tenant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    staff(user, "operations", "analytics", "finance")
    since = datetime.utcnow() - timedelta(days=30)
    rows = db.query(APIUsage).filter(APIUsage.tenant_id == tenant_id,
                                    APIUsage.occurred_at >= since).all()
    totals = {}
    for item in rows:
        totals[item.status_code] = totals.get(item.status_code, 0) + item.units
    return {"tenant_id": tenant_id, "period_days": 30, "requests": len(rows),
            "by_status": totals, "metering_scope": "MOBII API-key protected routes only"}


@router.post("/webhooks/destinations")
def register_destination(data: DestinationIn, user: User = Depends(current_user),
                         db: Session = Depends(get_db)):
    staff(user, "super", "operations")
    url = _safe_webhook_url(str(data.url))
    secret = "mwh_" + secrets.token_urlsafe(32)
    # Store encrypted secret only when an application encryption key is configured.
    from cryptography.fernet import Fernet
    import os
    encryption_key = os.getenv("MOBII_WEBHOOK_ENCRYPTION_KEY", "")
    if not encryption_key:
        raise HTTPException(503, "Set MOBII_WEBHOOK_ENCRYPTION_KEY before registering webhook destinations")
    try:
        encrypted = Fernet(encryption_key.encode()).encrypt(secret.encode()).decode()
    except Exception:
        raise HTTPException(503, "MOBII_WEBHOOK_ENCRYPTION_KEY is invalid")
    item = WebhookDestination(tenant_id=data.tenant_id, url=url,
        secret_hash=hashlib.sha256(secret.encode()).hexdigest(), secret_ciphertext=encrypted,
        created_by=user.id)
    db.add(item)
    db.add(AuditLog(admin_id=user.id, action="webhook_destination_create",
                    resource="webhook_destination", detail=f"tenant={data.tenant_id};url_host={urlparse(url).hostname}"))
    db.commit()
    db.refresh(item)
    return {"id": item.id, "tenant_id": item.tenant_id, "url": item.url,
            "signing_secret": secret, "warning": "Signing secret is shown once. Store it securely."}


@router.post("/webhooks/dispatch")
def dispatch_webhooks(limit: int = 20, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    staff(user, "super", "operations")
    import os
    from cryptography.fernet import Fernet
    encryption_key = os.getenv("MOBII_WEBHOOK_ENCRYPTION_KEY", "")
    if not encryption_key:
        raise HTTPException(503, "Webhook encryption key is not configured")
    try:
        cipher = Fernet(encryption_key.encode())
    except Exception:
        raise HTTPException(503, "Webhook encryption key is invalid")
    pending = db.query(EventOutbox).filter_by(status="pending").order_by(EventOutbox.id).limit(max(1, min(limit, 100))).all()
    results = []
    for event in pending:
        destinations = db.query(WebhookDestination).filter_by(tenant_id=event.tenant_id, active=True).all()
        for destination in destinations:
            prior = db.query(WebhookAttempt).filter_by(destination_id=destination.id, event_id=event.id).first()
            if prior and (prior.status == "delivered" or prior.next_attempt_at > datetime.utcnow()):
                continue
            attempt = prior or WebhookAttempt(destination_id=destination.id, event_id=event.id)
            if not prior:
                db.add(attempt)
            attempt.attempts += 1
            try:
                secret = cipher.decrypt(destination.secret_ciphertext.encode())
                body = json.dumps({"id": event.id, "type": event.event_type,
                                   "tenant_id": event.tenant_id,
                                   "payload": json.loads(event.payload_json)},
                                  separators=(",", ":"), sort_keys=True).encode()
                signature = hmac.new(secret, body, hashlib.sha256).hexdigest()
                # Revalidate DNS immediately before each request; do not follow redirects.
                _safe_webhook_url(destination.url)
                with httpx.Client(timeout=8.0, follow_redirects=False) as client:
                    response = client.post(destination.url, content=body, headers={
                        "Content-Type": "application/json", "X-MOBII-Event": str(event.id),
                        "X-MOBII-Signature": "sha256=" + signature})
                attempt.response_code = response.status_code
                if 200 <= response.status_code < 300:
                    attempt.status = "delivered"; attempt.delivered_at = datetime.utcnow()
                    attempt.error = ""
                else:
                    attempt.status = "pending"; attempt.error = f"HTTP {response.status_code}"
                    attempt.next_attempt_at = datetime.utcnow() + timedelta(seconds=min(3600, 2 ** min(attempt.attempts, 10)))
            except Exception as exc:
                attempt.status = "pending"
                attempt.error = str(exc)[:450]
                attempt.next_attempt_at = datetime.utcnow() + timedelta(seconds=min(3600, 2 ** min(attempt.attempts, 10)))
            db.add(attempt)
            results.append({"event_id": event.id, "destination_id": destination.id,
                            "status": attempt.status, "attempts": attempt.attempts})
        db.commit()
    return {"processed": len(results), "results": results,
            "note": "Dispatch is operator-triggered. Schedule this endpoint with an authenticated worker for continuous delivery."}


@router.get("/webhooks/attempts")
def webhook_attempts(user: User = Depends(current_user), db: Session = Depends(get_db)):
    staff(user, "super", "operations")
    rows = db.query(WebhookAttempt).order_by(WebhookAttempt.id.desc()).limit(200).all()
    return [{"id": x.id, "destination_id": x.destination_id, "event_id": x.event_id,
             "status": x.status, "response_code": x.response_code, "attempts": x.attempts,
             "next_attempt_at": x.next_attempt_at.isoformat(), "error": x.error} for x in rows]


@router.post("/circuit-breaker")
def record_circuit_result(data: CircuitIn, user: User = Depends(current_user),
                          db: Session = Depends(get_db)):
    staff(user, "super", "operations")
    state = db.query(CircuitState).filter_by(dependency=data.dependency).first()
    if not state:
        state = CircuitState(dependency=data.dependency)
        db.add(state)
    now = datetime.utcnow()
    distributed = record_circuit(data.dependency, data.success)
    if data.success:
        state.failures = 0
        state.state = "closed"
        state.opened_at = None
    else:
        state.failures += 1
        if state.failures >= 5:
            state.state = "open"
            state.opened_at = now
    state.updated_at = now
    db.commit()
    return {"dependency": state.dependency, "state": state.state,
            "failures": state.failures, "opened_at": state.opened_at.isoformat() if state.opened_at else None, "distributed": distributed}


@router.get("/circuit-breaker")
def circuit_states(user: User = Depends(current_user), db: Session = Depends(get_db)):
    staff(user, "super", "operations")
    return [{"dependency": x.dependency, "state": x.state, "failures": x.failures,
             "opened_at": x.opened_at.isoformat() if x.opened_at else None}
            for x in db.query(CircuitState).order_by(CircuitState.dependency).all()]


@router.post("/reconciliation")
def reconcile(data: ReconcileIn, user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    staff(user, "super", "finance")
    external = {}
    for line in data.lines:
        if line.reference in external:
            raise HTTPException(400, f"Duplicate external reference: {line.reference}")
        amount = Decimal(str(line.amount)).quantize(Decimal("0.01"))
        if amount <= 0:
            raise HTTPException(400, "External amounts must be positive")
        external[line.reference] = amount
    journals = db.query(LedgerJournal).filter_by(tenant_id=data.tenant_id).all()
    internal = {}
    for journal in journals:
        lines = db.query(LedgerLine).filter_by(journal_id=journal.id, side="debit").all()
        internal[journal.reference] = sum((Decimal(str(line.amount)) for line in lines), Decimal("0.00"))
    matched = sum(1 for ref, amount in external.items() if internal.get(ref) == amount)
    unmatched_external = sum(1 for ref, amount in external.items() if internal.get(ref) != amount)
    unmatched_internal = sum(1 for ref, amount in internal.items() if external.get(ref) != amount)
    run = ReconciliationRun(tenant_id=data.tenant_id, source=data.source, matched=matched,
        unmatched_external=unmatched_external, unmatched_internal=unmatched_internal,
        created_by=user.id)
    db.add(run)
    db.add(AuditLog(admin_id=user.id, action="ledger_reconciliation",
        resource="reconciliation", detail=f"tenant={data.tenant_id};source={data.source};matched={matched};external_unmatched={unmatched_external};internal_unmatched={unmatched_internal}"))
    db.commit()
    return {"id": run.id, "tenant_id": data.tenant_id, "source": data.source,
            "matched": matched, "unmatched_external": unmatched_external,
            "unmatched_internal": unmatched_internal,
            "status": "matched" if not unmatched_external and not unmatched_internal else "review_required",
            "note": "Compares supplied statement rows to posted ledger debit totals; no bank/M-Pesa statement connector is configured."}


@router.post("/reconciliation/import-csv")
async def reconcile_statement_csv(
    tenant_id: int = Form(...),
    source: str = Form(...),
    statement: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Import a bank/M-Pesa CSV export with columns reference,amount for matching."""
    staff(user, "super", "finance")
    if not statement.filename.lower().endswith(".csv"):
        raise HTTPException(400, "Upload a CSV statement export.")
    raw = await statement.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, "Statement CSV must be 5 MB or smaller.")
    try:
        text_data = raw.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text_data))
        if not reader.fieldnames or not {"reference", "amount"}.issubset(
            {str(x).strip().lower() for x in reader.fieldnames}
        ):
            raise ValueError("CSV must contain reference and amount columns.")
        # Normalize header names while retaining source values.
        rows = []
        for row in reader:
            normalized = {str(k).strip().lower(): v for k, v in row.items() if k}
            reference = str(normalized.get("reference", "")).strip()
            amount = Decimal(str(normalized.get("amount", "")).replace(",", "").strip())
            if reference:
                rows.append(ReconcileLine(reference=reference, amount=amount))
        payload = ReconcileIn(tenant_id=tenant_id, source=source, lines=rows)
    except Exception as exc:
        raise HTTPException(400, "Invalid statement CSV: " + str(exc)[:200])
    return reconcile(payload, user, db)
