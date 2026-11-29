from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from pydantic import BaseModel, Field\nimport os, uuid, shutil
from sqlalchemy import Column, Integer, String, Text, Float, DateTime, ForeignKey, Boolean
from sqlalchemy.orm import Session
from .db import Base, get_db
from .models import User, Service, DirectMessage, OrganizationProfile, ProviderProfile
from .security import current_user

router = APIRouter()
VIDEO_DIR=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","private_uploads","short_videos"))
os.makedirs(VIDEO_DIR,exist_ok=True)
MAX_VIDEO_BYTES=50*1024*1024
ALLOWED_VIDEO_TYPES={"video/mp4":".mp4","video/webm":".webm","video/quicktime":".mov"}
class ShortVideo(Base):
    __tablename__="make_your_day_videos"
    id=Column(Integer,primary_key=True)
    user_id=Column(Integer,ForeignKey("users.id"),index=True)
    caption=Column(String(2200),default="")
    stored_name=Column(String(100),unique=True)
    original_name=Column(String(255),default="")
    status=Column(String(20),default="published")
    views=Column(Integer,default=0)
    created_at=Column(DateTime,default=datetime.utcnow)
class ShortVideoLike(Base):
    __tablename__="make_your_day_likes"
    id=Column(Integer,primary_key=True)
    video_id=Column(Integer,ForeignKey("make_your_day_videos.id"),index=True)
    user_id=Column(Integer,ForeignKey("users.id"),index=True)
class ShortVideoComment(Base):
    __tablename__="make_your_day_comments"
    id=Column(Integer,primary_key=True)
    video_id=Column(Integer,ForeignKey("make_your_day_videos.id"),index=True)
    user_id=Column(Integer,ForeignKey("users.id"))
    body=Column(String(1000))
    created_at=Column(DateTime,default=datetime.utcnow)


class Notice(Base):
    __tablename__ = "superapp_notifications"
    id=Column(Integer, primary_key=True); user_id=Column(Integer, ForeignKey("users.id"), index=True)
    title=Column(String(180)); body=Column(Text, default=""); kind=Column(String(40), default="general")
    read=Column(Boolean, default=False); created_at=Column(DateTime, default=datetime.utcnow)

class Follow(Base):
    __tablename__ = "superapp_follows"
    id=Column(Integer, primary_key=True); follower_id=Column(Integer, ForeignKey("users.id"))
    followed_id=Column(Integer, ForeignKey("users.id")); created_at=Column(DateTime, default=datetime.utcnow)

class Group(Base):
    __tablename__ = "superapp_groups"
    id=Column(Integer, primary_key=True); owner_id=Column(Integer, ForeignKey("users.id"))
    name=Column(String(160)); description=Column(Text, default=""); visibility=Column(String(20), default="public")
    created_at=Column(DateTime, default=datetime.utcnow)

class GroupMember(Base):
    __tablename__ = "superapp_group_members"
    id=Column(Integer, primary_key=True); group_id=Column(Integer, ForeignKey("superapp_groups.id"))
    user_id=Column(Integer, ForeignKey("users.id")); role=Column(String(20), default="member")
    joined_at=Column(DateTime, default=datetime.utcnow)

class Product(Base):
    __tablename__ = "superapp_products"
    id=Column(Integer, primary_key=True); seller_id=Column(Integer, ForeignKey("users.id"), index=True)
    title=Column(String(180)); description=Column(Text, default=""); category=Column(String(80), default="general")
    price=Column(Float, default=0); currency=Column(String(5), default="KES")
    stock=Column(Integer, default=0); active=Column(Boolean, default=True)
    created_at=Column(DateTime, default=datetime.utcnow)

class Order(Base):
    __tablename__ = "superapp_orders"
    id=Column(Integer, primary_key=True); buyer_id=Column(Integer, ForeignKey("users.id"), index=True)
    seller_id=Column(Integer, ForeignKey("users.id")); product_id=Column(Integer, ForeignKey("superapp_products.id"))
    quantity=Column(Integer, default=1); unit_price=Column(Float); total=Column(Float)
    status=Column(String(30), default="placed"); payment_status=Column(String(30), default="unpaid")
    created_at=Column(DateTime, default=datetime.utcnow)

class Appointment(Base):
    __tablename__ = "superapp_appointments"
    id=Column(Integer, primary_key=True); customer_id=Column(Integer, ForeignKey("users.id"))
    provider_id=Column(Integer, ForeignKey("users.id")); service_id=Column(Integer, ForeignKey("services.id"), nullable=True)
    appointment_type=Column(String(40), default="general"); scheduled_at=Column(String(60), default="")
    notes=Column(Text, default=""); status=Column(String(30), default="requested")
    created_at=Column(DateTime, default=datetime.utcnow)

class JobListing(Base):
    __tablename__ = "superapp_jobs"
    id=Column(Integer, primary_key=True); organization_id=Column(Integer, ForeignKey("users.id"))
    title=Column(String(180)); description=Column(Text, default=""); location=Column(String(180), default="")
    job_type=Column(String(40), default="full-time"); active=Column(Boolean, default=True)
    created_at=Column(DateTime, default=datetime.utcnow)

class PlatformReport(Base):
    __tablename__ = "superapp_reports"
    id=Column(Integer, primary_key=True); reporter_id=Column(Integer, ForeignKey("users.id"))
    target_user_id=Column(Integer, ForeignKey("users.id"), nullable=True)
    category=Column(String(60)); details=Column(Text); status=Column(String(30), default="open")
    created_at=Column(DateTime, default=datetime.utcnow)

class RewardEntry(Base):
    __tablename__ = "superapp_rewards"
    id=Column(Integer, primary_key=True); user_id=Column(Integer, ForeignKey("users.id"), index=True)
    points=Column(Integer); reason=Column(String(180)); created_at=Column(DateTime, default=datetime.utcnow)

def pack(o):
    return {c.name: getattr(o,c.name) for c in o.__table__.columns}

def notify(db, uid, title, body, kind="general"):
    db.add(Notice(user_id=uid,title=title,body=body,kind=kind))

class FollowIn(BaseModel):
    user_id:int
class GroupIn(BaseModel):
    name:str=Field(min_length=2,max_length=160)
    description:str=""
    visibility:str="public"
class ProductIn(BaseModel):
    title:str=Field(min_length=2,max_length=180)
    description:str=""
    category:str="general"
    price:float=Field(ge=0)
    stock:int=Field(ge=0)
class BuyIn(BaseModel):
    quantity:int=Field(ge=1,le=100)
class AppointmentIn(BaseModel):
    provider_id:int
    service_id:int|None=None
    appointment_type:str="general"
    scheduled_at:str=""
    notes:str=""
class JobIn(BaseModel):
    title:str=Field(min_length=3,max_length=180)
    description:str=""
    location:str=""
    job_type:str="full-time"
class ReportIn(BaseModel):
    target_user_id:int|None=None
    category:str
    details:str=Field(min_length=5,max_length=3000)

@router.get("/api/superapp/notifications")
def notifications(u:User=Depends(current_user),db:Session=Depends(get_db)):
    return [pack(x) for x in db.query(Notice).filter_by(user_id=u.id).order_by(Notice.id.desc()).limit(100)]
@router.post("/api/superapp/notifications/{nid}/read")
def read_notice(nid:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    n=db.get(Notice,nid)
    if not n or n.user_id!=u.id: raise HTTPException(404,"Notification not found")
    n.read=True;db.commit();return {"ok":True}

@router.post("/api/superapp/follow")
def follow(b:FollowIn,u:User=Depends(current_user),db:Session=Depends(get_db)):
    target=db.get(User,b.user_id)
    if not target or target.id==u.id or target.status!="active": raise HTTPException(400,"Invalid account")
    existing=db.query(Follow).filter_by(follower_id=u.id,followed_id=target.id).first()
    if existing: return {"ok":True,"following":True}
    db.add(Follow(follower_id=u.id,followed_id=target.id));notify(db,target.id,"New follower",f"{u.name} followed your profile","social")
    db.commit();return {"ok":True,"following":True}
@router.delete("/api/superapp/follow/{user_id}")
def unfollow(user_id:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    db.query(Follow).filter_by(follower_id=u.id,followed_id=user_id).delete();db.commit();return {"ok":True}
@router.get("/api/superapp/following")
def following(u:User=Depends(current_user),db:Session=Depends(get_db)):
    return [{"user_id":x.followed_id,"name":(db.get(User,x.followed_id).name if db.get(User,x.followed_id) else "")} for x in db.query(Follow).filter_by(follower_id=u.id).all()]

@router.get("/api/superapp/groups")
def groups(u:User=Depends(current_user),db:Session=Depends(get_db)):
    return [pack(g) for g in db.query(Group).order_by(Group.id.desc()).limit(100)]
@router.post("/api/superapp/groups")
def create_group(b:GroupIn,u:User=Depends(current_user),db:Session=Depends(get_db)):
    if b.visibility not in ("public","private"): raise HTTPException(400,"Invalid visibility")
    g=Group(owner_id=u.id,name=b.name,description=b.description,visibility=b.visibility);db.add(g);db.flush()
    db.add(GroupMember(group_id=g.id,user_id=u.id,role="admin"));db.commit();db.refresh(g);return pack(g)
@router.post("/api/superapp/groups/{gid}/join")
def join_group(gid:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    g=db.get(Group,gid)
    if not g: raise HTTPException(404,"Group not found")
    if g.visibility=="private" and g.owner_id!=u.id: raise HTTPException(403,"This group is private")
    if not db.query(GroupMember).filter_by(group_id=gid,user_id=u.id).first():
        db.add(GroupMember(group_id=gid,user_id=u.id));notify(db,g.owner_id,"New group member",f"{u.name} joined {g.name}","community")
        db.commit()
    return {"ok":True}
@router.get("/api/superapp/groups/{gid}/members")
def group_members(gid:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    g=db.get(Group,gid)
    if not g: raise HTTPException(404)
    if not db.query(GroupMember).filter_by(group_id=gid,user_id=u.id).first(): raise HTTPException(403,"Join this group first")
    return [{"user_id":m.user_id,"name":(db.get(User,m.user_id).name if db.get(User,m.user_id) else ""),"role":m.role} for m in db.query(GroupMember).filter_by(group_id=gid).all()]

@router.get("/api/superapp/products")
def products(q:str="",category:str="",db:Session=Depends(get_db)):
    query=db.query(Product).filter_by(active=True)
    if category: query=query.filter(Product.category==category)
    if q: query=query.filter(Product.title.ilike(f"%{q[:80]}%"))
    return [{**pack(p),"seller_name":(db.get(User,p.seller_id).name if db.get(User,p.seller_id) else "Seller")} for p in query.order_by(Product.id.desc()).limit(100).all()]
@router.post("/api/superapp/products")
def add_product(b:ProductIn,u:User=Depends(current_user),db:Session=Depends(get_db)):
    p=Product(seller_id=u.id,title=b.title,description=b.description,category=b.category[:80],price=b.price,stock=b.stock)
    db.add(p);db.commit();db.refresh(p);return pack(p)
@router.post("/api/superapp/products/{pid}/buy")
def buy_product(pid:int,b:BuyIn,u:User=Depends(current_user),db:Session=Depends(get_db)):
    p=db.get(Product,pid)
    if not p or not p.active or p.stock<b.quantity: raise HTTPException(400,"Product unavailable or insufficient stock")
    if p.seller_id==u.id: raise HTTPException(400,"You cannot buy your own listing")
    p.stock-=b.quantity
    o=Order(buyer_id=u.id,seller_id=p.seller_id,product_id=p.id,quantity=b.quantity,unit_price=p.price,total=p.price*b.quantity)
    db.add(o);db.flush();notify(db,p.seller_id,"New marketplace order",f"Order #{o.id} was placed. Payment is not yet collected.","order")
    db.commit();db.refresh(o);return {**pack(o),"message":"Order placed. Payment is not processed in this version."}
@router.get("/api/superapp/orders")
def orders(u:User=Depends(current_user),db:Session=Depends(get_db)):
    rows=db.query(Order).filter((Order.buyer_id==u.id)|(Order.seller_id==u.id)).order_by(Order.id.desc()).limit(100).all()
    return [pack(o) for o in rows]

@router.post("/api/superapp/appointments")
def request_appointment(b:AppointmentIn,u:User=Depends(current_user),db:Session=Depends(get_db)):
    p=db.get(User,b.provider_id)
    if not p or p.status!="active" or p.id==u.id: raise HTTPException(400,"Invalid provider account")
    a=Appointment(customer_id=u.id,provider_id=p.id,service_id=b.service_id,appointment_type=b.appointment_type,
                  scheduled_at=b.scheduled_at,notes=b.notes)
    db.add(a);db.flush();notify(db,p.id,"Appointment request",f"{u.name} requested an appointment.","booking")
    db.commit();db.refresh(a);return pack(a)
@router.get("/api/superapp/appointments")
def appointments(u:User=Depends(current_user),db:Session=Depends(get_db)):
    return [pack(a) for a in db.query(Appointment).filter((Appointment.customer_id==u.id)|(Appointment.provider_id==u.id)).order_by(Appointment.id.desc()).limit(100)]

@router.get("/api/superapp/jobs")
def jobs(db:Session=Depends(get_db)):
    visible=[]
    for j in db.query(JobListing).filter_by(active=True).order_by(JobListing.id.desc()).limit(100).all():
        owner=db.get(User,j.organization_id)
        if not owner or owner.status!="active": continue
        if owner.role=="organization":
            org=db.query(OrganizationProfile).filter_by(user_id=owner.id).first()
            if not org or org.verification_status!="approved": continue
        visible.append(pack(j))
    return visible
@router.post("/api/superapp/jobs")
def post_job(b:JobIn,u:User=Depends(current_user),db:Session=Depends(get_db)):
    if u.role not in ("organization","provider") and not u.role in ("super","operations"):
        raise HTTPException(403,"Only verified business accounts or platform staff can publish jobs")
    if u.role=="organization":
        org=db.query(OrganizationProfile).filter_by(user_id=u.id).first()
        if not org or org.verification_status!="approved": raise HTTPException(403,"Your organisation must be verified before publishing jobs")
    if u.role=="provider":
        from .models import ProviderProfile
        profile=db.query(ProviderProfile).filter_by(user_id=u.id).first()
        if not profile or profile.verification_status!="approved": raise HTTPException(403,"Your provider account must be verified before publishing jobs")
    j=JobListing(organization_id=u.id,title=b.title,description=b.description,location=b.location,job_type=b.job_type)
    db.add(j);db.commit();db.refresh(j);return pack(j)

@router.post("/api/superapp/reports")
def report(b:ReportIn,u:User=Depends(current_user),db:Session=Depends(get_db)):
    if b.target_user_id==u.id: raise HTTPException(400,"You cannot report your own account")
    r=PlatformReport(reporter_id=u.id,target_user_id=b.target_user_id,category=b.category[:60],details=b.details)
    db.add(r);db.commit();return {"ok":True,"message":"Report sent to the safety team"}
@router.get("/api/superapp/rewards")
def rewards(u:User=Depends(current_user),db:Session=Depends(get_db)):
    entries=db.query(RewardEntry).filter_by(user_id=u.id).order_by(RewardEntry.id.desc()).limit(100).all()
    return {"points":sum(x.points for x in entries),"history":[pack(x) for x in entries]}
@router.get("/api/superapp/search")
def global_search(q:str,u:User=Depends(current_user),db:Session=Depends(get_db)):
    term=q.strip()[:80]
    if len(term)<2: return {"people":[],"services":[],"products":[]}
    people=[{"id":x.id,"name":x.name,"role":x.role} for x in db.query(User).filter(User.status=="active",User.name.ilike(f"%{term}%")).limit(20).all()]
    services=[{"id":x.id,"name":x.name,"description":x.description} for x in db.query(Service).filter(Service.active==True,Service.name.ilike(f"%{term}%")).limit(20).all()]
    products=[{"id":x.id,"title":x.title,"price":x.price,"currency":x.currency} for x in db.query(Product).filter(Product.active==True,Product.title.ilike(f"%{term}%")).limit(20).all()]
    return {"people":people,"services":services,"products":products}

class GroupMessage(Base):
    __tablename__ = "superapp_group_messages"
    id=Column(Integer, primary_key=True); group_id=Column(Integer, ForeignKey("superapp_groups.id"))
    sender_id=Column(Integer, ForeignKey("users.id")); body=Column(Text); created_at=Column(DateTime, default=datetime.utcnow)

class UserBlock(Base):
    __tablename__ = "superapp_user_blocks"
    id=Column(Integer, primary_key=True); blocker_id=Column(Integer, ForeignKey("users.id"))
    blocked_id=Column(Integer, ForeignKey("users.id")); created_at=Column(DateTime, default=datetime.utcnow)

class GroupMessageIn(BaseModel):
    body:str=Field(min_length=1,max_length=4000)

@router.get("/api/superapp/groups/{gid}/messages")
def group_messages(gid:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    if not db.query(GroupMember).filter_by(group_id=gid,user_id=u.id).first():
        raise HTTPException(403,"Join this group to view its messages")
    return [{"id":m.id,"sender_id":m.sender_id,"sender_name":(db.get(User,m.sender_id).name if db.get(User,m.sender_id) else "Member"),"body":m.body,"created_at":m.created_at} for m in db.query(GroupMessage).filter_by(group_id=gid).order_by(GroupMessage.id.desc()).limit(100).all()][::-1]

@router.post("/api/superapp/groups/{gid}/messages")
def send_group_message(gid:int,b:GroupMessageIn,u:User=Depends(current_user),db:Session=Depends(get_db)):
    if not db.query(GroupMember).filter_by(group_id=gid,user_id=u.id).first():
        raise HTTPException(403,"Join this group to send messages")
    m=GroupMessage(group_id=gid,sender_id=u.id,body=b.body.strip());db.add(m);db.commit();db.refresh(m)
    return {"id":m.id,"sender_id":m.sender_id,"sender_name":u.name,"body":m.body,"created_at":m.created_at}

class BlockIn(BaseModel):
    user_id:int
@router.post("/api/superapp/block")
def block_user(b:BlockIn,u:User=Depends(current_user),db:Session=Depends(get_db)):
    if b.user_id==u.id or not db.get(User,b.user_id): raise HTTPException(400,"Invalid account")
    if not db.query(UserBlock).filter_by(blocker_id=u.id,blocked_id=b.user_id).first():
        db.add(UserBlock(blocker_id=u.id,blocked_id=b.user_id));db.commit()
    return {"ok":True}
@router.delete("/api/superapp/block/{user_id}")
def unblock_user(user_id:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    db.query(UserBlock).filter_by(blocker_id=u.id,blocked_id=user_id).delete();db.commit();return {"ok":True}

def video_pack(v,db,u=None):
    owner=db.get(User,v.user_id)
    likes=db.query(ShortVideoLike).filter_by(video_id=v.id).count()
    comments=db.query(ShortVideoComment).filter_by(video_id=v.id).count()
    liked=bool(u and db.query(ShortVideoLike).filter_by(video_id=v.id,user_id=u.id).first())
    return {"id":v.id,"creator_id":v.user_id,"creator_name":owner.name if owner else "Mobi creator",
            "creator_role":owner.role if owner else "creator","caption":v.caption,"video_url":f"/api/superapp/videos/{v.id}/file",
            "likes":likes,"comments":comments,"views":v.views,"liked":liked,"created_at":v.created_at}
@router.get("/api/superapp/videos")
def video_feed(u:User=Depends(current_user),db:Session=Depends(get_db),offset:int=0):
    blocked=[x.blocked_id for x in db.query(UserBlock).filter_by(blocker_id=u.id).all()]
    blocked_by=[x.blocker_id for x in db.query(UserBlock).filter_by(blocked_id=u.id).all()]
    hidden=set(blocked+blocked_by+[u.id*0])
    rows=db.query(ShortVideo).filter(ShortVideo.status=="published",~ShortVideo.user_id.in_(hidden)).order_by(ShortVideo.id.desc()).offset(max(0,offset)).limit(30).all()
    return [video_pack(v,db,u) for v in rows]
@router.post("/api/superapp/videos")
async def upload_short_video(file:UploadFile=File(...),caption:str=Form(""),u:User=Depends(current_user),db:Session=Depends(get_db)):
    if u.status!="active": raise HTTPException(403,"Account is not active")
    if len(caption)>2200: raise HTTPException(400,"Caption must be 2,200 characters or fewer")
    ctype=(file.content_type or "").lower()
    if ctype not in ALLOWED_VIDEO_TYPES: raise HTTPException(400,"Upload an MP4, WebM or MOV video")
    stored=uuid.uuid4().hex+ALLOWED_VIDEO_TYPES[ctype]
    path=os.path.join(VIDEO_DIR,stored);size=0
    try:
        with open(path,"wb") as out:
            while True:
                chunk=await file.read(1024*1024)
                if not chunk: break
                size+=len(chunk)
                if size>MAX_VIDEO_BYTES: raise HTTPException(413,"Video is larger than 50 MB")
                out.write(chunk)
        if size==0: raise HTTPException(400,"The selected video is empty")
        v=ShortVideo(user_id=u.id,caption=caption.strip(),stored_name=stored,original_name=(file.filename or "video")[:255])
        db.add(v);db.commit();db.refresh(v)
        return video_pack(v,db,u)
    except Exception:
        if os.path.exists(path): os.remove(path)
        raise
    finally: await file.close()
@router.get("/api/superapp/videos/{video_id}/file")
def stream_short_video(video_id:int,db:Session=Depends(get_db)):
    from fastapi.responses import FileResponse
    v=db.get(ShortVideo,video_id)
    if not v or v.status!="published": raise HTTPException(404,"Video not found")
    path=os.path.join(VIDEO_DIR,v.stored_name)
    if not os.path.isfile(path): raise HTTPException(404,"Video file unavailable")
    ext=os.path.splitext(v.stored_name)[1].lower()
    media={".mp4":"video/mp4",".webm":"video/webm",".mov":"video/quicktime"}.get(ext,"application/octet-stream")
    return FileResponse(path,media_type=media,filename="make-your-day"+ext)
@router.post("/api/superapp/videos/{video_id}/like")
def like_short_video(video_id:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    v=db.get(ShortVideo,video_id)
    if not v or v.status!="published": raise HTTPException(404,"Video not found")
    row=db.query(ShortVideoLike).filter_by(video_id=video_id,user_id=u.id).first()
    if row: db.delete(row);liked=False
    else: db.add(ShortVideoLike(video_id=video_id,user_id=u.id));liked=True
    db.commit()
    return {"liked":liked,"likes":db.query(ShortVideoLike).filter_by(video_id=video_id).count()}
class ShortCommentIn(BaseModel):
    body:str=Field(min_length=1,max_length=1000)
@router.get("/api/superapp/videos/{video_id}/comments")
def short_video_comments(video_id:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    if not db.get(ShortVideo,video_id): raise HTTPException(404,"Video not found")
    rows=db.query(ShortVideoComment).filter_by(video_id=video_id).order_by(ShortVideoComment.id.asc()).limit(100).all()
    return [{"id":x.id,"user_id":x.user_id,"name":(db.get(User,x.user_id).name if db.get(User,x.user_id) else "Member"),"body":x.body,"created_at":x.created_at} for x in rows]
@router.post("/api/superapp/videos/{video_id}/comments")
def add_short_video_comment(video_id:int,b:ShortCommentIn,u:User=Depends(current_user),db:Session=Depends(get_db)):
    v=db.get(ShortVideo,video_id)
    if not v or v.status!="published": raise HTTPException(404,"Video not found")
    x=ShortVideoComment(video_id=video_id,user_id=u.id,body=b.body.strip());db.add(x);db.commit();db.refresh(x)
    return {"id":x.id,"user_id":u.id,"name":u.name,"body":x.body,"created_at":x.created_at}
@router.post("/api/superapp/videos/{video_id}/report")
def report_short_video(video_id:int,u:User=Depends(current_user),db:Session=Depends(get_db)):
    v=db.get(ShortVideo,video_id)
    if not v or v.user_id==u.id: raise HTTPException(400,"Invalid video")
    r=PlatformReport(reporter_id=u.id,target_user_id=v.user_id,category="video_content",details=f"Report about Make Your Day video #{video_id}")
    db.add(r);db.commit();return {"ok":True,"message":"Report sent to the safety team"}
