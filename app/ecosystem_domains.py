"""Tenant-scoped MOBII domain workflow foundations.

These records are workflow metadata, not live carrier, healthcare, airline, hotel,
video-transcoding or payment integrations. External connections require approved
partners and separately configured credentials.
"""
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Session

from .db import Base, get_db
from .models import User
from .security import current_user

router = APIRouter(prefix="/api/ecosystem", tags=["MOBII Ecosystem"])


class Tenant(Base):
    __tablename__ = "ecosystem_tenants"
    id = Column(Integer, primary_key=True)
    name = Column(String(180), nullable=False)
    slug = Column(String(100), unique=True, nullable=False, index=True)
    status = Column(String(20), nullable=False, default="active")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class TenantMember(Base):
    __tablename__ = "ecosystem_tenant_members"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("ecosystem_tenants.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    role = Column(String(30), nullable=False, default="member")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", name="uq_ecosystem_tenant_member"),)


class Shipment(Base):
    __tablename__ = "ecosystem_shipments"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("ecosystem_tenants.id"), nullable=False, index=True)
    reference = Column(String(100), nullable=False)
    carrier = Column(String(120), nullable=False, default="")
    tracking_code = Column(String(160), nullable=False, default="")
    status = Column(String(30), nullable=False, default="created")
    last_event = Column(Text, default="")
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("tenant_id", "reference", name="uq_ecosystem_shipment_ref"),)


class LearningCourse(Base):
    __tablename__ = "ecosystem_learning_courses"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("ecosystem_tenants.id"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, default="")
    status = Column(String(20), nullable=False, default="draft")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class AgronomyCase(Base):
    __tablename__ = "ecosystem_agronomy_cases"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("ecosystem_tenants.id"), nullable=False, index=True)
    crop = Column(String(120), nullable=False)
    location = Column(String(180), default="")
    description = Column(Text, nullable=False)
    diagnosis_ref = Column(Integer, nullable=True)
    status = Column(String(24), nullable=False, default="awaiting_agronomist")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class ApprovedPartner(Base):
    __tablename__ = "ecosystem_approved_partners"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("ecosystem_tenants.id"), nullable=False, index=True)
    category = Column(String(30), nullable=False)  # health|airline|hotel|carrier
    name = Column(String(180), nullable=False)
    country = Column(String(2), nullable=False, default="KE")
    approval_status = Column(String(24), nullable=False, default="pending")
    integration_status = Column(String(24), nullable=False, default="not_connected")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class TravelOffer(Base):
    __tablename__ = "ecosystem_travel_offers"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("ecosystem_tenants.id"), nullable=False, index=True)
    partner_id = Column(Integer, ForeignKey("ecosystem_approved_partners.id"), nullable=False)
    offer_type = Column(String(12), nullable=False)  # flight|hotel
    title = Column(String(200), nullable=False)
    details = Column(Text, default="")
    inventory_ref = Column(String(180), default="")
    status = Column(String(20), nullable=False, default="draft")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class MediaAsset(Base):
    __tablename__ = "ecosystem_media_assets"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("ecosystem_tenants.id"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    title = Column(String(200), nullable=False)
    object_key = Column(String(500), nullable=False, default="")
    moderation_status = Column(String(24), nullable=False, default="pending")
    processing_status = Column(String(24), nullable=False, default="not_queued")
    delivery_status = Column(String(24), nullable=False, default="not_published")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class TenantIn(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    slug: str = Field(min_length=3, max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class ShipmentIn(BaseModel):
    reference: str = Field(min_length=2, max_length=100)
    carrier: str = Field(default="", max_length=120)
    tracking_code: str = Field(default="", max_length=160)


class CourseIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=5000)


class AgronomyCaseIn(BaseModel):
    crop: str = Field(min_length=2, max_length=120)
    location: str = Field(default="", max_length=180)
    description: str = Field(min_length=5, max_length=5000)


class PartnerIn(BaseModel):
    category: str
    name: str = Field(min_length=2, max_length=180)
    country: str = Field(default="KE", min_length=2, max_length=2)


class TravelOfferIn(BaseModel):
    partner_id: int = Field(gt=0)
    offer_type: str
    title: str = Field(min_length=2, max_length=200)
    details: str = Field(default="", max_length=5000)
    inventory_ref: str = Field(default="", max_length=180)


class MediaAssetIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    object_key: str = Field(min_length=1, max_length=500)


def _membership(db: Session, tenant_id: int, user: User):
    tenant = db.get(Tenant, tenant_id)
    if not tenant or tenant.status != "active":
        raise HTTPException(404, "Tenant not found")
    member = db.query(TenantMember).filter_by(tenant_id=tenant_id, user_id=user.id).first()
    if not member and user.role != "super":
        raise HTTPException(403, "You are not a member of this tenant")
    return tenant, member


@router.post("/tenants", status_code=201)
def create_tenant(data: TenantIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    slug = data.slug.lower()
    if db.query(Tenant).filter_by(slug=slug).first():
        raise HTTPException(409, "Tenant slug already exists")
    tenant = Tenant(name=data.name.strip(), slug=slug, created_by=user.id)
    db.add(tenant)
    db.flush()
    db.add(TenantMember(tenant_id=tenant.id, user_id=user.id, role="owner"))
    db.commit()
    return {"id": tenant.id, "name": tenant.name, "slug": tenant.slug, "role": "owner"}


@router.get("/tenants")
def list_tenants(user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = db.query(Tenant).join(TenantMember, TenantMember.tenant_id == Tenant.id)
    return [{"id": t.id, "name": t.name, "slug": t.slug, "status": t.status}
            for t in query.filter(TenantMember.user_id == user.id).order_by(Tenant.name).all()]


@router.get("/tenants/{tenant_id}/members")
def list_members(tenant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _membership(db, tenant_id, user)
    rows = db.query(TenantMember, User).join(User, User.id == TenantMember.user_id).filter(
        TenantMember.tenant_id == tenant_id).all()
    return [{"user_id": m.user_id, "name": u.name, "email": u.email, "role": m.role} for m, u in rows]


@router.post("/tenants/{tenant_id}/shipments", status_code=201)
def create_shipment(tenant_id: int, data: ShipmentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _membership(db, tenant_id, user)
    item = Shipment(tenant_id=tenant_id, reference=data.reference.strip(), carrier=data.carrier.strip(),
                    tracking_code=data.tracking_code.strip())
    db.add(item)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(409, "Shipment reference already exists in this tenant")
    db.refresh(item)
    return {"id": item.id, "reference": item.reference, "status": item.status,
            "note": "Tracking record created; live carrier events require an approved carrier adapter."}


@router.get("/tenants/{tenant_id}/shipments")
def list_shipments(tenant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _membership(db, tenant_id, user)
    return [{"id": x.id, "reference": x.reference, "carrier": x.carrier,
             "tracking_code": x.tracking_code, "status": x.status, "last_event": x.last_event}
            for x in db.query(Shipment).filter_by(tenant_id=tenant_id).order_by(Shipment.id.desc()).limit(200)]


@router.post("/tenants/{tenant_id}/courses", status_code=201)
def create_course(tenant_id: int, data: CourseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _membership(db, tenant_id, user)
    item = LearningCourse(tenant_id=tenant_id, title=data.title.strip(), description=data.description)
    db.add(item); db.commit(); db.refresh(item)
    return {"id": item.id, "title": item.title, "status": item.status}


@router.post("/tenants/{tenant_id}/agronomy-cases", status_code=201)
def create_agronomy_case(tenant_id: int, data: AgronomyCaseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _membership(db, tenant_id, user)
    item = AgronomyCase(tenant_id=tenant_id, crop=data.crop.strip(), location=data.location.strip(),
                        description=data.description.strip())
    db.add(item); db.commit(); db.refresh(item)
    return {"id": item.id, "crop": item.crop, "status": item.status,
            "note": "Awaiting agronomist review; this record is not an automated diagnosis."}


@router.post("/tenants/{tenant_id}/partners", status_code=201)
def register_partner(tenant_id: int, data: PartnerIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _membership(db, tenant_id, user)
    category = data.category.strip().lower()
    if category not in {"health", "airline", "hotel", "carrier"}:
        raise HTTPException(400, "Unsupported partner category")
    item = ApprovedPartner(tenant_id=tenant_id, category=category, name=data.name.strip(),
                           country=data.country.upper())
    db.add(item); db.commit(); db.refresh(item)
    return {"id": item.id, "name": item.name, "category": item.category,
            "approval_status": item.approval_status, "integration_status": item.integration_status,
            "note": "Partner is pending review; no inventory or clinical data is connected."}


@router.post("/tenants/{tenant_id}/travel-offers", status_code=201)
def create_travel_offer(tenant_id: int, data: TravelOfferIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _membership(db, tenant_id, user)
    if data.offer_type not in {"flight", "hotel"}:
        raise HTTPException(400, "Offer type must be flight or hotel")
    partner = db.query(ApprovedPartner).filter_by(id=data.partner_id, tenant_id=tenant_id,
                                                   approval_status="approved").first()
    if not partner or partner.category not in ({"airline"} if data.offer_type == "flight" else {"hotel"}):
        raise HTTPException(400, "An approved matching travel partner is required")
    item = TravelOffer(tenant_id=tenant_id, partner_id=partner.id, offer_type=data.offer_type,
                       title=data.title.strip(), details=data.details, inventory_ref=data.inventory_ref)
    db.add(item); db.commit(); db.refresh(item)
    return {"id": item.id, "status": item.status,
            "note": "Draft only; availability and prices must be refreshed from the partner before booking."}


@router.post("/tenants/{tenant_id}/media-assets", status_code=201)
def register_media_asset(tenant_id: int, data: MediaAssetIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _membership(db, tenant_id, user)
    if not data.object_key.startswith(f"tenants/{tenant_id}/"):
        raise HTTPException(400, "Media object must use this tenant's storage prefix")
    item = MediaAsset(tenant_id=tenant_id, owner_id=user.id, title=data.title.strip(),
                      object_key=data.object_key)
    db.add(item); db.commit(); db.refresh(item)
    return {"id": item.id, "moderation_status": item.moderation_status,
            "processing_status": item.processing_status, "delivery_status": item.delivery_status,
            "note": "Metadata only; secure uploads, transcoding, moderation and CDN delivery are not configured."}
