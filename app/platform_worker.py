"""Continuous MOBII outbox/webhook worker. Run as a separate Render worker service."""
import os,time,json,hmac,hashlib
from datetime import datetime,timedelta
import httpx
from cryptography.fernet import Fernet
from sqlalchemy.orm import Session
from .db import Session as SessionLocal
from .platform_foundations import EventOutbox
from .platform_operations import WebhookDestination,WebhookAttempt,_safe_webhook_url

def dispatch_batch(db:Session,limit:int=50):
    key=os.getenv("MOBII_WEBHOOK_ENCRYPTION_KEY","")
    if not key: raise RuntimeError("MOBII_WEBHOOK_ENCRYPTION_KEY is required")
    cipher=Fernet(key.encode())
    events=(db.query(EventOutbox).filter(EventOutbox.status=="pending")
            .order_by(EventOutbox.id).limit(max(1,min(limit,100))).all())
    sent=0
    for event in events:
        destinations=db.query(WebhookDestination).filter_by(tenant_id=event.tenant_id,active=True).all()
        for dest in destinations:
            attempt=db.query(WebhookAttempt).filter_by(destination_id=dest.id,event_id=event.id).first()
            now=datetime.utcnow()
            if attempt and (attempt.status=="delivered" or attempt.next_attempt_at>now):continue
            if attempt and attempt.attempts>=12:
                attempt.status="dead";db.commit();continue
            if not attempt:
                attempt=WebhookAttempt(destination_id=dest.id,event_id=event.id,status="pending",attempts=0)
                db.add(attempt);db.flush()
            attempt.attempts+=1
            try:
                _safe_webhook_url(dest.url)
                secret=cipher.decrypt(dest.secret_ciphertext.encode())
                body=json.dumps({"id":event.id,"type":event.event_type,"tenant_id":event.tenant_id,
                                 "payload":json.loads(event.payload_json)},
                                 separators=(",",":"),sort_keys=True).encode()
                sig=hmac.new(secret,body,hashlib.sha256).hexdigest()
                with httpx.Client(timeout=8,follow_redirects=False) as client:
                    response=client.post(dest.url,content=body,headers={
                        "Content-Type":"application/json","X-MOBII-Event":str(event.id),
                        "X-MOBII-Signature":"sha256="+sig})
                attempt.response_code=response.status_code
                if 200<=response.status_code<300:
                    attempt.status="delivered";attempt.delivered_at=now;attempt.error=""
                else:
                    attempt.status="pending";attempt.error=f"HTTP {response.status_code}"
                    attempt.next_attempt_at=now+timedelta(seconds=min(3600,2**min(attempt.attempts,10)))
            except Exception as exc:
                attempt.status="pending";attempt.error=str(exc)[:450]
                attempt.next_attempt_at=now+timedelta(seconds=min(3600,2**min(attempt.attempts,10)))
            db.commit();sent+=1
    return sent

def main():
    delay=max(2,int(os.getenv("MOBII_WORKER_POLL_SECONDS","10")))
    while True:
        db=SessionLocal()
        try: dispatch_batch(db)
        except Exception as exc: print("MOBII worker batch failed:",str(exc),flush=True)
        finally: db.close()
        time.sleep(delay)

if __name__=="__main__":main()
