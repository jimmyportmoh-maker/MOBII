"""Subscription checkout, RouterOS REST activation and usage accounting.

Live router actions are fail-closed. Configure each router on a private VPN path,
use HTTPS with a trusted certificate, and explicitly enable the adapter per deployment.
"""
import os, json, base64, urllib.request, urllib.error, hashlib, secrets, string
from datetime import datetime, timedelta
from decimal import Decimal
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Numeric, BigInteger, Text
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel, Field
from .db import Base, get_db
from .billing import (ISPCustomer, ISPTenant, ISPPlan, ISPInvoice, ISPBillingPayment,
                      ISPRouter, RouterJob, RouterSecret, money, tenant_access,
                      _daraja_request, _billing_daraja_config, _normalize_ke_phone)
from .internet_portal import InternetAccount, InternetVoucher, _find_customer, _phone
from .models import User
from .security import current_user
from .ops_runtime import guarded_call
router=APIRouter(prefix="/api/internet",tags=["MOBII Internet Runtime"])

class InternetSubscription(Base):
 __tablename__="internet_subscriptions"
 id=Column(Integer,primary_key=True);tenant_id=Column(Integer,ForeignKey("billing_isp_tenants.id"),index=True,nullable=False)
 customer_id=Column(Integer,ForeignKey("billing_customers.id"),index=True,nullable=False)
 plan_id=Column(Integer,ForeignKey("billing_plans.id"),nullable=False);router_id=Column(Integer,ForeignKey("billing_routers.id"),nullable=False)
 payment_id=Column(Integer,nullable=True);status=Column(String(20),default="pending",nullable=False)
 hotspot_username=Column(String(120),nullable=False);encrypted_hotspot_password=Column(Text,nullable=False)
 starts_at=Column(DateTime,nullable=True);expires_at=Column(DateTime,nullable=True);created_at=Column(DateTime,default=datetime.utcnow)
class InternetCheckout(Base):
 __tablename__="internet_checkouts"
 id=Column(Integer,primary_key=True);tenant_id=Column(Integer,ForeignKey("billing_isp_tenants.id"),index=True,nullable=False)
 customer_id=Column(Integer,ForeignKey("billing_customers.id"),nullable=False);plan_id=Column(Integer,ForeignKey("billing_plans.id"),nullable=False)
 router_id=Column(Integer,ForeignKey("billing_routers.id"),nullable=False);phone=Column(String(20),nullable=False)
 amount=Column(Numeric(12,2),nullable=False);checkout_request_id=Column(String(100),unique=True,index=True,nullable=False)
 receipt=Column(String(100),unique=True,nullable=True);status=Column(String(20),default="pending",nullable=False)
 created_at=Column(DateTime,default=datetime.utcnow)
class InternetUsage(Base):
 __tablename__="internet_usage_samples"
 id=Column(Integer,primary_key=True);subscription_id=Column(Integer,ForeignKey("internet_subscriptions.id"),index=True,nullable=False)
 bytes_in=Column(BigInteger,default=0);bytes_out=Column(BigInteger,default=0);sampled_at=Column(DateTime,default=datetime.utcnow)
class CheckoutIn(BaseModel):
 plan_id:int;router_id:int;phone:str=Field(min_length=9,max_length=20)
class AdminSubscriptionIn(BaseModel):
 customer_id:int;plan_id:int;router_id:int
class SyncIn(BaseModel):
 router_id:int

def _fernet():
 from .billing import _fernet as get_fernet
 return get_fernet()
def _router_request(device,secret,method,path,payload=None,allow_when_disabled=False):
 if not allow_when_disabled and os.getenv("MOBII_ROUTER_LIVE_ENABLED","").lower()!="true":
  raise HTTPException(503,"Live MikroTik actions are disabled. Set MOBII_ROUTER_LIVE_ENABLED=true only after private VPN and TLS validation.")
 host=device.host.strip()
 if not host.startswith("https://"):
  raise HTTPException(400,"Router management must use an HTTPS VPN endpoint; plain HTTP is refused.")
 if not secret:raise HTTPException(503,"Router API credentials are missing.")
 try:password=_fernet().decrypt(secret.encrypted_password.encode()).decode()
 except Exception:raise HTTPException(503,"Could not decrypt router credentials.")
 url=host.rstrip("/")+"/rest/"+path.lstrip("/")
 body=json.dumps(payload).encode() if payload is not None else None
 req=urllib.request.Request(url,data=body,method=method,headers={"Authorization":"Basic "+base64.b64encode((secret.username+":"+password).encode()).decode(),"Content-Type":"application/json"})
 try:
  def _send():
   with urllib.request.urlopen(req,timeout=12) as res:
    raw=res.read().decode();return json.loads(raw) if raw else {}
  return guarded_call("mikrotik_routeros", _send)
 except urllib.error.HTTPError as e:
  raise HTTPException(502,"MikroTik RouterOS REST returned HTTP "+str(e.code))
 except Exception:
  raise HTTPException(502,"MOBII could not reach the router over its configured HTTPS management path.")
def _get_router(db,tenant_id,router_id,require_enabled=True):
 q=db.query(ISPRouter).filter_by(id=router_id,tenant_id=tenant_id,platform="mikrotik")
 if require_enabled:q=q.filter_by(enabled=True)
 d=q.first()
 if not d:raise HTTPException(404,"Enabled MikroTik router not found.")
 s=db.query(RouterSecret).filter_by(tenant_id=tenant_id,router_id=router_id).first()
 if not s:raise HTTPException(503,"Router API credentials have not been saved.")
 return d,s
def _activate(db,sub):
 device,secret=_get_router(db,sub.tenant_id,sub.router_id)
 password=_fernet().decrypt(sub.encrypted_hotspot_password.encode()).decode()
 plan=db.get(ISPPlan,sub.plan_id)
 if not plan:raise HTTPException(404,"Subscription package no longer exists.")
 duration=str(max(1,(sub.expires_at-sub.starts_at).days))+"d"
 # RouterOS HotSpot user limits access by expiry at MOBII; limit-uptime is a safety cap.
 profile_name="mobi-plan-"+str(plan.id)
 profiles=_router_request(device,secret,"GET","ip/hotspot/user/profile")
 if not isinstance(profiles,list):raise HTTPException(502,"Unexpected HotSpot profile response.")
 if not any(x.get("name")==profile_name for x in profiles):
  _router_request(device,secret,"PUT","ip/hotspot/user/profile",{"name":profile_name,
   "rate-limit":str(plan.speed_mbps)+"M/"+str(plan.speed_mbps)+"M","shared-users":"1"})
 _router_request(device,secret,"PUT","ip/hotspot/user",{"name":sub.hotspot_username,"password":password,
   "profile":profile_name,"limit-uptime":duration,"comment":"MOBII subscription "+str(sub.id)})
 sub.status="active";db.add(RouterJob(tenant_id=sub.tenant_id,router_id=device.id,customer_id=sub.customer_id,
  action="provision",mode="live",status="completed",detail="HotSpot user provisioned through HTTPS RouterOS REST."))
def _deactivate(db,sub):
 device,secret=_get_router(db,sub.tenant_id,sub.router_id)
 active=_router_request(device,secret,"GET","ip/hotspot/active")
 if isinstance(active,list):
  for session in active:
   if session.get("user")==sub.hotspot_username and session.get(".id"):
    _router_request(device,secret,"DELETE","ip/hotspot/active/"+str(session[".id"]))
 users=_router_request(device,secret,"GET","ip/hotspot/user")
 if isinstance(users,list):
  for item in users:
   if item.get("name")==sub.hotspot_username and item.get(".id"):
    _router_request(device,secret,"DELETE","ip/hotspot/user/"+str(item[".id"]))
 sub.status="expired"
 db.add(RouterJob(tenant_id=sub.tenant_id,router_id=device.id,customer_id=sub.customer_id,
  action="disconnect",mode="live",status="completed",detail="Expired HotSpot session disconnected and user removed."))
def _verify_stk_checkout(checkout_id):
 cfg=_billing_daraja_config()
 auth=base64.b64encode((cfg["key"]+":"+cfg["secret"]).encode()).decode()
 token_data=_daraja_request(cfg["base"]+"/oauth/v1/generate?grant_type=client_credentials",headers={"Authorization":"Basic "+auth})
 access=token_data.get("access_token")
 if not access:raise HTTPException(502,"Daraja STK verification could not obtain an access token.")
 stamp=datetime.utcnow().strftime("%Y%m%d%H%M%S")
 password=base64.b64encode((cfg["shortcode"]+cfg["passkey"]+stamp).encode()).decode()
 result=_daraja_request(cfg["base"]+"/mpesa/stkpushquery/v1/query",
  {"BusinessShortCode":cfg["shortcode"],"Password":password,"Timestamp":stamp,"CheckoutRequestID":checkout_id},
  {"Authorization":"Bearer "+access,"Content-Type":"application/json"})
 return str(result.get("ResultCode",""))=="0"
def _customer_from_token(auth,db):
 if not auth or not auth.startswith("Bearer "):raise HTTPException(401,"Please sign in.")
 import jwt
 from .internet_portal import SECRET
 try:d=jwt.decode(auth[7:],SECRET,algorithms=["HS256"])
 except Exception:raise HTTPException(401,"Session expired; sign in again.")
 c=db.query(ISPCustomer).filter_by(id=int(d["sub"]),tenant_id=int(d["tenant"]),status="active").first()
 if not c:raise HTTPException(401,"Customer account is inactive.")
 return c,int(d["tenant"])
@router.get("/routers")
def public_routers(tenant_id:int,db:Session=Depends(get_db)):
 tenant=db.get(ISPTenant,tenant_id)
 if not tenant or tenant.status!="active":raise HTTPException(404,"MOBII network not found.")
 return [{"id":r.id,"name":r.name} for r in db.query(ISPRouter).filter_by(tenant_id=tenant_id,platform="mikrotik",enabled=True).order_by(ISPRouter.name).all()]
@router.post("/checkout/stk")
def checkout(data:CheckoutIn,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
 customer,tenant_id=_customer_from_token(authorization,db)
 plan=db.query(ISPPlan).filter_by(id=data.plan_id,tenant_id=tenant_id,active=True).first()
 if not plan:raise HTTPException(404,"Active package not found.")
 device,secret=_get_router(db,tenant_id,data.router_id)
 amount=money(plan.price)
 if amount<1 or amount!=amount.to_integral_value():raise HTTPException(400,"M-Pesa checkout requires a whole KSh amount.")
 phone=_normalize_ke_phone(data.phone);cfg=_billing_daraja_config()
 auth=base64.b64encode((cfg["key"]+":"+cfg["secret"]).encode()).decode()
 token_data=_daraja_request(cfg["base"]+"/oauth/v1/generate?grant_type=client_credentials",headers={"Authorization":"Basic "+auth})
 access=token_data.get("access_token")
 if not access:raise HTTPException(502,"Daraja did not return an access token.")
 stamp=datetime.utcnow().strftime("%Y%m%d%H%M%S")
 pw=base64.b64encode((cfg["shortcode"]+cfg["passkey"]+stamp).encode()).decode()
 callback=os.getenv("DARAJA_INTERNET_CALLBACK_URL","")
 if not callback.startswith("https://"):raise HTTPException(503,"Set DARAJA_INTERNET_CALLBACK_URL to this site's public HTTPS callback URL.")
 payload={"BusinessShortCode":cfg["shortcode"],"Password":pw,"Timestamp":stamp,"TransactionType":"CustomerPayBillOnline",
 "Amount":int(amount),"PartyA":phone,"PartyB":cfg["shortcode"],"PhoneNumber":phone,"CallBackURL":callback,
 "AccountReference":("MOBII"+str(customer.id))[:12],"TransactionDesc":"MOBII Internet subscription"}
 result=_daraja_request(cfg["base"]+"/mpesa/stkpush/v1/processrequest",payload,
  {"Authorization":"Bearer "+access,"Content-Type":"application/json"})
 checkout_id=result.get("CheckoutRequestID")
 if result.get("ResponseCode")!="0" or not checkout_id:raise HTTPException(502,result.get("ResponseDescription","Daraja rejected the STK request."))
 db.add(InternetCheckout(tenant_id=tenant_id,customer_id=customer.id,plan_id=plan.id,router_id=device.id,
  phone=phone,amount=amount,checkout_request_id=checkout_id,status="pending"));db.commit()
 return {"ok":True,"status":"pending","checkout_request_id":checkout_id,"message":"STK request accepted; internet activates only after verified callback."}
@router.post("/payments/daraja/callback")
def internet_callback(payload:dict,db:Session=Depends(get_db)):
 cb=payload.get("Body",{}).get("stkCallback",{});checkout_id=cb.get("CheckoutRequestID")
 if not checkout_id:return {"ResultCode":0,"ResultDesc":"Callback received"}
 payment=db.query(InternetCheckout).filter_by(checkout_request_id=checkout_id).first()
 if not payment or payment.status!="pending":return {"ResultCode":0,"ResultDesc":"No pending subscription checkout"}
 if str(cb.get("ResultCode",""))!="0":
  payment.status="failed";db.commit();return {"ResultCode":0,"ResultDesc":"Payment failed"}
 meta={x.get("Name"):x.get("Value") for x in cb.get("CallbackMetadata",{}).get("Item",[]) if isinstance(x,dict)}
 receipt=str(meta.get("MpesaReceiptNumber") or "");paid=money(meta.get("Amount") or 0)
 if not receipt or paid!=money(payment.amount) or db.query(InternetCheckout).filter(InternetCheckout.receipt==receipt).first() or not _verify_stk_checkout(checkout_id):
  payment.status="failed";db.commit();return {"ResultCode":0,"ResultDesc":"Payment verification failed"}
 plan=db.query(ISPPlan).filter_by(id=payment.plan_id,tenant_id=payment.tenant_id,active=True).first()
 customer=db.query(ISPCustomer).filter_by(id=payment.customer_id,tenant_id=payment.tenant_id,status="active").first()
 if not plan or not customer:payment.status="failed";db.commit();return {"ResultCode":0,"ResultDesc":"Customer or package unavailable"}
 rawpw="".join(secrets.choice(string.ascii_letters+string.digits) for _ in range(24))
 sub=InternetSubscription(tenant_id=payment.tenant_id,customer_id=customer.id,plan_id=plan.id,router_id=payment.router_id,
  payment_id=payment.id,status="provisioning",hotspot_username="mobi-"+str(customer.id)+"-"+secrets.token_hex(3),
  encrypted_hotspot_password=_fernet().encrypt(rawpw.encode()).decode(),
  starts_at=datetime.utcnow(),expires_at=datetime.utcnow()+timedelta(days=plan.cycle_days))
 db.add(sub);payment.receipt=receipt;payment.status="paid";db.flush()
 try:
  _activate(db,sub)
 except HTTPException as exc:
  sub.status="paid_pending_activation"
  db.add(RouterJob(tenant_id=sub.tenant_id,router_id=sub.router_id,customer_id=sub.customer_id,
   action="provision",mode="live",status="failed",detail="Payment verified; activation failed safely: "+str(exc.detail)[:180]))
 db.commit()
 return {"ResultCode":0,"ResultDesc":"Payment verified; subscription "+sub.status}
@router.get("/subscription")
def subscription(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
 c,t=_customer_from_token(authorization,db);sub=db.query(InternetSubscription).filter_by(tenant_id=t,customer_id=c.id).order_by(InternetSubscription.id.desc()).first()
 if not sub:return {"status":"not_subscribed","subscription":None}
 p=db.get(ISPPlan,sub.plan_id)
 return {"status":sub.status,"plan":p.name if p else "Package","speed_mbps":p.speed_mbps if p else None,
  "starts_at":sub.starts_at.isoformat() if sub.starts_at else None,"expires_at":sub.expires_at.isoformat() if sub.expires_at else None,
  "router_activation":sub.status=="active"}
@router.post("/admin/sync-usage")
def sync_usage(tenant_id:int,data:SyncIn,user:User=Depends(current_user),db:Session=Depends(get_db)):
 tenant_access(db,user,tenant_id,["isp_admin","network","support"]);device,secret=_get_router(db,tenant_id,data.router_id)
 users=_router_request(device,secret,"GET","ip/hotspot/user")
 if not isinstance(users,list):raise HTTPException(502,"Unexpected RouterOS user list.")
 count=0
 for sub in db.query(InternetSubscription).filter_by(tenant_id=tenant_id,router_id=device.id,status="active").all():
  item=next((x for x in users if x.get("name")==sub.hotspot_username),None)
  if item:
   db.add(InternetUsage(subscription_id=sub.id,bytes_in=int(item.get("bytes-in",0) or 0),bytes_out=int(item.get("bytes-out",0) or 0)));count+=1
 db.commit();return {"ok":True,"sampled_subscriptions":count}
@router.get("/usage")
def usage(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
 c,t=_customer_from_token(authorization,db);subs=db.query(InternetSubscription).filter_by(tenant_id=t,customer_id=c.id).all()
 ids=[s.id for s in subs]
 rows=db.query(InternetUsage).filter(InternetUsage.subscription_id.in_(ids)).order_by(InternetUsage.id.asc()).all() if ids else []
 total_in=rows[-1].bytes_in if rows else 0;total_out=rows[-1].bytes_out if rows else 0
 return {"download_bytes":total_in,"upload_bytes":total_out,"total_bytes":total_in+total_out,
  "last_sample_at":rows[-1].sampled_at.isoformat() if rows else None,"source":"RouterOS HotSpot counters; sampled when administrator syncs"}
@router.post("/admin/expire")
def expire(tenant_id:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
 tenant_access(db,user,tenant_id,["isp_admin","network"])
 expired=0
 for sub in db.query(InternetSubscription).filter(InternetSubscription.tenant_id==tenant_id,InternetSubscription.status.in_(["active","expiry_action_failed"])).all():
  if sub.expires_at and sub.expires_at<=datetime.utcnow():
   try:_deactivate(db,sub);expired+=1
   except HTTPException as exc:sub.status="expiry_action_failed";db.add(RouterJob(tenant_id=tenant_id,router_id=sub.router_id,customer_id=sub.customer_id,action="disconnect",mode="live",status="failed",detail=str(exc.detail)[:200]))
 db.commit();return {"ok":True,"expired":expired}

@router.post("/admin/routers/{router_id}/test")
def test_router(router_id:int,tenant_id:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
 tenant_access(db,user,tenant_id,["isp_admin","network"])
 device,secret=_get_router(db,tenant_id,router_id,require_enabled=False)
 result=_router_request(device,secret,"GET","system/resource",allow_when_disabled=True)
 identity=(result[0].get("board-name","MikroTik") if isinstance(result,list) and result else result.get("board-name","MikroTik") if isinstance(result,dict) else "MikroTik")
 device.enabled=True;db.commit()
 return {"ok":True,"router_id":device.id,"identity":identity,"live_execution_enabled":True}
@router.get("/hotspot-credentials")
def hotspot_credentials(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
 c,t=_customer_from_token(authorization,db)
 sub=db.query(InternetSubscription).filter_by(tenant_id=t,customer_id=c.id,status="active").order_by(InternetSubscription.id.desc()).first()
 if not sub:raise HTTPException(403,"No active paid subscription.")
 try:password=_fernet().decrypt(sub.encrypted_hotspot_password.encode()).decode()
 except Exception:raise HTTPException(503,"Could not retrieve the router access credential.")
 return {"username":sub.hotspot_username,"password":password,"expires_at":sub.expires_at.isoformat()}

@router.post("/admin/retry-activation")
def retry_activation(tenant_id:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
 tenant_access(db,user,tenant_id,["isp_admin","network"]);done=0;failed=0
 for sub in db.query(InternetSubscription).filter(InternetSubscription.tenant_id==tenant_id,
    InternetSubscription.status.in_(["paid_pending_activation","voucher_pending_activation"])).all():
  if sub.expires_at and sub.expires_at<=datetime.utcnow():
   sub.status="expired";continue
  try:_activate(db,sub);done+=1
  except HTTPException as exc:
   failed+=1
   db.add(RouterJob(tenant_id=tenant_id,router_id=sub.router_id,customer_id=sub.customer_id,action="provision",mode="live",status="failed",detail="Activation retry failed: "+str(exc.detail)[:160]))
 db.commit();return {"ok":True,"activated":done,"failed":failed}
