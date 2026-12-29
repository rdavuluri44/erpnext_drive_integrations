/* Cloud Mail picker bridge for ownCloud Web 12.5.0. No token leaves Files. */
(()=>{'use strict';
 const MAIL='https://mail.example.com';
 const params=new URLSearchParams(location.search);
 const pendingKey='office-mail-picker.pending';
 // Mail names the window 'office-file-picker-<nonce>'. Web's sign-in can drop the query before this script runs
 // (P126, 30 November 2026), so the window's name is the fallback. A name never restarts the 10-minute limit.
 const named=(/file-picker-([a-f0-9-]{36})$/.exec(window.name||'')||[])[1];
 const supplied=params.get('office-mail-picker')||named;
 let stored=null;try{stored=JSON.parse(sessionStorage.getItem(pendingKey)||'null');}catch{}
 if(supplied&&/^[a-f0-9-]{36}$/.test(supplied)&&(supplied!==named||stored?.nonce!==supplied))sessionStorage.setItem(pendingKey,JSON.stringify({nonce:supplied,at:Date.now()}));
 let pending;
 try{pending=JSON.parse(sessionStorage.getItem(pendingKey)||'null');}catch{return;}
 if(!pending||Date.now()-pending.at>10*60*1000||!window.opener)return;
 const nonce=pending.nonce;
 let busy=false,answered=null;
 /* What Mail says to the place: 'heard' at once, then 'send' when it needs the file itself (P182). An older Mail says nothing. */
 window.addEventListener('message',(event)=>{if(event.origin===MAIL&&event.source===window.opener&&event.data?.nonce===nonce&&answered)answered(event.data);});
 const place=(data)=>new Promise((resolve)=>{
  let timer=setTimeout(()=>resolve(null),1500);
  answered=(said)=>{if(said.name==='office-picker:heard')clearTimeout(timer);if(said.name==='office-picker:send'){clearTimeout(timer);resolve(Number(said.most)||0);}};
  reply('office-picker:place',data);
 });
 const reply=(name,data={},transfer=[])=>window.opener.postMessage({name,nonce,...data},MAIL,transfer);
 const token=async()=>{
  const r=await fetch('/config.json',{credentials:'same-origin'});if(!r.ok)throw Error('Files configuration is unavailable.');
  const c=await r.json();const authority=c.openIdConnect.authority;const client=c.openIdConnect.client_id;
  const key='oc_oAuth.user:'+authority+':'+client;
  for(const storage of [sessionStorage,localStorage]){
   let user;try{user=JSON.parse(storage.getItem(key)||'null');}catch{continue;}
   if(user?.access_token&&user.expires_at>Date.now()/1000+5)return user.access_token;
  }
  throw Error('Your Files session needs refreshing. Sign in to Files and select the file again.');
 };
 window.addEventListener('message',async(event)=>{
  if(event.origin!==location.origin||event.source!==window||busy)return;
  if(event.data?.name==='owncloud-embed:cancel'){reply('office-picker:cancel');return;}
  if(event.data?.name!=='owncloud-embed:file-pick')return;
  const resource=event.data.data?.resource;
  if(!resource||resource.isFolder||typeof resource.webDavPath!=='string')return;
  busy=true;
  try{
   const path=resource.webDavPath;
   if(path.includes('://')||path.split('/').some(s=>decodeURIComponent(s)==='..'))throw Error('Invalid Files path.');
   const encoded=path.split('/').map(s=>encodeURIComponent(decodeURIComponent(s))).join('/');
   const url=new URL(encoded.startsWith('/dav/')?encoded:'/dav/'+encoded.replace(/^\//,''),location.origin);
   if(url.origin!==location.origin||!url.pathname.startsWith('/dav/'))throw Error('Invalid Files origin.');
   const [,space,inside]=/^\/dav\/spaces\/([^/]+)\/(.+)$/.exec(url.pathname)||[];
   const most=space?await place({space:decodeURIComponent(space),path:decodeURIComponent(inside),filename:resource.name,contentType:resource.mimeType||'application/octet-stream'}):null;
   const limit=most||25*1024*1024,tooLarge='Choose a file smaller than '+Math.floor(limit/1024/1024)+' MB.';
   if(Number(resource.size)>limit)throw Error(tooLarge);
   const response=await fetch(url,{headers:{Authorization:'Bearer '+await token()},credentials:'omit'});
   if(!response.ok)throw Error('Files could not download this document ('+response.status+').');
   const length=Number(response.headers.get('Content-Length'));
   if(length>limit)throw Error(tooLarge);
   const file=await response.blob();if(file.size>limit)throw Error(tooLarge);
   const bytes=most?null:await file.arrayBuffer();
   reply('office-picker:file',{...(most?{file}:{bytes}),filename:resource.name,contentType:resource.mimeType||response.headers.get('Content-Type')||'application/octet-stream'},bytes?[bytes]:[]);
   sessionStorage.removeItem(pendingKey);window.name='';
  }catch(error){reply('office-picker:error',{error:error instanceof Error?error.message:'Files attachment failed.'});busy=false;}
 });
})();
