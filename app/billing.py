"""MOBII Billing API: tenant-scoped MOBII customer management, plans, invoices and safe router job queue.

Router jobs are dry-run only until a reviewed RouterOS/RADIUS adapter and encrypted
per-tenant credentials are configured. This module never sends commands to a live router.
"""
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel, Field
from .db import Base, engine, get_db
from .models import User, AuditLog, Escrow
from .security import current_user

router = APIRouter(prefix="/api/billing", tags=["MOBII Billing"])

class ISPTenant(Base):
    __tablename__ = "billing_isp_tenants"
    id = Column(Integer, primary_key=True)
    name = Column(String(180), nullable=False)
    slug = Column(String(80), unique=True, index=True, nullable=False)
    status = Column(String(20), default="active", nullable=False)
    currency = Column(String(5), default="KES", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class ISPMembership(Base):
    __tablename__ = "billing_isp_memberships"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("billing_isp_tenants.id"), index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    role = Column(String(30), default="isp_admin", nullable=False)
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", name="uq_billing_tenant_user"),)

class ISPCustomer(Base):
    __tablename__ = "billing_customers"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("billing_isp_tenants.id"), index=True, nullable=False)
    account_no = Column(String(40), nullable=False)
    name = Column(String(180), nullable=False)
    phone = Column(String(40), default="")
    email = Column(String(200), default="")
    service_address = Column(String(400), default="")
    status = Column(String(20), default="active")
    created_at = Column(DateTime, default=datetime.utcnow)
    __table_args__ = (UniqueConstraint("tenant_id", "account_no", name="uq_billing_customer_account"),)

class ISPPlan(Base):
    __tablename__ = "billing_plans"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("billing_isp_tenants.id"), index=True, nullable=False)
    name = Column(String(120), nullable=False)
    speed_mbps = Column(Integer, nullable=False)
    price = Column(Numeric(12, 2), nullable=False)
    cycle_days = Column(Integer, default=30)
    active = Column(Boolean, default=True)

class ISPInvoice(Base):
    __tablename__ = "billing_invoices"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("billing_isp_tenants.id"), index=True, nullable=False)
    customer_id = Column(Integer, ForeignKey("billing_customers.id"), index=True, nullable=False)
    invoice_no = Column(String(50), nullable=False)
    description = Column(String(250), default="Internet subscription")
    subtotal = Column(Numeric(12, 2), nullable=False)
    tax_rate = Column(Numeric(5, 2), default=0)
    tax_amount = Column(Numeric(12, 2), nullable=False)
    total = Column(Numeric(12, 2), nullable=False)
    due_at = Column(DateTime, nullable=False)
    status = Column(String(20), default="unpaid")
    created_at = Column(DateTime, default=datetime.utcnow)
    __table_args__ = (UniqueConstraint("tenant_id", "invoice_no", name="uq_billing_invoice_no"),)

class ISPRouter(Base):
    __tablename__ = "billing_routers"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("billing_isp_tenants.id"), index=True, nullable=False)
    name = Column(String(120), nullable=False)
    host = Column(String(255), nullable=False)
    api_port = Column(Integer, default=8728)
    platform = Column(String(30), default="mikrotik")
    enabled = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class RouterJob(Base):
    __tablename__ = "billing_router_jobs"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("billing_isp_tenants.id"), index=True, nullable=False)
    router_id = Column(Integer, ForeignKey("billing_routers.id"), index=True, nullable=False)
    customer_id = Column(Integer, ForeignKey("billing_customers.id"), nullable=True)
    action = Column(String(30), nullable=False)
    mode = Column(String(20), default="dry_run")
    status = Column(String(20), default="queued")
    detail = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def tenant_access(db: Session, user: User, tenant_id: int, roles=None):
    tenant = db.get(ISPTenant, tenant_id)
    if not tenant or tenant.status != "active":
        raise HTTPException(404, "MOBII workspace not found or inactive")
    if user.role == "super":
        return tenant
    membership = db.query(ISPMembership).filter_by(tenant_id=tenant_id, user_id=user.id).first()
    if not membership or (roles and membership.role not in roles):
        raise HTTPException(403, "You do not have access to this MOBII workspace")
    return tenant

class TenantIn(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]*$")
    owner_email: str
    currency: str = Field(default="KES", min_length=3, max_length=5)

class CustomerIn(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    account_no: str = Field(min_length=2, max_length=40)
    phone: str = ""
    email: str = ""
    service_address: str = ""

class PlanIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    speed_mbps: int = Field(gt=0, le=100000)
    price: Decimal = Field(gt=0, le=Decimal("10000000"))
    cycle_days: int = Field(default=30, gt=0, le=366)

class InvoiceIn(BaseModel):
    customer_id: int
    plan_id: int
    invoice_no: str = Field(min_length=2, max_length=50)
    tax_rate: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    due_in_days: int = Field(default=7, ge=0, le=90)

class RouterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    host: str = Field(min_length=3, max_length=255)
    api_port: int = Field(default=8728, ge=1, le=65535)
    platform: str = "mikrotik"

class RouterJobIn(BaseModel):
    router_id: int
    customer_id: int | None = None
    action: str = Field(pattern=r"^(provision|suspend|restore|disconnect|sync_status)$")

@router.post("/tenants")
def create_tenant(data: TenantIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "super":
        raise HTTPException(403, "Only MOBII Super Admin can create MOBII workspaces")
    owner = db.query(User).filter(User.email == data.owner_email.strip().lower()).first()
    if not owner:
        raise HTTPException(404, "Owner account must register in MOBII first")
    if db.query(ISPTenant).filter_by(slug=data.slug).first():
        raise HTTPException(409, "MOBII workspace slug already exists")
    tenant = ISPTenant(name=data.name.strip(), slug=data.slug, currency=data.currency.upper())
    db.add(tenant); db.flush()
    db.add(ISPMembership(tenant_id=tenant.id, user_id=owner.id, role="isp_admin"))
    db.add(AuditLog(admin_id=user.id, action="create", resource="billing_tenant", target_id=tenant.id, detail=data.slug))
    db.commit(); db.refresh(tenant)
    return {"id": tenant.id, "name": tenant.name, "slug": tenant.slug, "status": tenant.status}

@router.get("/tenants")
def list_tenants(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role == "super":
        rows = db.query(ISPTenant).order_by(ISPTenant.id.desc()).all()
    else:
        ids = [m.tenant_id for m in db.query(ISPMembership).filter_by(user_id=user.id).all()]
        rows = db.query(ISPTenant).filter(ISPTenant.id.in_(ids), ISPTenant.status == "active").all()
    return [{"id": t.id, "name": t.name, "slug": t.slug, "status": t.status, "currency": t.currency} for t in rows]

@router.post("/tenants/{tenant_id}/members")
def add_member(tenant_id: int, data: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id, ["isp_admin"])
    email = str(data.get("email", "")).strip().lower()
    role = str(data.get("role", "billing")).strip()
    if role not in ("isp_admin", "billing", "network", "support", "viewer"):
        raise HTTPException(400, "Unsupported MOBII role")
    target = db.query(User).filter_by(email=email).first()
    if not target: raise HTTPException(404, "User must register in MOBII first")
    exists = db.query(ISPMembership).filter_by(tenant_id=tenant_id, user_id=target.id).first()
    if exists: raise HTTPException(409, "User is already a member")
    db.add(ISPMembership(tenant_id=tenant_id, user_id=target.id, role=role)); db.commit()
    return {"ok": True, "user_id": target.id, "role": role}

@router.get("/customers")
def customers(tenant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id)
    return [customer_dict(x) for x in db.query(ISPCustomer).filter_by(tenant_id=tenant_id).order_by(ISPCustomer.id.desc()).limit(500)]

def customer_dict(x):
    return {"id": x.id, "account_no": x.account_no, "name": x.name, "phone": x.phone, "email": x.email,
            "service_address": x.service_address, "status": x.status, "created_at": x.created_at.isoformat()}

@router.post("/customers")
def create_customer(tenant_id: int, data: CustomerIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id, ["isp_admin", "billing", "support"])
    if db.query(ISPCustomer).filter_by(tenant_id=tenant_id, account_no=data.account_no).first():
        raise HTTPException(409, "Account number already exists in this MOBII workspace")
    item = ISPCustomer(tenant_id=tenant_id, **data.model_dump())
    db.add(item); db.commit(); db.refresh(item)
    return customer_dict(item)

@router.get("/plans")
def plans(tenant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id)
    return [{"id": p.id, "name": p.name, "speed_mbps": p.speed_mbps, "price": str(p.price), "cycle_days": p.cycle_days, "active": p.active}
            for p in db.query(ISPPlan).filter_by(tenant_id=tenant_id).order_by(ISPPlan.id.desc())]

@router.post("/plans")
def create_plan(tenant_id: int, data: PlanIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id, ["isp_admin", "billing"])
    p = ISPPlan(tenant_id=tenant_id, name=data.name, speed_mbps=data.speed_mbps, price=money(data.price), cycle_days=data.cycle_days)
    db.add(p); db.commit(); db.refresh(p)
    return {"id": p.id, "name": p.name, "speed_mbps": p.speed_mbps, "price": str(p.price), "cycle_days": p.cycle_days}

@router.post("/invoices")
def create_invoice(tenant_id: int, data: InvoiceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id, ["isp_admin", "billing"])
    customer = db.query(ISPCustomer).filter_by(id=data.customer_id, tenant_id=tenant_id).first()
    plan = db.query(ISPPlan).filter_by(id=data.plan_id, tenant_id=tenant_id, active=True).first()
    if not customer or not plan: raise HTTPException(404, "Customer or active plan not found in this MOBII workspace")
    if db.query(ISPInvoice).filter_by(tenant_id=tenant_id, invoice_no=data.invoice_no).first():
        raise HTTPException(409, "Invoice number already exists in this MOBII workspace")
    subtotal = money(plan.price)
    tax = money(subtotal * data.tax_rate / Decimal("100"))
    total = subtotal + tax
    inv = ISPInvoice(tenant_id=tenant_id, customer_id=customer.id, invoice_no=data.invoice_no,
        subtotal=subtotal, tax_rate=data.tax_rate, tax_amount=tax, total=total,
        due_at=datetime.utcnow() + timedelta(days=data.due_in_days), description=f"{plan.name} ({plan.speed_mbps} Mbps)")
    db.add(inv); db.commit(); db.refresh(inv)
    return invoice_dict(inv)

def invoice_dict(i):
    return {"id": i.id, "customer_id": i.customer_id, "invoice_no": i.invoice_no, "description": i.description,
            "subtotal": str(i.subtotal), "tax_rate": str(i.tax_rate), "tax_amount": str(i.tax_amount),
            "total": str(i.total), "due_at": i.due_at.isoformat(), "status": i.status}

@router.get("/invoices")
def invoices(tenant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id)
    return [invoice_dict(i) for i in db.query(ISPInvoice).filter_by(tenant_id=tenant_id).order_by(ISPInvoice.id.desc()).limit(500)]

@router.post("/routers")
def create_router(tenant_id: int, data: RouterIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id, ["isp_admin", "network"])
    if data.platform.lower() not in ("mikrotik", "freeradius"):
        raise HTTPException(400, "Supported adapters: mikrotik or freeradius")
    r = ISPRouter(tenant_id=tenant_id, name=data.name, host=data.host, api_port=data.api_port, platform=data.platform.lower())
    db.add(r); db.commit(); db.refresh(r)
    return {"id": r.id, "name": r.name, "host": r.host, "api_port": r.api_port, "platform": r.platform, "enabled": r.enabled}

@router.get("/routers")
def routers(tenant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id)
    return [{"id": r.id, "name": r.name, "host": r.host, "api_port": r.api_port, "platform": r.platform, "enabled": r.enabled}
            for r in db.query(ISPRouter).filter_by(tenant_id=tenant_id)]

@router.post("/router-jobs")
def create_router_job(tenant_id: int, data: RouterJobIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id, ["isp_admin", "network"])
    r = db.query(ISPRouter).filter_by(id=data.router_id, tenant_id=tenant_id).first()
    if not r: raise HTTPException(404, "Router not found in this MOBII workspace")
    if data.customer_id and not db.query(ISPCustomer).filter_by(id=data.customer_id, tenant_id=tenant_id).first():
        raise HTTPException(404, "Customer not found in this MOBII workspace")
    # Safe first release: persist a dry-run job only. No network connection or access change is made.
    job = RouterJob(tenant_id=tenant_id, router_id=r.id, customer_id=data.customer_id,
        action=data.action, mode="dry_run", status="awaiting_adapter",
        detail="Validated and queued for dry-run. Live RouterOS/RADIUS execution is disabled.")
    db.add(job); db.commit(); db.refresh(job)
    return {"id": job.id, "action": job.action, "mode": job.mode, "status": job.status, "detail": job.detail}

@router.get("/router-jobs")
def router_jobs(tenant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id)
    return [{"id": j.id, "router_id": j.router_id, "customer_id": j.customer_id, "action": j.action,
             "mode": j.mode, "status": j.status, "detail": j.detail, "created_at": j.created_at.isoformat()}
            for j in db.query(RouterJob).filter_by(tenant_id=tenant_id).order_by(RouterJob.id.desc()).limit(200)]


# Router credentials are encrypted at rest with a key held only in the host environment.
# Live device execution deliberately remains disabled; this API only stores credentials.
from cryptography.fernet import Fernet, InvalidToken
import os

class RouterSecret(Base):
    __tablename__ = "billing_router_secrets"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("billing_isp_tenants.id"), unique=True, index=True, nullable=False)
    router_id = Column(Integer, ForeignKey("billing_routers.id"), unique=True, nullable=False)
    username = Column(String(120), nullable=False)
    encrypted_password = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


def _fernet():
    key = os.getenv("MOBI_ROUTER_ENCRYPTION_KEY", "")
    if not key:
        raise HTTPException(503, "Router credential encryption is not configured. Set MOBI_ROUTER_ENCRYPTION_KEY in the hosting environment.")
    try:
        return Fernet(key.encode())
    except Exception:
        raise HTTPException(503, "MOBI_ROUTER_ENCRYPTION_KEY is invalid.")

class RouterCredentialIn(BaseModel):
    router_id: int
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=500)

@router.post("/router-credentials")
def save_router_credentials(tenant_id: int, data: RouterCredentialIn,
                            user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id, ["isp_admin", "network"])
    device = db.query(ISPRouter).filter_by(id=data.router_id, tenant_id=tenant_id).first()
    if not device:
        raise HTTPException(404, "Router not found in this MOBII workspace")
    encrypted = _fernet().encrypt(data.password.encode()).decode()
    secret = db.query(RouterSecret).filter_by(tenant_id=tenant_id, router_id=device.id).first()
    if secret:
        secret.username = data.username
        secret.encrypted_password = encrypted
        secret.updated_at = datetime.utcnow()
    else:
        db.add(RouterSecret(tenant_id=tenant_id, router_id=device.id,
                            username=data.username, encrypted_password=encrypted))
    db.add(AuditLog(admin_id=user.id, action="store_router_credential", resource="billing_router",
                    target_id=device.id, detail="Encrypted credential updated; secret value omitted"))
    db.commit()
    return {"ok": True, "router_id": device.id, "credential_saved": True,
            "live_execution_enabled": False}

@router.get("/summary")
def billing_summary(tenant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tenant_access(db, user, tenant_id)
    return {
        "customers": db.query(ISPCustomer).filter_by(tenant_id=tenant_id).count(),
        "plans": db.query(ISPPlan).filter_by(tenant_id=tenant_id, active=True).count(),
        "invoices": db.query(ISPInvoice).filter_by(tenant_id=tenant_id).count(),
        "unpaid_total": str(sum((Decimal(str(x.total)) for x in db.query(ISPInvoice).filter_by(tenant_id=tenant_id, status="unpaid").all()), Decimal("0.00"))),
        "routers": db.query(ISPRouter).filter_by(tenant_id=tenant_id).count(),
        "queued_router_jobs": db.query(RouterJob).filter_by(tenant_id=tenant_id, status="awaiting_adapter").count(),
        "live_router_execution_enabled": False
    }


@router.get("/hub-commissions")
def hub_commissions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Read-only MOBII Hub commission ledger; finance and super-admin only."""
    if user.role not in ("super", "finance"):
        raise HTTPException(403, "Only Finance or Super Admin can view MOBII Hub commission records")
    rows = db.query(Escrow).order_by(Escrow.id.desc()).limit(500).all()
    earning_states = {"funded", "delivered", "approved", "disputed", "released"}
    items = []
    gross_total = Decimal("0.00")
    commission_total = Decimal("0.00")
    provider_due_total = Decimal("0.00")
    provider_paid_total = Decimal("0.00")
    for escrow in rows:
        gross = money(escrow.amount or 0)
        commission = money(escrow.commission_amount or 0)
        provider_amount = money(escrow.payout_amount or 0)
        if escrow.status in earning_states:
            gross_total += gross
            commission_total += commission
        if escrow.status in {"funded", "delivered", "approved", "disputed"}:
            provider_due_total += provider_amount
        if escrow.status == "released":
            provider_paid_total += provider_amount
        items.append({
            "escrow_id": escrow.id,
            "booking_id": escrow.booking_id,
            "gross_amount": str(gross),
            "commission_pct": str(escrow.commission_pct or 10),
            "commission_amount": str(commission),
            "provider_amount": str(provider_amount),
            "currency": escrow.currency or "KES",
            "status": escrow.status,
            "mpesa_reference": escrow.customer_ref or "",
            "provider_payout_reference": escrow.payout_ref or "",
            "created_at": escrow.created_at.isoformat() if escrow.created_at else None,
        })
    return {
        "commission_rate_pct": 10,
        "totals": {
            "gross_collected_kes": str(money(gross_total)),
            "commission_allocated_kes": str(money(commission_total)),
            "provider_due_kes": str(money(provider_due_total)),
            "provider_paid_kes": str(money(provider_paid_total)),
        },
        "items": items,
        "live_bank_transfers_enabled": False,
        "note": "Commission figures are ledger allocations only. No automatic transfer to a bank account is performed.",
    }
