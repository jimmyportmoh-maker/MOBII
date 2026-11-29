const CACHE='mobi-hub-shell-v2';
const CORE=['/global','/app','/superapp','/communication','/entertainment','/static/manifest.webmanifest','/static/mobi-icon.svg'];
self.addEventListener('install',event=>{event.waitUntil(caches.open(CACHE).then(c=>c.addAll(CORE)).then(()=>self.skipWaiting()));});
self.addEventListener('activate',event=>{event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('mobi-hub-shell-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim()));});
self.addEventListener('fetch',event=>{
 const req=event.request,url=new URL(req.url);
 if(req.method!=='GET'||url.origin!==self.location.origin||url.pathname.startsWith('/api/'))return;
 event.respondWith(fetch(req).then(res=>{
  if(res.ok)caches.open(CACHE).then(c=>c.put(req,res.clone()));
  return res;
 }).catch(()=>caches.match(req).then(saved=>saved||(req.mode==='navigate'?caches.match('/global'):Response.error()))));
});