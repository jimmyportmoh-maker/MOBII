(()=>{
 const add=()=>{
  if(document.getElementById('mobiInstallButton'))return;
  const b=document.createElement('button');b.id='mobiInstallButton';b.type='button';b.textContent='⬇ Install MOBI HUB';
  Object.assign(b.style,{position:'fixed',zIndex:'10000',top:'76px',right:'14px',padding:'11px 15px',border:0,borderRadius:'24px',background:'#087b59',color:'#fff',font:'700 14px system-ui',boxShadow:'0 4px 16px #0003',cursor:'pointer'});
  document.body.appendChild(b);
  let promptEvent=null;
  const standalone=()=>matchMedia('(display-mode: standalone)').matches||navigator.standalone===true;
  if(standalone())b.remove();
  window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();promptEvent=e;b.textContent='⬇ Download MOBI HUB App';});
  window.addEventListener('appinstalled',()=>{promptEvent=null;b.remove();});
  b.addEventListener('click',async()=>{
   if(promptEvent){promptEvent.prompt();await promptEvent.userChoice;promptEvent=null;return;}
   if(/iphone|ipad|ipod/i.test(navigator.userAgent)){alert('To install MOBI HUB on iPhone: tap Share, then Add to Home Screen.');return;}
   alert('To install MOBI HUB: open this page in Chrome, tap the browser menu (⋮), then choose Install app or Add to Home screen. The installed app keeps the same MOBI HUB pages and account.');
  });
 };
 if('serviceWorker' in navigator){window.addEventListener('load',()=>navigator.serviceWorker.register('/sw.js').catch(()=>{}));}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',add);else add();
})();