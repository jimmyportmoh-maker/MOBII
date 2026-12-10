"""Shared Redis controls and dependency circuit-breaker primitives."""
import os, time
from fastapi import HTTPException

def redis_client():
    url=os.getenv("REDIS_URL","").strip()
    if not url:
        if os.getenv("APP_ENV","").lower()=="production":
            raise RuntimeError("REDIS_URL is required in production")
        return None
    try:
        import redis
        client=redis.Redis.from_url(url,decode_responses=True,socket_connect_timeout=2,socket_timeout=2)
        client.ping()
        return client
    except Exception as exc:
        raise RuntimeError("Redis is configured but unavailable") from exc

_RATE_LUA = """
local n=redis.call('INCR',KEYS[1])
if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end
return n
"""

def enforce_rate_limit(identity:str, limit:int=60, window:int=60):
    client=redis_client()
    if client is None:
        # Local development only. Production must use Redis to coordinate instances.
        return {"remaining":limit-1,"backend":"development-no-shared-store"}
    bucket=int(time.time())//window
    count=int(client.eval(_RATE_LUA,1,f"mobii:rate:{identity}:{bucket}",window))
    if count>limit:
        raise HTTPException(429,"API rate limit exceeded",headers={"Retry-After":str(window-(int(time.time())%window))})
    return {"remaining":max(0,limit-count),"backend":"redis"}

def circuit_is_open(dependency:str)->bool:
    client=redis_client()
    if client is None:return False
    return client.get(f"mobii:circuit:{dependency}:state")=="open"

def record_circuit(dependency:str,success:bool,threshold:int=5,cooldown:int=30):
    client=redis_client()
    if client is None:return {"state":"local-unavailable"}
    key=f"mobii:circuit:{dependency}"
    if success:
        client.delete(key)
        client.delete(key+":state")
        return {"state":"closed"}
    failures=client.incr(key)
    client.expire(key, max(cooldown*4,120))
    if failures>=threshold:
        client.setex(key+":state",cooldown,"open")
        return {"state":"open","failures":failures}
    return {"state":"closed","failures":failures}

def guarded_call(dependency:str,func,*args,**kwargs):
    if circuit_is_open(dependency):
        raise RuntimeError(f"Circuit open for dependency: {dependency}")
    try:
        result=func(*args,**kwargs)
        record_circuit(dependency,True)
        return result
    except Exception:
        record_circuit(dependency,False)
        raise
