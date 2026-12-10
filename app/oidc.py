"""OIDC authorization-code login for an externally managed identity provider."""
import os,secrets
from datetime import datetime,timedelta
import jwt,httpx
from fastapi import APIRouter,Depends,HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from .db import get_db
from .models import User
from .security import SECRET,make_token

router=APIRouter(prefix="/api/auth/oidc",tags=["MOBII SSO"])

@router.get("/login")
def oidc_login():
    issuer=os.getenv("OIDC_ISSUER","").rstrip("/")
    client=os.getenv("OIDC_CLIENT_ID","")
    redirect=os.getenv("OIDC_REDIRECT_URI","")
    if not issuer or not client or not redirect.startswith("https://"):
        raise HTTPException(503,"OIDC is not configured with a trusted HTTPS callback")
    try:
        metadata=httpx.get(issuer+"/.well-known/openid-configuration",timeout=8).json()
        if metadata.get("issuer","").rstrip("/")!=issuer:raise ValueError("issuer mismatch")
        endpoint=metadata["authorization_endpoint"]
    except Exception:raise HTTPException(503,"OIDC discovery failed")
    state=secrets.token_urlsafe(24);nonce=secrets.token_urlsafe(24)
    signed=jwt.encode({"state":state,"nonce":nonce,"exp":datetime.utcnow()+timedelta(minutes=5)},SECRET,"HS256")
    from urllib.parse import urlencode
    url=endpoint+"?"+urlencode({"response_type":"code","client_id":client,"redirect_uri":redirect,
        "scope":"openid email profile","state":signed,"nonce":nonce})
    return RedirectResponse(url)

@router.get("/callback")
def oidc_callback(code:str,state:str,db:Session=Depends(get_db)):
    issuer=os.getenv("OIDC_ISSUER","").rstrip("/")
    try:state_data=jwt.decode(state,SECRET,algorithms=["HS256"])
    except Exception:raise HTTPException(400,"Invalid or expired SSO state")
    if not issuer:raise HTTPException(503,"OIDC is not configured")
    try:
        metadata=httpx.get(issuer+"/.well-known/openid-configuration",timeout=8).json()
        token=httpx.post(metadata["token_endpoint"],data={
            "grant_type":"authorization_code","code":code,
            "redirect_uri":os.getenv("OIDC_REDIRECT_URI"),
            "client_id":os.getenv("OIDC_CLIENT_ID"),
            "client_secret":os.getenv("OIDC_CLIENT_SECRET")},
            timeout=10).json()
        id_token=token["id_token"]
        jwks=httpx.get(metadata["jwks_uri"],timeout=8).json()
        from jwt import PyJWKClient
        signing_key=PyJWKClient(metadata["jwks_uri"]).get_signing_key_from_jwt(id_token).key
        claims=jwt.decode(id_token,signing_key,algorithms=["RS256","ES256"],
            audience=os.getenv("OIDC_CLIENT_ID"),issuer=issuer,options={"require":["exp","iat","sub","iss","aud"]})
        if claims.get("nonce")!=state_data["nonce"] or claims.get("email_verified") is not True:
            raise ValueError("nonce or verified email check failed")
    except Exception:raise HTTPException(401,"SSO identity could not be verified")
    user=db.query(User).filter_by(email=str(claims.get("email","")).lower()).first()
    if not user or user.status!="active":raise HTTPException(403,"SSO account is not pre-provisioned or active")
    return {"access_token":make_token(user),"token_type":"bearer","role":user.role}
