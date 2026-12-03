import os, uuid
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from datetime import datetime
from .db import Base, engine
from pydantic import BaseModel
from sqlalchemy.orm import Session
from .db import get_db
from .models import *
from .security import current_user, require
from .superapp import UserBlock

router = APIRouter()
UPLOADS = os.path.join(os.path.dirname(__file__), "..", "private_uploads")
os.makedirs(UPLOADS, exist_ok=True)
DOC_TYPES = ["National ID", "Passport", "Selfie with ID", "Business registration", "Professional licence", "Other"]
ALLOWED, MAXB = {".pdf", ".jpg", ".jpeg", ".png"}, 8 * 1024 * 1024
PROFILE_MAXB = 100 * 1024 * 1024
SERVICE_PHOTO_MAXB = 100 * 1024 * 1024
class UserProfilePhoto(Base):
    __tablename__="mobi_user_profile_photos"
    id=Column(Integer,primary_key=True)
    user_id=Column(Integer,ForeignKey("users.id"),unique=True,index=True)
    stored_path=Column(String(400),default="")
    filename=Column(String(255),default="")
    updated_at=Column(DateTime,default=datetime.utcnow,onupdate=datetime.utcnow)

class SocialPhotoPost(Base):
    __tablename__="mobi_social_photo_posts"
    id=Column(Integer,primary_key=True)
    user_id=Column(Integer,ForeignKey("users.id"),index=True)
    caption=Column(Text,default="")
    stored_name=Column(String(120),unique=True)
    created_at=Column(DateTime,default=datetime.utcnow)
class SocialPhotoLike(Base):
    __tablename__="mobi_social_photo_likes"
    id=Column(Integer,primary_key=True)
    post_id=Column(Integer,ForeignKey("mobi_social_photo_posts.id"),index=True)
    user_id=Column(Integer,ForeignKey("users.id"),index=True)
class SocialPhotoComment(Base):
    __tablename__="mobi_social_photo_comments"
    id=Column(Integer,primary_key=True)
    post_id=Column(Integer,ForeignKey("mobi_social_photo_posts.id"),index=True)
    user_id=Column(Integer,ForeignKey("users.id"))
    body=Column(String(1000))
    created_at=Column(DateTime,default=datetime.utcnow)
class SocialMessageAttachment(Base):
    __tablename__="mobi_social_message_attachments"
    id=Column(Integer,primary_key=True)
    message_id=Column(Integer,ForeignKey("direct_messages.id"),index=True)
    uploader_id=Column(Integer,ForeignKey("users.id"))
    stored_name=Column(String(120),unique=True)
    original_name=Column(String(255))
    media_type=Column(String(100))
    size=Column(Integer,default=0)
    created_at=Column(DateTime,default=datetime.utcnow)

Base.metadata.create_all(engine)
PHOTO_DIR=os.path.join(UPLOADS,"mobi_communication_photos")
ATTACH_DIR=os.path.join(UPLOADS,"mobi_communication_attachments")
os.makedirs(PHOTO_DIR,exist_ok=True);os.makedirs(ATTACH_DIR,exist_ok=True)
PHOTO_LIMIT=12*1024*1024
ATTACH_LIMIT=15*1024*1024
PHOTO_TYPES={"image/jpeg":".jpg","image/png":".png","image/webp":".webp"}
ATTACH_TYPES={**PHOTO_TYPES,"application/pdf":".pdf","text/plain":".txt"}
def social_photo_row(p,db,u):
    owner=db.get(User,p.user_id)
    return {"id":p.id,"user_id":p.user_id,"owner_name":owner.name if owner else "Member","caption":p.caption,
        "photo_url":f"/api/social/photo-posts/{p.id}/file",
        "likes":db.query(SocialPhotoLike).filter_by(post_id=p.id).count(),
        "comments":db.query(SocialPhotoComment).filter_by(post_id=p.id).count(),
        "liked":bool(db.query(SocialPhotoLike).filter_by(post_id=p.id,user_id=u.id).first()),
        "created_at":p.created_at.isoformat() if p.created_at else ""}

def row(o): return {c.name: getattr(o, c.name) for c in o.__table__.columns if c.name != "password_hash"}
def log(db, e, u, event, note=""): db.add(EscrowEvent(escrow_id=e.id, actor_id=u.id, event=event, note=note))
def audit(db, u, action, tid, detail=""): db.add(AuditLog(admin_id=u.id, action=action, resource="escrow", target_id=tid, detail=detail))


def prov(db, u):
    p = db.query(ProviderProfile).filter_by(user_id=u.id).first()
    if not p: raise HTTPException(403, "Providers only")
    return p
GENERAL_REQUEST_MARKER = "[[MOBII_GENERAL_REQUEST]]:"


def is_general_request(booking):
    return (booking.notes or "").startswith(GENERAL_REQUEST_MARKER)


def view(db, b):
    e = db.query(Escrow).filter_by(booking_id=b.id).first(); s = db.get(Service, b.service_id)
    p = db.get(ProviderProfile, b.provider_id) if b.provider_id else None
    pu = db.get(User, p.user_id) if p else None
    payments = db.query(Payment).filter_by(booking_id=b.id).order_by(Payment.id.desc()).all()
    booking_data = row(b)
    general = is_general_request(b)
    if general:
        booking_data["notes"] = (b.notes or "")[len(GENERAL_REQUEST_MARKER):]
    return {"booking": booking_data, "escrow": row(e) if e else None,
            "service": "General service request" if general else (s.name if s else ""),
            "provider": p.business_name if p else "", "provider_phone": (p.payout_info or pu.phone or "") if p and b.status == "completed" else "",
            "payments": [row(x) for x in payments]}

@router.get("/api/me")
def me(u: User = Depends(current_user), db: Session = Depends(get_db)):
    photo = db.query(UserProfilePhoto).filter_by(user_id=u.id).first()
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role,
            "profile_photo_url": f"/api/user-photos/{u.id}" if photo and photo.stored_path else ""}

@router.post("/api/me/profile-photo")
def upload_user_profile_photo(file: UploadFile = File(...), u: User = Depends(current_user), db: Session = Depends(get_db)):
    if u.role not in {"customer", "provider"}:
        raise HTTPException(403, "Profile photos are available for customer and provider accounts.")
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in {".jpg", ".jpeg", ".png"}:
        raise HTTPException(400, "Profile photos must be JPG or PNG.")
    data = file.file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(400, "Profile photo must be 10 MB or smaller.")
    if not data:
        raise HTTPException(400, "The selected photo is empty.")
    stored = uuid.uuid4().hex + ext
    with open(os.path.join(UPLOADS, stored), "wb") as f:
        f.write(data)
    photo = db.query(UserProfilePhoto).filter_by(user_id=u.id).first()
    old_path = photo.stored_path if photo else ""
    if not photo:
        photo = UserProfilePhoto(user_id=u.id)
        db.add(photo)
    photo.stored_path = stored
    photo.filename = os.path.basename(file.filename or "profile-photo")
    db.commit()
    if old_path:
        try: os.remove(os.path.join(UPLOADS, old_path))
        except OSError: pass
    return {"ok": True, "photo_url": f"/api/user-photos/{u.id}"}

@router.get("/api/user-photos/{user_id}")
def user_profile_photo(user_id: int, db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    photo = db.query(UserProfilePhoto).filter_by(user_id=user_id).first()
    if not user or user.status != "active" or not photo or not photo.stored_path:
        raise HTTPException(404, "Profile photo not found.")
    path = os.path.join(UPLOADS, photo.stored_path)
    if not os.path.isfile(path):
        raise HTTPException(404, "Profile photo is unavailable.")
    return FileResponse(path, filename=photo.filename or "profile-photo")
@router.get("/api/services")
def services(db: Session = Depends(get_db)):
    items = db.query(Service).filter_by(active=True).all()
    result = []
    for s in items:
        item = row(s)
        category = db.get(Category, s.category_id) if s.category_id else None
        item["category_name"] = category.name if category else "Other services"
        result.append(item)
    result.sort(key=lambda x: (x["category_name"].lower(), x["name"].lower()))
    return result
@router.get("/api/escrow/instructions")
def instructions(db: Session = Depends(get_db)):
    s = db.query(Setting).filter_by(key="escrow_instructions").first(); return s.value if s else ""

# ---- Provider
@router.get("/api/provider/me")
def provider_me(u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prov(db, u)
    docs = db.query(VerificationDoc).filter_by(provider_id=p.id).all()
    jobs = db.query(Booking).filter_by(provider_id=p.id).order_by(Booking.id.desc()).all()
    offers = db.query(ProviderServiceOffer).filter_by(provider_id=p.id).all()
    usr = db.get(User, u.id)
    job_rows = []
    for b in jobs:
        item = view(db, b)
        customer = db.get(User, b.customer_id)
        item["customer_name"] = customer.name if customer else "Customer"
        item["customer_phone"] = customer.phone if customer else ""
        item["customer_email"] = customer.email if customer else ""
        job_rows.append(item)
    return {"profile": row(p), "profile_photo_url": f"/api/provider-photos/{p.id}" if p.profile_photo_path else "", "provider_details": {"name": usr.name, "email": usr.email, "phone": usr.phone}, "doc_types": DOC_TYPES, "jobs": job_rows,
            "docs": [{"id": d.id, "doc_type": d.doc_type, "filename": d.filename, "created_at": str(d.created_at)} for d in docs],
            "offers": [{"id": o.id, "service_id": o.service_id, "service": db.get(Service, o.service_id).name if db.get(Service, o.service_id) else "", "description": o.description, "photo_filename": o.photo_filename} for o in offers]}
class ProfileIn(BaseModel):
    business_name: str = ""; address: str = ""; service_area: str = ""; payout_info: str = ""; service_ids: list[int] = []
@router.patch("/api/provider/me")
def patch_me(b: ProfileIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prov(db, u)
    if p.verification_status == "approved":
        raise HTTPException(403, "Your profile is already verified. Manage your service listings below.")
    if not b.business_name.strip() or not b.address.strip() or not b.service_area.strip() or not b.payout_info.strip():
        raise HTTPException(400, "Complete business name, address, service area and payout details.")
    types = {d.doc_type for d in db.query(VerificationDoc).filter_by(provider_id=p.id)}
    if not types & {"National ID", "Passport"}:
        raise HTTPException(400, "Upload your National ID or Passport before submitting your profile.")
    p.business_name, p.address, p.service_area, p.payout_info = b.business_name.strip(), b.address.strip(), b.service_area.strip(), b.payout_info.strip()
    p.verification_status = "under_review"
    db.commit(); return row(p)


@router.post("/api/provider/profile-photo")
def upload_provider_profile_photo(file: UploadFile = File(...), u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prov(db, u)
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in {".jpg", ".jpeg", ".png"}:
        raise HTTPException(400, "Profile photos must be JPG or PNG.")
    data = file.file.read(PROFILE_MAXB + 1)
    if len(data) > PROFILE_MAXB:
        raise HTTPException(400, "Profile photo larger than 50 MB.")
    stored = uuid.uuid4().hex + ext
    with open(os.path.join(UPLOADS, stored), "wb") as f:
        f.write(data)
    old_path = p.profile_photo_path
    p.profile_photo_path = stored
    p.profile_photo_filename = os.path.basename(file.filename or "profile-photo")
    db.commit()
    if old_path:
        try: os.remove(os.path.join(UPLOADS, old_path))
        except OSError: pass
    return {"ok": True, "photo_url": f"/api/provider-photos/{p.id}"}

@router.get("/api/provider-photos/{provider_id}")
def provider_profile_photo(provider_id: int, db: Session = Depends(get_db)):
    p = db.get(ProviderProfile, provider_id)
    if not p or p.verification_status != "approved" or not p.profile_photo_path:
        raise HTTPException(404, "Provider profile photo not found")
    path = os.path.join(UPLOADS, p.profile_photo_path)
    if not os.path.isfile(path):
        raise HTTPException(404, "Provider profile photo is unavailable")
    return FileResponse(path, filename=p.profile_photo_filename or "provider-profile-photo")

@router.get("/api/service-photos/{offer_id}")
def service_photo(offer_id: int, db: Session = Depends(get_db)):
    offer = db.get(ProviderServiceOffer, offer_id)
    if not offer or not offer.photo_path:
        raise HTTPException(404, "Service photo not found")
    path = os.path.join(UPLOADS, offer.photo_path)
    if not os.path.isfile(path):
        raise HTTPException(404, "Service photo is no longer available")
    return FileResponse(path, filename=offer.photo_filename)

@router.post("/api/provider/services")
def provider_service(description: str = Form(...), file: UploadFile = File(...),
                     service_name: str = Form(""), service_id: int | None = Form(None),
                     u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prov(db, u)
    if p.verification_status != "approved": raise HTTPException(403, "Your provider profile must be approved before you can publish services.")
    title = service_name.strip()
    if service_id is None:
        if len(title) < 3: raise HTTPException(400, "Enter the name of the service you offer.")
        if len(title) > 200: raise HTTPException(400, "Service name must be 200 characters or fewer.")
        s = db.query(Service).filter(Service.active == True, Service.name.ilike(title)).first()
        if not s:
            s = Service(category_id=None, name=title, description=description.strip(),
                        provider_type="individual", booking_method="appointment",
                        location_type="physical", price_type="quotation", price=0,
                        currency="KES", commission_pct=10, active=True)
            db.add(s)
            db.flush()
    else:
        s = db.get(Service, service_id)
        if not s or not s.active: raise HTTPException(404, "This service is unavailable.")
    if len(description.strip()) < 20: raise HTTPException(400, "Describe your service in at least 20 characters.")
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in {".jpg", ".jpeg", ".png"}: raise HTTPException(400, "Service photos must be JPG or PNG.")
    data = file.file.read(MAXB + 1)
    if len(data) > MAXB: raise HTTPException(400, "Photo larger than 8 MB.")
    stored = uuid.uuid4().hex + ext
    with open(os.path.join(UPLOADS, stored), "wb") as f: f.write(data)
    offer = db.query(ProviderServiceOffer).filter_by(provider_id=p.id, service_id=s.id).first()
    if offer:
        old_path = offer.photo_path
        offer.description, offer.photo_path, offer.photo_filename = description.strip(), stored, os.path.basename(file.filename or "service-photo")
        if old_path:
            try: os.remove(os.path.join(UPLOADS, old_path))
            except OSError: pass
    else:
        db.add(ProviderServiceOffer(provider_id=p.id, service_id=s.id, description=description.strip(),
                                    photo_path=stored, photo_filename=os.path.basename(file.filename or "service-photo")))
    ids = {x for x in (p.service_ids or "").split(",") if x}
    ids.add(str(s.id)); p.service_ids = ",".join(sorted(ids, key=int))
    db.commit()
    return {"ok": True, "service_id": s.id, "service_name": s.name}

@router.post("/api/provider/documents")
def upload_doc(doc_type: str = Form(...), expires_on: str = Form(""), file: UploadFile = File(...),
               u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prov(db, u)
    if doc_type not in DOC_TYPES: raise HTTPException(400, "Unknown document type")
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED: raise HTTPException(400, "Only JPG, PNG or PDF files")
    data = file.file.read(MAXB + 1)
    if len(data) > MAXB: raise HTTPException(400, "File larger than 8 MB")
    stored = uuid.uuid4().hex + ext
    with open(os.path.join(UPLOADS, stored), "wb") as f: f.write(data)
    db.add(VerificationDoc(provider_id=p.id, doc_type=doc_type, filename=os.path.basename(file.filename), stored_path=stored, expires_on=expires_on))
    db.commit(); return {"ok": True}

# ---- Customer
@router.get("/api/providers")
def providers(service_id: int | None = None, u: User = Depends(current_user), db: Session = Depends(get_db),
              general: bool = False):
    out = []
    for p in db.query(ProviderProfile).filter_by(verification_status="approved"):
        usr = db.get(User, p.user_id)
        if not usr or usr.status != "active":
            continue
        if general:
            offers = db.query(ProviderServiceOffer).filter_by(provider_id=p.id).all()
            if not offers:
                continue
            description = " · ".join(dict.fromkeys(o.description for o in offers if o.description))
            photo_id = offers[0].id
        else:
            if service_id is None or str(service_id) not in (p.service_ids or "").split(","):
                continue
            offer = db.query(ProviderServiceOffer).filter_by(provider_id=p.id, service_id=service_id).first()
            description = offer.description if offer else ""
            photo_id = offer.id if offer else None
        ratings = db.query(Review).join(Booking, Review.booking_id == Booking.id).filter(
            Booking.provider_id == p.id, Review.hidden == False).all()
        avg = round(sum(r.rating for r in ratings) / len(ratings), 2) if ratings else 0
        out.append({"id": p.id, "business_name": p.business_name, "service_area": p.service_area,
                    "address": p.address, "description": description,
                    "photo_id": photo_id, "profile_photo_url": f"/api/provider-photos/{p.id}" if p.profile_photo_path else "", "rating": avg, "rating_count": len(ratings)})
    out.sort(key=lambda x: (x["rating_count"] > 0, x["rating"], x["rating_count"]), reverse=True)
    return out

class NewBooking(BaseModel):
    service_id: int | None = None
    scheduled_at: str = ""
    notes: str = ""

@router.post("/api/bookings")
def book(b: NewBooking, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if u.role != "customer": raise HTTPException(403, "Customers only")
    general_request = b.service_id is None
    if general_request:
        s = db.query(Service).filter_by(active=True).order_by(Service.id.asc()).first()
    else:
        s = db.get(Service, b.service_id)
    if not s or not s.active: raise HTTPException(503, "The service catalogue is currently unavailable. Please try again later.")
    if len(b.notes.strip()) < 5: raise HTTPException(400, "Please describe the service you need.")
    saved_notes = (GENERAL_REQUEST_MARKER if general_request else "") + b.notes.strip()
    o = Booking(customer_id=u.id, provider_id=None, service_id=s.id, scheduled_at=b.scheduled_at,
                notes=saved_notes, status="requested")
    db.add(o); db.commit(); db.refresh(o)
    return view(db, o)

@router.get("/api/bookings/mine")
def mine(u: User = Depends(current_user), db: Session = Depends(get_db)):
    result = []
    for b in db.query(Booking).filter_by(customer_id=u.id).order_by(Booking.id.desc()).all():
        item = view(db, b)
        if b.status == "requested" and not b.provider_id:
            item["available_providers"] = providers(None, u, db, general=True) if is_general_request(b) else providers(b.service_id, u, db)
        result.append(item)
    return result

class ProviderChoice(BaseModel): provider_id: int
@router.post("/api/bookings/{booking_id}/select-provider")
def select_provider(booking_id: int, data: ProviderChoice, u: User = Depends(current_user), db: Session = Depends(get_db)):
    b = db.get(Booking, booking_id)
    if not b or b.customer_id != u.id: raise HTTPException(404, "Request not found")
    if b.status != "requested" or b.provider_id: raise HTTPException(400, "This request is no longer awaiting provider selection.")
    p = db.get(ProviderProfile, data.provider_id)
    if not p or p.verification_status != "approved":
        raise HTTPException(400, "That provider is not currently approved.")
    if is_general_request(b):
        if not db.query(ProviderServiceOffer).filter_by(provider_id=p.id).first():
            raise HTTPException(400, "That provider has not published a service yet.")
    elif str(b.service_id) not in (p.service_ids or "").split(","):
        raise HTTPException(400, "That provider does not offer the selected service.")
    b.provider_id = p.id
    b.status = "provider_selected"
    db.commit()
    return view(db, b)

@router.post("/api/provider/bookings/{booking_id}/accept")
def accept_request(booking_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prov(db, u); b = db.get(Booking, booking_id)
    if not b or b.provider_id != p.id: raise HTTPException(404, "Request not found")
    if b.status != "provider_selected": raise HTTPException(400, "This request is no longer awaiting your response.")
    b.status = "confirmed"; db.commit(); return view(db, b)

@router.post("/api/provider/bookings/{booking_id}/decline")
def decline_request(booking_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prov(db, u); b = db.get(Booking, booking_id)
    if not b or b.provider_id != p.id: raise HTTPException(404, "Request not found")
    if b.status != "provider_selected": raise HTTPException(400, "This request is no longer awaiting your response.")
    b.provider_id = None; b.status = "requested"; db.commit(); return view(db, b)

@router.post("/api/provider/bookings/{booking_id}/complete")
def complete_request(booking_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prov(db, u); b = db.get(Booking, booking_id)
    if not b or b.provider_id != p.id: raise HTTPException(404, "Request not found")
    if b.status != "confirmed": raise HTTPException(400, "Only accepted requests can be marked complete.")
    b.status = "completed"; db.commit(); return view(db, b)

class ManualPayment(BaseModel): amount: float; receipt: str

@router.post("/api/bookings/{booking_id}/pay/send-money")
def send_money(booking_id: int, data: ManualPayment, u: User = Depends(current_user), db: Session = Depends(get_db)):
    b = db.get(Booking, booking_id)
    if not b or b.customer_id != u.id: raise HTTPException(404, "Booking not found")
    if b.status != "completed" or not b.provider_id: raise HTTPException(400, "Payment is available after the provider marks the work complete.")
    if data.amount < 1 or data.amount > 250000: raise HTTPException(400, "Enter an amount from KSh 1 to KSh 250,000.")
    receipt = data.receipt.strip().upper()
    if len(receipt) < 8 or len(receipt) > 20: raise HTTPException(400, "Enter the M-Pesa confirmation code.")
    if db.query(Payment).filter_by(reference=receipt).first(): raise HTTPException(409, "That M-Pesa code has already been submitted.")
    db.add(Payment(booking_id=b.id, method="send_money", amount=round(data.amount, 2), currency="KES", reference=receipt, status="submitted"))
    db.commit(); return {"ok": True, "status": "submitted", "message": "Payment submitted for verification. It will not show as paid until verified."}

# ---- Escrow transitions
class Ref(BaseModel): ref: str = ""; note: str = ""
def esc_for(db, eid, u, who):
    e = db.get(Escrow, eid)
    if not e: raise HTTPException(404)
    b = db.get(Booking, e.booking_id)
    if who == "customer" and b.customer_id != u.id: raise HTTPException(403)
    if who == "provider" and b.provider_id != prov(db, u).id: raise HTTPException(403)
    return e, b
def move(db, e, u, allowed, new, event, note=""):
    if e.status not in allowed: raise HTTPException(400, f"Not allowed while status is '{e.status}'")
    e.status, e.updated_at = new, datetime.utcnow(); log(db, e, u, event, note)
@router.post("/api/escrow/{eid}/pay")
def pay(eid: int, b: Ref, u: User = Depends(current_user), db: Session = Depends(get_db)):
    ref = b.ref.strip().upper(); e, _ = esc_for(db, eid, u, "customer")
    if not ref: raise HTTPException(400, "Enter the payment reference")
    if db.query(Escrow).filter(Escrow.customer_ref == ref, Escrow.id != e.id).first(): raise HTTPException(409, "That reference was already used")
    move(db, e, u, ["awaiting_payment"], "payment_submitted", "payment_submitted", ref); e.customer_ref = ref; db.commit(); return row(e)
@router.post("/api/escrow/{eid}/deliver")
def deliver(eid: int, b: Ref, u: User = Depends(current_user), db: Session = Depends(get_db)):
    e, _ = esc_for(db, eid, u, "provider"); move(db, e, u, ["funded"], "delivered", "delivered", b.note); db.commit(); return row(e)
@router.post("/api/escrow/{eid}/approve")
def approve(eid: int, b: Ref, u: User = Depends(current_user), db: Session = Depends(get_db)):
    e, _ = esc_for(db, eid, u, "customer"); move(db, e, u, ["delivered"], "approved", "customer_approved"); db.commit(); return row(e)
@router.post("/api/escrow/{eid}/dispute")
def dispute(eid: int, b: Ref, u: User = Depends(current_user), db: Session = Depends(get_db)):
    e, bk = esc_for(db, eid, u, "customer"); move(db, e, u, ["funded", "delivered"], "disputed", "disputed", b.note)
    pu = db.get(ProviderProfile, bk.provider_id)
    db.add(Complaint(raised_by=u.id, against_user=pu.user_id if pu else None, booking_id=bk.id, subject=f"Escrow dispute #{e.id}", details=b.note))
    db.commit(); return row(e)

# ---- Finance admin (manual money handling)
FIN = Depends(require("finance"))
@router.post("/api/admin/escrow/{eid}/confirm")
def confirm(eid: int, b: Ref, u: User = FIN, db: Session = Depends(get_db)):
    e = db.get(Escrow, eid)
    if not e: raise HTTPException(404)
    move(db, e, u, ["payment_submitted"], "funded", "funds_confirmed", b.note)
    bk = db.get(Booking, e.booking_id); bk.status = "confirmed"
    db.add(Payment(booking_id=bk.id, method="manual", amount=e.amount, currency=e.currency, reference=e.customer_ref, status="paid"))
    audit(db, u, "escrow_confirm", eid, e.customer_ref); db.commit(); return row(e)
@router.post("/api/admin/escrow/{eid}/reject")
def reject(eid: int, b: Ref, u: User = FIN, db: Session = Depends(get_db)):
    e = db.get(Escrow, eid)
    if not e: raise HTTPException(404)
    move(db, e, u, ["payment_submitted"], "awaiting_payment", "payment_rejected", b.note); e.customer_ref = ""
    audit(db, u, "escrow_reject", eid, b.note); db.commit(); return row(e)
@router.post("/api/admin/escrow/{eid}/release")
def release(eid: int, b: Ref, u: User = FIN, db: Session = Depends(get_db)):
    e = db.get(Escrow, eid)
    if not e: raise HTTPException(404)
    if not b.ref.strip(): raise HTTPException(400, "Enter the payout reference (M-Pesa/bank code)")
    move(db, e, u, ["approved", "delivered", "disputed"], "released", "released_to_provider", b.ref); e.payout_ref = b.ref.strip()
    db.get(Booking, e.booking_id).status = "completed"; audit(db, u, "escrow_release", eid, b.ref); db.commit(); return row(e)
@router.post("/api/admin/escrow/{eid}/refund")
def refund_escrow(eid: int, b: Ref, u: User = FIN, db: Session = Depends(get_db)):
    e = db.get(Escrow, eid)
    if not e: raise HTTPException(404)
    if not b.ref.strip(): raise HTTPException(400, "Enter the refund reference")
    move(db, e, u, ["funded", "delivered", "disputed"], "refunded", "refunded_to_customer", b.ref); e.refund_ref = b.ref.strip()
    db.get(Booking, e.booking_id).status = "cancelled"
    p = db.query(Payment).filter_by(booking_id=e.booking_id).first()
    if p: p.status = "refunded"
    audit(db, u, "escrow_refund", eid, b.ref); db.commit(); return row(e)
@router.get("/api/admin/escrow/{eid}/events")
def events(eid: int, u: User = Depends(require("finance", "support")), db: Session = Depends(get_db)):
    return [row(x) for x in db.query(EscrowEvent).filter_by(escrow_id=eid).order_by(EscrowEvent.id)]


# ---- Social discovery, organizations, messaging and marketplace
from datetime import timedelta

@router.post("/api/social/presence")
def social_presence(data:dict,u:User=Depends(current_user),db:Session=Depends(get_db)):
    u.presence_at=datetime.utcnow(); db.commit(); return {"ok":True}

@router.get("/api/social/directory")
def social_directory(u: User=Depends(current_user), db: Session=Depends(get_db)):
    people=[]
    for x in db.query(User).filter(User.status=="active", User.role.in_(["customer","provider","organization"])).all():
        if x.id==u.id: continue
        profile_photo=""
        label=x.role
        if x.role=="provider":
            pr=db.query(ProviderProfile).filter_by(user_id=x.id).first()
            if pr and pr.verification_status=="approved": profile_photo=f"/api/provider-photos/{pr.id}"
            label=pr.business_name if pr else x.name
        elif x.role=="organization":
            op=db.query(OrganizationProfile).filter_by(user_id=x.id).first()
            label=op.business_name if op else x.name
            if op and op.verification_status=="approved": profile_photo=f"/api/social/org-photo/{op.id}"
        people.append({"id":x.id,"name":x.name,"role":x.role,"label":label,"photo":profile_photo,"online":bool(x.presence_at and (datetime.utcnow()-x.presence_at).total_seconds()<120)})
    return people


@router.get("/api/social/profile/{user_id}")
def social_profile(user_id:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    target=db.get(User,user_id)
    if not target or target.status!="active": raise HTTPException(404,"Profile unavailable")
    label=target.name; photo=""; details={}
    if target.role=="provider":
        pr=db.query(ProviderProfile).filter_by(user_id=target.id).first()
        if pr:
            label=pr.business_name or target.name; details={"business_name":pr.business_name,"service_area":pr.service_area,"address":pr.address,"verification_status":pr.verification_status}
            if pr.verification_status=="approved" and pr.profile_photo_path: photo=f"/api/provider-photos/{pr.id}"
    elif target.role=="organization":
        op=db.query(OrganizationProfile).filter_by(user_id=target.id).first()
        if op: label=op.business_name or target.name; details={"business_name":op.business_name,"description":op.description,"address":op.address,"website":op.website,"verification_status":op.verification_status}
    else: details={"name":target.name}
    posts=db.query(MarketplacePost).filter_by(user_id=target.id,active=True).order_by(MarketplacePost.id.desc()).limit(100).all()
    return {"id":target.id,"name":target.name,"role":target.role,"label":label,"photo":photo,"online":bool(target.presence_at and (datetime.utcnow()-target.presence_at).total_seconds()<120),"details":details,"posts":[row(x) for x in posts]}

@router.post("/api/social/messages")
def send_message(data:dict,u:User=Depends(current_user),db:Session=Depends(get_db)):
    recipient_id=int(data.get("recipient_id",0)); body=str(data.get("body","")).strip()
    recipient=db.get(User,recipient_id)
    if not recipient or recipient.status!="active" or recipient.id==u.id: raise HTTPException(404,"Recipient not found")
    if db.query(UserBlock).filter(((UserBlock.blocker_id==u.id)&(UserBlock.blocked_id==recipient_id))|((UserBlock.blocker_id==recipient_id)&(UserBlock.blocked_id==u.id))).first(): raise HTTPException(403,"Messaging is unavailable because one account has blocked the other")
    if not body: raise HTTPException(400,"Message cannot be empty")
    msg=DirectMessage(sender_id=u.id,recipient_id=recipient_id,body=body)
    db.add(msg);db.commit();db.refresh(msg);return row(msg)

@router.get("/api/social/messages/{other_id}")
def conversation(other_id:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    if db.query(UserBlock).filter(((UserBlock.blocker_id==u.id)&(UserBlock.blocked_id==other_id))|((UserBlock.blocker_id==other_id)&(UserBlock.blocked_id==u.id))).first(): raise HTTPException(403,"Messaging is unavailable because one account has blocked the other")
    return [{**row(m),"attachments":[{"id":a.id,"name":a.original_name,"url":f"/api/social/message-attachments/{a.id}","media_type":a.media_type,"size":a.size} for a in db.query(SocialMessageAttachment).filter_by(message_id=m.id).all()]} for m in db.query(DirectMessage).filter(
        ((DirectMessage.sender_id==u.id)&(DirectMessage.recipient_id==other_id))|
        ((DirectMessage.sender_id==other_id)&(DirectMessage.recipient_id==u.id))
    ).order_by(DirectMessage.id.asc()).limit(500).all()]


@router.post("/api/social/photo-posts")
async def create_social_photo_post(file:UploadFile=File(...),caption:str=Form(""),u:User=Depends(current_user),db:Session=Depends(get_db)):
    if len(caption)>2200: raise HTTPException(400,"Caption is too long")
    typ=(file.content_type or "").lower()
    if typ not in PHOTO_TYPES: raise HTTPException(400,"Upload a JPG, PNG or WebP photo")
    name=uuid.uuid4().hex+PHOTO_TYPES[typ]; path=os.path.join(PHOTO_DIR,name); size=0
    try:
        with open(path,"wb") as out:
            while True:
                chunk=await file.read(1024*1024)
                if not chunk: break
                size+=len(chunk)
                if size>PHOTO_LIMIT: raise HTTPException(413,"Photo must be 12 MB or smaller")
                out.write(chunk)
        if not size: raise HTTPException(400,"Photo is empty")
        post=SocialPhotoPost(user_id=u.id,caption=caption.strip(),stored_name=name)
        db.add(post);db.commit();db.refresh(post);return social_photo_row(post,db,u)
    except Exception:
        if os.path.exists(path): os.remove(path)
        raise
    finally: await file.close()

@router.get("/api/social/photo-posts")
def social_photo_feed(u:User=Depends(current_user),db:Session=Depends(get_db)):
    blocked=[x.blocked_id for x in db.query(UserBlock).filter_by(blocker_id=u.id).all()]
    blocked_by=[x.blocker_id for x in db.query(UserBlock).filter_by(blocked_id=u.id).all()]
    hidden=set(blocked+blocked_by)
    posts=db.query(SocialPhotoPost).order_by(SocialPhotoPost.id.desc()).limit(100).all()
    return [social_photo_row(p,db,u) for p in posts if p.user_id not in hidden and db.get(User,p.user_id) and db.get(User,p.user_id).status=="active"]

@router.get("/api/social/photo-posts/{post_id}/file")
def social_photo_file(post_id:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    p=db.get(SocialPhotoPost,post_id)
    if not p or not db.get(User,p.user_id) or db.get(User,p.user_id).status!="active": raise HTTPException(404,"Photo not found")
    if db.query(UserBlock).filter(((UserBlock.blocker_id==u.id)&(UserBlock.blocked_id==p.user_id))|((UserBlock.blocker_id==p.user_id)&(UserBlock.blocked_id==u.id))).first(): raise HTTPException(403,"Photo unavailable")
    path=os.path.join(PHOTO_DIR,p.stored_name)
    if not os.path.isfile(path): raise HTTPException(404,"Photo file unavailable")
    ext=os.path.splitext(path)[1].lower(); media={".jpg":"image/jpeg",".png":"image/png",".webp":"image/webp"}.get(ext,"application/octet-stream")
    return FileResponse(path,media_type=media)

@router.post("/api/social/photo-posts/{post_id}/like")
def toggle_social_photo_like(post_id:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    p=db.get(SocialPhotoPost,post_id)
    if not p: raise HTTPException(404,"Post not found")
    existing=db.query(SocialPhotoLike).filter_by(post_id=post_id,user_id=u.id).first()
    if existing: db.delete(existing); liked=False
    else: db.add(SocialPhotoLike(post_id=post_id,user_id=u.id));liked=True
    db.commit()
    return {"liked":liked,"likes":db.query(SocialPhotoLike).filter_by(post_id=post_id).count()}

@router.get("/api/social/photo-posts/{post_id}/comments")
def social_photo_comments(post_id:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    if not db.get(SocialPhotoPost,post_id): raise HTTPException(404,"Post not found")
    rows=db.query(SocialPhotoComment).filter_by(post_id=post_id).order_by(SocialPhotoComment.id.asc()).limit(100).all()
    return [{"id":x.id,"user_id":x.user_id,"name":db.get(User,x.user_id).name if db.get(User,x.user_id) else "Member","body":x.body,"created_at":x.created_at.isoformat()} for x in rows]

@router.post("/api/social/photo-posts/{post_id}/comments")
def add_social_photo_comment(post_id:int,data:dict,u:User=Depends(current_user),db:Session=Depends(get_db)):
    p=db.get(SocialPhotoPost,post_id)
    body=str(data.get("body","")).strip()
    if not p: raise HTTPException(404,"Post not found")
    if not body or len(body)>1000: raise HTTPException(400,"Comment must be 1 to 1,000 characters")
    item=SocialPhotoComment(post_id=post_id,user_id=u.id,body=body);db.add(item);db.commit();db.refresh(item)
    return {"id":item.id,"user_id":u.id,"name":u.name,"body":body,"created_at":item.created_at.isoformat()}

@router.post("/api/social/messages/{other_id}/attachment")
async def send_message_attachment(other_id:int,file:UploadFile=File(...),caption:str=Form(""),u:User=Depends(current_user),db:Session=Depends(get_db)):
    recipient=db.get(User,other_id)
    if not recipient or recipient.status!="active" or recipient.id==u.id: raise HTTPException(404,"Recipient not found")
    if db.query(UserBlock).filter(((UserBlock.blocker_id==u.id)&(UserBlock.blocked_id==other_id))|((UserBlock.blocker_id==other_id)&(UserBlock.blocked_id==u.id))).first(): raise HTTPException(403,"Messaging is unavailable because one account has blocked the other")
    typ=(file.content_type or "").lower()
    if typ not in ATTACH_TYPES: raise HTTPException(400,"Allowed attachments: photos, PDF and text files")
    name=uuid.uuid4().hex+ATTACH_TYPES[typ];path=os.path.join(ATTACH_DIR,name);size=0
    try:
        with open(path,"wb") as out:
            while True:
                chunk=await file.read(1024*1024)
                if not chunk: break
                size+=len(chunk)
                if size>ATTACH_LIMIT: raise HTTPException(413,"Attachment must be 15 MB or smaller")
                out.write(chunk)
        if not size: raise HTTPException(400,"Attachment is empty")
        msg=DirectMessage(sender_id=u.id,recipient_id=other_id,body=caption.strip() or "Attachment")
        db.add(msg);db.flush()
        attachment=SocialMessageAttachment(message_id=msg.id,uploader_id=u.id,stored_name=name,original_name=(file.filename or "attachment")[:255],media_type=typ,size=size)
        db.add(attachment);db.commit();db.refresh(msg)
        return {"message":row(msg),"attachment":{"id":attachment.id,"name":attachment.original_name,"url":f"/api/social/message-attachments/{attachment.id}","media_type":typ,"size":size}}
    except Exception:
        if os.path.exists(path): os.remove(path)
        raise
    finally: await file.close()

@router.get("/api/social/message-attachments/{attachment_id}")
def get_message_attachment(attachment_id:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    a=db.get(SocialMessageAttachment,attachment_id)
    if not a: raise HTTPException(404,"Attachment not found")
    msg=db.get(DirectMessage,a.message_id)
    if not msg or u.id not in (msg.sender_id,msg.recipient_id): raise HTTPException(403,"Attachment access denied")
    if db.query(UserBlock).filter(((UserBlock.blocker_id==msg.sender_id)&(UserBlock.blocked_id==msg.recipient_id))|((UserBlock.blocker_id==msg.recipient_id)&(UserBlock.blocked_id==msg.sender_id))).first(): raise HTTPException(403,"Attachment unavailable")
    path=os.path.join(ATTACH_DIR,a.stored_name)
    if not os.path.isfile(path): raise HTTPException(404,"Attachment file unavailable")
    return FileResponse(path,media_type=a.media_type,filename=a.original_name,content_disposition_type="attachment")


@router.post("/api/social/posts")
def social_post(data:dict,u:User=Depends(current_user),db:Session=Depends(get_db)):
    title=str(data.get("title","")).strip(); description=str(data.get("description","")).strip()
    if len(title)<2 or len(description)<5: raise HTTPException(400,"Add a title and description")
    post=MarketplacePost(user_id=u.id,title=title,description=description,price=max(0,float(data.get("price",0))),kind=str(data.get("kind","service"))[:30])
    db.add(post);db.commit();db.refresh(post);return row(post)

@router.get("/api/social/posts")
def social_posts(u:User=Depends(current_user),db:Session=Depends(get_db)):
    posts=db.query(MarketplacePost).filter_by(active=True).order_by(MarketplacePost.id.desc()).limit(200).all()
    return [{**row(p),"owner_name":db.get(User,p.user_id).name if db.get(User,p.user_id) else "User"} for p in posts]

@router.post("/api/social/stories")
def social_story(data:dict,u:User=Depends(current_user),db:Session=Depends(get_db)):
    txt=str(data.get("text","")).strip()
    if not txt: raise HTTPException(400,"Write a status first")
    s=Story(user_id=u.id,text=txt);db.add(s);db.commit();db.refresh(s);return row(s)

@router.get("/api/social/stories")
def social_stories(u:User=Depends(current_user),db:Session=Depends(get_db)):
    cutoff=datetime.utcnow()-timedelta(hours=24)
    return [{"id":s.id,"user_id":s.user_id,"name":db.get(User,s.user_id).name if db.get(User,s.user_id) else "User","text":s.text,"created_at":str(s.created_at)}
        for s in db.query(Story).filter(Story.created_at>=cutoff).order_by(Story.id.desc()).limit(200)]

@router.get("/api/social/org-photo/{org_id}")
def org_photo(org_id:int,db:Session=Depends(get_db)):
    op=db.get(OrganizationProfile,org_id)
    if not op or op.verification_status!="approved" or not op.evidence_photo: raise HTTPException(404)
    path=os.path.join(UPLOADS,op.evidence_photo)
    if not os.path.isfile(path): raise HTTPException(404)
    return FileResponse(path,filename=op.evidence_filename or "organization-photo")

@router.post("/api/social/organization/evidence")
def organization_evidence(file:UploadFile=File(...),u:User=Depends(current_user),db:Session=Depends(get_db)):
    if u.role!="organization": raise HTTPException(403,"Organizations only")
    op=db.query(OrganizationProfile).filter_by(user_id=u.id).first()
    if not op: raise HTTPException(404,"Organization profile missing")
    ext=os.path.splitext(file.filename or "")[1].lower()
    if ext not in {".jpg",".jpeg",".png"}: raise HTTPException(400,"Use JPG or PNG business evidence")
    data=file.file.read(8*1024*1024+1)
    if len(data)>8*1024*1024: raise HTTPException(400,"Photo exceeds 8 MB")
    stored=uuid.uuid4().hex+ext
    with open(os.path.join(UPLOADS,stored),"wb") as f:f.write(data)
    op.evidence_photo=stored;op.evidence_filename=os.path.basename(file.filename or "business-photo")
    op.verification_status="under_review";db.commit();return {"ok":True,"status":"under_review"}


# ---- Safaricom Daraja STK Push (sandbox by default)
import base64, json, urllib.request, urllib.error
from datetime import datetime

class STKRequest(BaseModel):
    amount: float
    phone: str

def daraja_request(url, payload=None, headers=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers or {}, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise HTTPException(502, "Daraja request failed: " + detail[:300])
    except Exception:
        raise HTTPException(502, "Could not connect to Safaricom Daraja.")

def daraja_config():
    mode = os.getenv("DARAJA_ENV", "sandbox").lower()
    if mode != "sandbox":
        raise HTTPException(503, "Live Daraja mode is disabled until production credentials and compliance checks are configured.")
    keys = ["DARAJA_CONSUMER_KEY", "DARAJA_CONSUMER_SECRET", "DARAJA_SHORTCODE", "DARAJA_PASSKEY", "DARAJA_CALLBACK_URL"]
    missing = [k for k in keys if not os.getenv(k)]
    if missing:
        raise HTTPException(503, "Configure Render environment variables: " + ", ".join(missing))
    return {
        "base": "https://sandbox.safaricom.co.ke",
        "key": os.environ["DARAJA_CONSUMER_KEY"],
        "secret": os.environ["DARAJA_CONSUMER_SECRET"],
        "shortcode": os.environ["DARAJA_SHORTCODE"],
        "passkey": os.environ["DARAJA_PASSKEY"],
        "callback": os.environ["DARAJA_CALLBACK_URL"],
    }

@router.post("/api/bookings/{booking_id}/pay/stk")
def initiate_stk(booking_id: int, data: STKRequest, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if u.role != "customer":
        raise HTTPException(403, "Customers only")
    booking = db.get(Booking, booking_id)
    if not booking or booking.customer_id != u.id:
        raise HTTPException(404, "Booking not found")
    if booking.status != "completed" or not booking.provider_id:
        raise HTTPException(400, "STK payment is available after the provider marks the work complete.")
    if data.amount < 1 or data.amount > 250000 or round(data.amount, 2) != data.amount:
        raise HTTPException(400, "Enter a valid amount from KSh 1 to KSh 250,000.")
    phone = "".join(ch for ch in data.phone if ch.isdigit())
    if phone.startswith("0") and len(phone) == 10: phone = "254" + phone[1:]
    if phone.startswith("7") or phone.startswith("1"): phone = "254" + phone
    if not phone.startswith("254") or len(phone) != 12:
        raise HTTPException(400, "Enter a valid Kenyan Safaricom number, e.g. 0712345678.")
    if db.query(Escrow).filter_by(booking_id=booking.id).first():
        raise HTTPException(409, "An escrow payment already exists for this booking.")
    cfg = daraja_config()
    auth = base64.b64encode((cfg["key"] + ":" + cfg["secret"]).encode()).decode()
    token_data = daraja_request(cfg["base"] + "/oauth/v1/generate?grant_type=client_credentials", headers={"Authorization":"Basic " + auth})
    access_token = token_data.get("access_token")
    if not access_token: raise HTTPException(502, "Daraja did not return an access token.")
    stamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
    password = base64.b64encode((cfg["shortcode"] + cfg["passkey"] + stamp).encode()).decode()
    payload = {"BusinessShortCode":cfg["shortcode"],"Password":password,"Timestamp":stamp,"TransactionType":"CustomerPayBillOnline",
        "Amount":int(round(data.amount)),"PartyA":phone,"PartyB":cfg["shortcode"],"PhoneNumber":phone,
        "CallBackURL":cfg["callback"],"AccountReference":"MOBIHUB-" + str(booking.id),"TransactionDesc":"MOBII booking payment"}
    result = daraja_request(cfg["base"] + "/mpesa/stkpush/v1/processrequest", payload,
        {"Authorization":"Bearer " + access_token,"Content-Type":"application/json"})
    checkout_id = result.get("CheckoutRequestID")
    if result.get("ResponseCode") != "0" or not checkout_id:
        raise HTTPException(502, result.get("ResponseDescription", "Safaricom did not accept the STK request."))
    db.add(Payment(booking_id=booking.id, method="mpesa_stk", amount=float(int(round(data.amount))),
        currency="KES", reference=checkout_id, status="pending"))
    db.commit()
    return {"ok":True,"status":"pending","checkout_request_id":checkout_id,
        "message":"STK Push sent. Complete the prompt on your phone. Commission is allocated only after Safaricom confirms payment."}

@router.post("/api/payments/daraja/callback")
def daraja_callback(payload: dict, db: Session = Depends(get_db)):
    callback = payload.get("Body", {}).get("stkCallback", {})
    checkout_id = callback.get("CheckoutRequestID")
    if not checkout_id: return {"ResultCode":0,"ResultDesc":"Callback received"}
    payment = db.query(Payment).filter_by(reference=checkout_id, method="mpesa_stk").first()
    if not payment or payment.status != "pending":
        return {"ResultCode":0,"ResultDesc":"No pending payment matched"}
    result_code = str(callback.get("ResultCode", ""))
    if result_code != "0":
        payment.status = "failed"
        db.commit()
        return {"ResultCode":0,"ResultDesc":"Payment marked failed"}
    items = callback.get("CallbackMetadata", {}).get("Item", [])
    meta = {x.get("Name"):x.get("Value") for x in items if isinstance(x,dict)}
    paid_amount = float(meta.get("Amount", 0) or 0)
    receipt = str(meta.get("MpesaReceiptNumber", "") or "")
    if round(paid_amount, 2) != round(payment.amount, 2) or not receipt:
        payment.status = "failed"
        db.commit()
        return {"ResultCode":0,"ResultDesc":"Payment metadata mismatch"}
    if db.query(Payment).filter(Payment.reference == receipt, Payment.id != payment.id).first():
        payment.status = "failed"; db.commit()
        return {"ResultCode":0,"ResultDesc":"Receipt already recorded"}
    booking = db.get(Booking, payment.booking_id)
    if not booking or not booking.provider_id:
        payment.status = "failed"; db.commit()
        return {"ResultCode":0,"ResultDesc":"Booking not eligible"}
    commission = round(paid_amount * 0.10, 2)
    payout = round(paid_amount - commission, 2)
    payment.status = "paid"
    payment.reference = receipt
    escrow = db.query(Escrow).filter_by(booking_id=booking.id).first()
    if not escrow:
        escrow = Escrow(booking_id=booking.id, amount=paid_amount, currency="KES",
            commission_pct=10, commission_amount=commission, payout_amount=payout,
            customer_ref=receipt, status="funded")
        db.add(escrow)
    else:
        escrow.amount=paid_amount; escrow.commission_pct=10; escrow.commission_amount=commission
        escrow.payout_amount=payout; escrow.customer_ref=receipt; escrow.status="funded"
    db.add(escrow)
    db.flush()
    db.add(EscrowEvent(escrow_id=escrow.id, actor_id=booking.customer_id, event="daraja_payment_confirmed",
        note="Safaricom callback confirmed; 10% commission allocated; provider payout remains subject to finance release."))
    db.commit()
    return {"ResultCode":0,"ResultDesc":"Payment processed"}


# ---- Provider payout preparation dashboard (read-only; no B2C transfers)
@router.get("/api/admin/payouts")
def payout_dashboard(u: User = Depends(require("finance")), db: Session = Depends(get_db)):
    rows = []
    eligible = ("approved", "delivered", "disputed", "released")
    escrows = db.query(Escrow).filter(Escrow.status.in_(eligible)).order_by(Escrow.id.desc()).limit(500).all()
    for e in escrows:
        booking = db.get(Booking, e.booking_id)
        provider = db.get(ProviderProfile, booking.provider_id) if booking and booking.provider_id else None
        account = db.get(User, provider.user_id) if provider else None
        if not booking or not provider:
            continue
        rows.append({
            "escrow_id": e.id, "booking_id": booking.id, "provider": provider.business_name or (account.name if account else "Provider"),
            "provider_email": account.email if account else "", "provider_phone": account.phone if account else "",
            "payout_destination": provider.payout_info or "", "currency": e.currency,
            "gross_amount": round(float(e.amount or 0), 2), "commission_pct": float(e.commission_pct or 10),
            "commission_amount": round(float(e.commission_amount or 0), 2), "provider_amount": round(float(e.payout_amount or 0), 2),
            "escrow_status": e.status, "payout_reference": e.payout_ref or "",
            "queue_status": "paid_manually" if e.status == "released" else ("on_hold_dispute" if e.status == "disputed" else ("ready_for_review" if e.status == "approved" else "awaiting_customer_approval")),
        })
    totals = {"items": len(rows), "ready_kes": round(sum(x["provider_amount"] for x in rows if x["queue_status"] == "ready_for_review" and x["currency"] == "KES"), 2),
              "held_kes": round(sum(x["provider_amount"] for x in rows if x["queue_status"] == "on_hold_dispute" and x["currency"] == "KES"), 2),
              "paid_kes": round(sum(x["provider_amount"] for x in rows if x["queue_status"] == "paid_manually" and x["currency"] == "KES"), 2)}
    return {"mode": "B2C_NOT_APPROVED", "automatic_transfers_enabled": False, "totals": totals, "items": rows}
