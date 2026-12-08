"""MOBII Internet customer login and voucher portal."""
import os, secrets, string, hashlib
from datetime import datetime, timedelta
import bcrypt, jwt
from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.orm import Session
from .db import Base, get_db
from .billing import ISPCustomer, ISPTenant, ISPPlan, tenant_access
from .models import User
from .security import current_user
router = APIRouter(prefix="/api/internet", tags=["MOBII Internet"])
SECRET = os.getenv("SECRET_KEY", "dev-only-change-me")
class InternetAccount(Base):
 __tablename__="internet_accounts"
 id=Column(Integer,primary_key=True); tenant_id=Column(Integer,ForeignKey("billing_isp_tenants.id"),index=True,nullable=False)
 customer_id=Column(Integer,ForeignKey("billing_customers.id"),unique=True,nullable=False)
 password_hash=Column(String(200),nullable=False); created_at=Column(DateTime,default=datetime.utcnow)
class InternetVoucher(Base):
 __tablename__="internet_vouchers"
 id=Column(Integer,primary_key=True); tenant_id=Column(Integer,ForeignKey("billing_isp_tenants.id"),index=True,nullable=False)
 customer_id=Column(Integer,ForeignKey("billing_customers.id"),nullable=True); plan_id=Column(Integer,ForeignKey("billing_plans.id"),nullable=True); router_id=Column(Integer,ForeignKey("billing_routers.id"),nullable=True); code_hash=Column(String(64),unique=True,index=True,nullable=False)
 expires_at=Column(DateTime,nullable=True); used_at=Column(DateTime,nullable=True); created_at=Column(DateTime,default=datetime.utcnow)
class RegisterIn(BaseModel):
 tenant_id:int; account_no:str=Field(min_length=2,max_length=40); phone:str=Field(min_length=9,max_length=20); password:str=Field(min_length=8,max_length=128)
class PasswordLoginIn(BaseModel):
 tenant_id:int; phone:str; password:str
class VoucherLoginIn(BaseModel):
 tenant_id:int; code:str=Field(min_length=6,max_length=32)
class VoucherCreateIn(BaseModel):
 customer_id:int; plan_id:int; router_id:int; expires_in_days:int=Field(default=7,ge=1,le=90)
def _phone(v):
 d="".join(c for c in v if c.isdigit())
 if d.startswith("0") and len(d)==10:d="254"+d[1:]
 elif len(d)==9 and d[0] in "17":d="254"+d
 if len(d)!=12 or not d.startswith("254"):raise HTTPException(400,"Enter a valid Kenyan phone number.")
 return d
def _find_customer(db,tenant_id,phone,account_no=None):
 for item in db.query(ISPCustomer).filter_by(tenant_id=tenant_id,status="active").all():
  try:
   if _phone(item.phone)==phone and (account_no is None or item.account_no==account_no):return item
  except HTTPException:pass
 return None
def _token(c,t):return jwt.encode({"sub":str(c.id),"tenant":t,"exp":datetime.utcnow()+timedelta(hours=24)},SECRET,"HS256")
def _session(c,t):return {"token":_token(c,t),"customer":{"name":c.name,"account_no":c.account_no,"phone":c.phone},"network_activation":"pending_live_router_adapter"}
@router.post("/register")
def register(x:RegisterIn,db:Session=Depends(get_db)):
 t=db.get(ISPTenant,x.tenant_id)
 if not t or t.status!="active":raise HTTPException(404,"MOBII network not found.")
 c=_find_customer(db,x.tenant_id,_phone(x.phone),x.account_no.strip())
 if not c:raise HTTPException(404,"Customer record not found. Contact your network administrator.")
 if db.query(InternetAccount).filter_by(customer_id=c.id).first():raise HTTPException(409,"Internet account already registered. Please sign in.")
 db.add(InternetAccount(tenant_id=x.tenant_id,customer_id=c.id,password_hash=bcrypt.hashpw(x.password.encode(),bcrypt.gensalt()).decode()));db.commit()
 return _session(c,x.tenant_id)
@router.post("/login/password")
def login_password(x:PasswordLoginIn,db:Session=Depends(get_db)):
 c=_find_customer(db,x.tenant_id,_phone(x.phone))
 a=db.query(InternetAccount).filter_by(tenant_id=x.tenant_id,customer_id=c.id).first() if c else None
 if not a or not bcrypt.checkpw(x.password.encode(),a.password_hash):raise HTTPException(401,"Incorrect phone number or password.")
 return _session(c,x.tenant_id)
@router.post("/login/voucher")
def login_voucher(x:VoucherLoginIn,db:Session=Depends(get_db)):
 code=x.code.strip().upper();v=db.query(InternetVoucher).filter_by(tenant_id=x.tenant_id,code_hash=hashlib.sha256(code.encode()).hexdigest(),used_at=None).first()
 if not v or (v.expires_at and v.expires_at<datetime.utcnow()):raise HTTPException(401,"Voucher is invalid, expired or already used.")
 c=db.get(ISPCustomer,v.customer_id) if v.customer_id else None
 if not c or c.tenant_id!=x.tenant_id or c.status!="active":raise HTTPException(400,"Voucher must be assigned to an active customer account by the administrator.")
 v.used_at=datetime.utcnow()
 result=_session(c,x.tenant_id)
 if v.plan_id and v.router_id:
  from .internet_runtime import InternetSubscription, _activate
  from .billing import _fernet, RouterJob
  raw="".join(secrets.choice(string.ascii_letters+string.digits) for _ in range(24))
  plan=db.query(ISPPlan).filter_by(id=v.plan_id,tenant_id=x.tenant_id,active=True).first()
  if not plan:raise HTTPException(409,"Voucher package is no longer available.")
  expiry=v.expires_at or (datetime.utcnow()+timedelta(days=plan.cycle_days))
  sub=InternetSubscription(tenant_id=x.tenant_id,customer_id=c.id,plan_id=plan.id,router_id=v.router_id,
   status="provisioning",hotspot_username="mobi-"+str(c.id)+"-"+secrets.token_hex(3),
   encrypted_hotspot_password=_fernet().encrypt(raw.encode()).decode(),starts_at=datetime.utcnow(),expires_at=expiry)
  db.add(sub);db.flush()
  try:_activate(db,sub)
  except HTTPException as exc:
   sub.status="voucher_pending_activation"
   db.add(RouterJob(tenant_id=x.tenant_id,router_id=v.router_id,customer_id=c.id,action="provision",mode="live",status="failed",detail="Voucher accepted; activation pending: "+str(exc.detail)[:160]))
  result["subscription_status"]=sub.status
 db.commit();return result
@router.get("/plans")
def public_plans(tenant_id:int,db:Session=Depends(get_db)):
 t=db.get(ISPTenant,tenant_id)
 if not t or t.status!="active":raise HTTPException(404,"MOBII network not found.")
 return [{"id":p.id,"name":p.name,"speed_mbps":p.speed_mbps,"price":str(p.price),"cycle_days":p.cycle_days} for p in db.query(ISPPlan).filter_by(tenant_id=tenant_id,active=True).order_by(ISPPlan.price).all()]
@router.post("/vouchers")
def create_voucher(tenant_id:int,x:VoucherCreateIn,user:User=Depends(current_user),db:Session=Depends(get_db)):
 tenant_access(db,user,tenant_id,["isp_admin","network","support"])
 customer=db.query(ISPCustomer).filter_by(id=x.customer_id,tenant_id=tenant_id,status="active").first()
 if not customer:raise HTTPException(404,"Active customer not found.")
 if not db.query(ISPPlan).filter_by(id=x.plan_id,tenant_id=tenant_id,active=True).first():raise HTTPException(404,"Active package not found.")
 from .billing import ISPRouter
 if not db.query(ISPRouter).filter_by(id=x.router_id,tenant_id=tenant_id,platform="mikrotik").first():raise HTTPException(404,"MikroTik router not found.")
 alphabet=string.ascii_uppercase+string.digits
 code="-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))
 v=InternetVoucher(tenant_id=tenant_id,customer_id=customer.id,plan_id=x.plan_id,router_id=x.router_id,
  code_hash=hashlib.sha256(code.encode()).hexdigest(),expires_at=datetime.utcnow()+timedelta(days=x.expires_in_days))
 db.add(v);db.commit()
 return {"code":code,"expires_at":v.expires_at.isoformat(),"note":"Display once; store the code securely."}
@router.get("/me")
def me(authorization:str|None=Header(default=None)):
 if not authorization or not authorization.startswith("Bearer "):raise HTTPException(401,"Please sign in.")
 try:d=jwt.decode(authorization[7:],SECRET,algorithms=["HS256"])
 except Exception:raise HTTPException(401,"Session expired. Please sign in again.")
 return {"customer_id":int(d["sub"]),"tenant_id":int(d["tenant"]),"network_activation":"pending_live_router_adapter"}
