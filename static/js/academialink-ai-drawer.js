(function(){
 const overlay=document.getElementById('al-ai-overlay');
 const launcher=document.getElementById('al-ai-launcher');
 const frame=document.getElementById('al-ai-frame');
 const close=document.getElementById('al-ai-close');
 if(!overlay||!launcher||!frame||!close)return;
 const open=(href)=>{
  let url;try{url=new URL(href||'/ai/',window.location.origin);}catch(e){url=new URL('/ai/',window.location.origin);}
  const moduleKey=url.searchParams.get('module')||document.body.dataset.aiModule||'';
  url.pathname='/ai/';url.searchParams.set('embedded','1');
  if(moduleKey)url.searchParams.set('module',moduleKey);
  if(!frame.src||frame.src!==url.href)frame.src=url.href;
  overlay.classList.add('is-open');overlay.setAttribute('aria-hidden','false');
  document.body.classList.add('al-ai-drawer-open');close.focus({preventScroll:true});
 };
 const dismiss=()=>{overlay.classList.remove('is-open');overlay.setAttribute('aria-hidden','true');document.body.classList.remove('al-ai-drawer-open');launcher.focus({preventScroll:true});};
 launcher.addEventListener('click',()=>open('/ai/'));
 close.addEventListener('click',dismiss);
 overlay.addEventListener('click',event=>{if(event.target===overlay)dismiss();});
 document.addEventListener('keydown',event=>{if(event.key==='Escape'&&overlay.classList.contains('is-open'))dismiss();});
 document.addEventListener('click',event=>{
  const link=event.target.closest('a[href]');if(!link||link.target==='_blank'||link.hasAttribute('download'))return;
  let url;try{url=new URL(link.href,window.location.origin);}catch(e){return;}
  if(url.origin!==window.location.origin||url.pathname!='/ai/')return;
  event.preventDefault();open(url.href);
 },true);
})();