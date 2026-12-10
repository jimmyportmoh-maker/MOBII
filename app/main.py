import os, uuid, shutil
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func, inspect, text
from .db import Base, engine, get_db, Session as SessionLocal
from .models import *
from .superapp import router as superapp_router
from .security import hash_pw, check_pw, make_token, current_user, require
from .seed import seed
from .billing import router as billing_router
from .internet_portal import router as internet_router
from .internet_runtime import router as internet_runtime_router
from .crop_ai import router as crop_ai_router
from .platform_foundations import router as platform_router
from .platform_operations import router as platform_operations_router
from .oidc import router as oidc_router
from .ecosystem_domains import router as ecosystem_router

UPLOADS = os.path.join(os.path.dirname(__file__), "..", "private_uploads")
os.makedirs(UPLOADS, exist_ok=True)
Base.metadata.create_all(engine)
# Add profile-photo fields to existing provider tables without resetting existing data.
with engine.begin() as conn:
    existing = {c["name"] for c in inspect(engine).get_columns("providers")}
    if "profile_photo_path" not in existing:
        conn.execute(text("ALTER TABLE providers ADD COLUMN profile_photo_path VARCHAR(400) DEFAULT ''"))
    if "profile_photo_filename" not in existing:
        conn.execute(text("ALTER TABLE providers ADD COLUMN profile_photo_filename VARCHAR(300) DEFAULT ''"))
with SessionLocal() as _s: seed(_s)
app = FastAPI(title="MOBII")
app.include_router(superapp_router)
app.include_router(crop_ai_router)
app.include_router(platform_router)
app.include_router(platform_operations_router)
app.include_router(oidc_router)
app.include_router(ecosystem_router)

# resource -> (model, roles allowed, writable fields, creatable)
R = {
 "users": (User, ["support"], ["status", "role", "name", "phone", "country"], False),
 "providers": (ProviderProfile, ["verification"], ["verification_status", "verification_note", "service_area"], False),
 "organizations": (OrganizationProfile, ["verification"], ["verification_status"], False),
 "documents": (VerificationDoc, ["verification"], ["expires_on"], False),
 "categories": (Category, ["catalogue"], ["name", "active", "parent_id"], True),
 "services": (Service, ["catalogue"], ["name","description","provider_type","booking_method","location_type","price_type","price",
              "currency","verification_required","required_documents","cancellation_rules","commission_pct","capacity","countries",
              "active","category_id"], True),
 "bookings": (Booking, ["operations"], ["status", "provider_id", "scheduled_at", "notes"], False),
 "payments": (Payment, ["finance"], ["status"], False),
 "reviews": (Review, ["support"], ["hidden"], False),
 "complaints": (Complaint, ["support"], ["status", "resolution"], False),
 "escrow": (Escrow, ["finance"], [], False),
 "audit": (AuditLog, [], [], False),
 "settings": (Setting, [], ["value"], True),
}
def row(o): return {c.name: getattr(o, c.name) for c in o.__table__.columns if c.name != "password_hash"}
def audit(db, u, action, res, tid=None, detail=""):
    db.add(AuditLog(admin_id=u.id, action=action, resource=res, target_id=tid, detail=detail)); db.commit()
def guard(res, u):
    if u.role != "super" and u.role not in R[res][1] and not (res == "payments" and u.role == "finance"):
        raise HTTPException(403, "Insufficient permissions")
    if u.role in ("customer", "provider"): raise HTTPException(403, "Admins only")

class Login(BaseModel): email: str; password: str
class Register(BaseModel):
    email: str
    password: str
    name: str
    phone: str = ""
    role: str = "customer"
    business_name: str = ""

@app.post("/api/auth/login")
def login(b: Login, db: Session = Depends(get_db)):
    u = db.query(User).filter_by(email=b.email.lower()).first()
    if not u or not check_pw(b.password, u.password_hash): raise HTTPException(401, "Wrong email or password")
    if u.status != "active": raise HTTPException(403, "Account " + u.status)
    return {"token": make_token(u), "role": u.role, "name": u.name}

@app.post("/api/auth/register")
def register(b: Register, db: Session = Depends(get_db)):
    email = b.email.strip().lower()
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        raise HTTPException(400, "Enter a valid email address.")
    if b.role not in ("customer", "provider", "organization"):
        raise HTTPException(400, "Role must be customer, provider or organization")
    if len(b.password) < 8:
        raise HTTPException(400, "Password must be 8+ characters")
    if not b.name.strip():
        raise HTTPException(400, "Enter your full name.")
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409, "Email already registered. Please sign in.")
    u = User(email=email, name=b.name.strip(), phone=b.phone.strip(), role=b.role,
             password_hash=hash_pw(b.password))
    db.add(u)
    db.flush()
    if b.role == "provider":
        db.add(ProviderProfile(user_id=u.id, business_name=b.business_name.strip()))
    elif b.role == "organization":
        db.add(OrganizationProfile(user_id=u.id, business_name=b.business_name.strip()))
    db.commit()
    return {"token": make_token(u), "role": u.role, "message": "Account created successfully."}

# ---- Admin
@app.get("/api/admin/overview")
def overview(u: User = Depends(require("analytics", "operations", "finance", "support", "verification", "catalogue")), db: Session = Depends(get_db)):
    c = lambda m, **f: db.query(m).filter_by(**f).count()
    return {"users": c(User), "active_users": c(User, status="active"), "providers": c(ProviderProfile),
            "verified_providers": c(ProviderProfile, verification_status="approved"),
            "pending_verification": db.query(ProviderProfile).filter(ProviderProfile.verification_status.in_(["pending", "under_review"])).count(),
            "services": c(Service), "bookings": c(Booking), "new_bookings": c(Booking, status="new"),
            "payments_paid": c(Payment, status="paid"), "payments_failed": c(Payment, status="failed"),
            "revenue_kes": db.query(func.coalesce(func.sum(Payment.amount), 0)).filter_by(status="paid", currency="KES").scalar(),
            "open_complaints": c(Complaint, status="open"), "reviews": c(Review),
            "escrow_held_kes": db.query(func.coalesce(func.sum(Escrow.amount), 0)).filter(Escrow.status.in_(["funded","delivered","approved","disputed"]), Escrow.currency=="KES").scalar(),
            "escrow_to_confirm": c(Escrow, status="payment_submitted"), "payouts_due": c(Escrow, status="approved"),
            "commission_earned_kes": db.query(func.coalesce(func.sum(Escrow.commission_amount), 0)).filter_by(status="released", currency="KES").scalar()}

@app.get("/api/admin/{res}")
def list_(res: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if res not in R: raise HTTPException(404)
    guard(res, u); M = R[res][0]
    return [row(o) for o in db.query(M).order_by(M.id.desc()).limit(500)]

@app.post("/api/admin/{res}")
def create(res: str, body: dict, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if res not in R or not R[res][3]: raise HTTPException(404)
    guard(res, u); M, _, fields, _ = R[res]
    data = {k: v for k, v in body.items() if k in fields or (res == "settings" and k == "key")}
    o = M(**data); db.add(o); db.commit(); audit(db, u, "create", res, o.id, str(data)); return row(o)

@app.patch("/api/admin/{res}/{rid}")
def update(res: str, rid: int, body: dict, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if res not in R: raise HTTPException(404)
    guard(res, u); M, _, fields, _ = R[res]; o = db.get(M, rid)
    if not o: raise HTTPException(404)
    if res == "users" and (o.role == "super" or o.id == u.id) and u.role != "super": raise HTTPException(403)
    if res == "users" and "role" in body and u.role != "super": raise HTTPException(403, "Only Super Admin can change roles")
    ch = {k: v for k, v in body.items() if k in fields}
    if res == "organizations" and ch.get("verification_status") == "approved":
        if not (o.business_name or "").strip() or not (o.address or "").strip() or not (o.evidence_photo or "").strip():
            raise HTTPException(400, "Cannot approve: organisation name, address and evidence photo are required")
    if res == "providers" and ch.get("verification_status") == "approved":
        types = {d.doc_type for d in db.query(VerificationDoc).filter_by(provider_id=rid)}
        if not types & {"National ID", "Passport"}: raise HTTPException(400, "Cannot approve: no ID document uploaded")
        if not (o.payout_info or "").strip(): raise HTTPException(400, "Cannot approve: provider has no payout details")
    for k, v in ch.items(): setattr(o, k, v)
    db.commit(); audit(db, u, "update", res, rid, str(ch)); return row(o)

@app.post("/api/admin/users")
def create_admin(body: dict, u: User = Depends(require()), db: Session = Depends(get_db)):
    roles = ("super", "verification", "operations", "finance", "support", "catalogue", "analytics")
    if body.get("role") not in roles or len(body.get("password", "")) < 8: raise HTTPException(400, "Bad role or short password")
    n = User(email=body["email"].lower(), name=body.get("name", ""), role=body["role"], password_hash=hash_pw(body["password"]))
    db.add(n); db.commit(); audit(db, u, "create_admin", "users", n.id, n.role); return row(n)

@app.get("/api/admin/documents/{rid}/file")
def doc_file(rid: int, u: User = Depends(require("verification")), db: Session = Depends(get_db)):
    d = db.get(VerificationDoc, rid)
    if not d: raise HTTPException(404)
    audit(db, u, "view_document", "documents", rid)
    return FileResponse(os.path.join(UPLOADS, d.stored_path), filename=d.filename)

@app.post("/api/admin/payments/{rid}/refund")
def refund(rid: int, u: User = Depends(require("finance")), db: Session = Depends(get_db)):
    p = db.get(Payment, rid)
    if not p or p.status != "paid": raise HTTPException(400, "Only paid payments can be refunded")
    p.status = "refunded"; db.commit(); audit(db, u, "refund", "payments", rid); return row(p)

app.include_router(billing_router)
app.include_router(internet_router)
app.include_router(internet_runtime_router)

from .portal import router as portal_router
app.include_router(portal_router)
STATIC = os.path.join(os.path.dirname(__file__), "..", "static")
@app.get("/manifest.webmanifest")
def pwa_manifest(): return FileResponse(os.path.join(STATIC, "manifest.webmanifest"), media_type="application/manifest+json")
@app.get("/sw.js")
def pwa_service_worker(): return FileResponse(os.path.join(STATIC, "sw.js"), media_type="application/javascript", headers={"Service-Worker-Allowed": "/"})

@app.get("/")
def home(): return FileResponse(os.path.join(STATIC, "global.html"))
@app.get("/app")
def app_page(): return FileResponse(os.path.join(STATIC, "app.html"))
@app.get("/crop-ai")
def crop_ai_page(): return FileResponse(os.path.join(STATIC, "crop_ai.html"))
@app.get("/billing")
def billing_page(): return FileResponse(os.path.join(STATIC, "billing.html"))
@app.get("/internet")
def internet_page(): return FileResponse(os.path.join(STATIC, "internet.html"))
@app.get("/admin")
def admin_page(): return FileResponse(os.path.join(STATIC, "admin.html"))
@app.get("/superapp")
def superapp_page(): return FileResponse(os.path.join(STATIC, "superapp.html"))
@app.get("/entertainment")
def entertainment_page(): return FileResponse(os.path.join(STATIC, "entertainment.html"))
@app.get("/communication")
def communication_page(): return FileResponse(os.path.join(STATIC, "mobi_communication.html"))
@app.get("/global")
def global_page(): return FileResponse(os.path.join(STATIC, "global.html"))
app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "..", "static")), name="static")


@app.post("/api/admin/accounts/{user_id}/status")
def admin_account_status(user_id: int, body: dict, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if u.role not in ("super", "support", "operations", "verification"):
        raise HTTPException(403, "Insufficient permissions")
    target = db.get(User, user_id)
    if not target: raise HTTPException(404, "Account not found")
    if target.role == "super" or target.id == u.id:
        raise HTTPException(403, "You cannot block or suspend this administrator account")
    status = str(body.get("status", ""))
    if status not in ("active", "blocked", "suspended"):
        raise HTTPException(400, "Status must be active, blocked or suspended")
    target.status = status
    if target.role == "provider":
        profile = db.query(ProviderProfile).filter_by(user_id=target.id).first()
        if profile and status != "active": profile.verification_status = "suspended" if status == "suspended" else "blocked"
        elif profile and status == "active" and profile.verification_status in ("suspended", "blocked"):
            profile.verification_status = "under_review"
    if target.role == "organization":
        profile = db.query(OrganizationProfile).filter_by(user_id=target.id).first()
        if profile and status != "active": profile.verification_status = "suspended" if status == "suspended" else "blocked"
        elif profile and status == "active" and profile.verification_status in ("suspended", "blocked"):
            profile.verification_status = "under_review"
    audit(db, u, "account_status", "users", target.id, status)
    db.commit()
    return {"ok": True, "user_id": target.id, "status": target.status}

@app.post("/api/admin/verification/check/{kind}/{profile_id}")
def check_verification_completeness(kind: str, profile_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if u.role not in ("super", "verification", "operations"):
        raise HTTPException(403, "Verification staff only")
    if kind == "provider":
        profile = db.get(ProviderProfile, profile_id)
        if not profile: raise HTTPException(404, "Provider not found")
        docs = db.query(VerificationDoc).filter_by(provider_id=profile.id).all()
        types = {d.doc_type for d in docs}
        missing = []
        if not types.intersection({"National ID", "Passport"}): missing.append("National ID or Passport")
        if not (profile.business_name or "").strip(): missing.append("Business name")
        if not (profile.address or "").strip(): missing.append("Business address")
        if not (profile.service_area or "").strip(): missing.append("Service area")
        if not (profile.payout_info or "").strip(): missing.append("Payout details")
        if not profile.profile_photo_path: missing.append("Profile photo")
        if missing:
            profile.verification_status = "more_info"
            profile.verification_note = "Missing: " + ", ".join(missing)
        else:
            profile.verification_status = "under_review"
            profile.verification_note = "Automated completeness check passed. Identity and document authenticity still require trusted verification."
        user_id = profile.user_id
    elif kind == "organization":
        profile = db.get(OrganizationProfile, profile_id)
        if not profile: raise HTTPException(404, "Organisation not found")
        missing = []
        if not (profile.business_name or "").strip(): missing.append("Organisation name")
        if not (profile.description or "").strip(): missing.append("Description")
        if not (profile.address or "").strip(): missing.append("Address")
        if not profile.evidence_photo: missing.append("Organisation evidence photo")
        if missing:
            profile.verification_status = "more_info"
        else:
            profile.verification_status = "under_review"
        user_id = profile.user_id
    else:
        raise HTTPException(400, "Unknown profile type")
    audit(db, u, "verification_completeness_check", kind, profile_id, "Missing: " + ", ".join(missing))
    db.commit()
    return {"ok": True, "status": profile.verification_status, "missing": missing, "message": "Completeness checked. This does not authenticate identity or legal registration."}
