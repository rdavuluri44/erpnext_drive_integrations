"use client";

import {useEffect,useRef,useState} from 'react';
import {Cloud,Loader2} from '@/components/icons';
import {Button} from '@/components/ui/button';
import {toast} from '@/stores/toast-store';
import {fileLimits,fromDrive} from '@/lib/cloud-mail-client';
import {Refusal} from '@/lib/cloud-mail-files';

const FILES='https://drive.example.com';
const MAX_BYTES=25*1024*1024;

type Named={blobId:string;name:string;type:string;size:number};
/** Uses an independent Files browser session; mail never receives a Files token.
 *  P182: Files first says where the file lies. A project's file is only named, so no copy is made; for any other Files is asked for the file itself. */
export function OwncloudAttachButton({onFiles,onNamed}:{onFiles:(files:File[])=>Promise<void>;onNamed:(file:Named)=>void}) {
 const [busy,setBusy]=useState(false);
 const pending=useRef<{popup:Window;nonce:string;timer:ReturnType<typeof setInterval>}|null>(null);
 const addFiles=useRef(onFiles);addFiles.current=onFiles;
 const addNamed=useRef(onNamed);addNamed.current=onNamed;
 const clear=()=>{if(pending.current)clearInterval(pending.current.timer);pending.current=null;setBusy(false);};
 useEffect(()=>{
  const receive=async(event:MessageEvent)=>{
   const current=pending.current;
   if(!current||event.origin!==FILES||event.source!==current.popup||event.data?.nonce!==current.nonce)return;
   const message=event.data;
   if(message.name==='office-picker:error'){toast.error(String(message.error||'Could not attach the selected file.'));clear();return;}
   if(message.name==='office-picker:cancel'){current.popup.close();clear();return;}
   const clean=(name:unknown)=>String(name).split(/[\\/]/).pop()?.replace(/[\r\n]/g,'').slice(0,255)||'attachment';
   if(message.name==='office-picker:place'){
    if(typeof message.space!=='string'||typeof message.path!=='string'||typeof message.filename!=='string')return;
    const answer=(name:string,more={})=>current.popup.postMessage({name,nonce:current.nonce,...more},FILES);
    answer('office-picker:heard');
    try{
     const limits=await fileLimits(),named=limits&&await fromDrive(message.space,message.path);
     if(pending.current!==current)return;
     if(!named){answer('office-picker:send',{most:limits?limits.file_mb*1024*1024:MAX_BYTES});return;}
     addNamed.current({...named,name:clean(message.filename),type:typeof message.contentType==='string'?message.contentType:'application/octet-stream'});
    }catch(error){toast.error(error instanceof Refusal&&error.message?error.message:'The attachment could not be uploaded. Please try again.');}
    current.popup.close();clear();return;
   }
   if(message.name!=='office-picker:file')return;
   const asked=message.file instanceof Blob;      // sent after our 'office-picker:send'; the limit is checked where it is stored
   if((!asked&&(!(message.bytes instanceof ArrayBuffer)||message.bytes.byteLength>MAX_BYTES))||typeof message.filename!=='string'){
    toast.error('The Files attachment is invalid or exceeds 25 MB.');clear();return;
   }
   try{
    await addFiles.current([new File([asked?message.file:message.bytes],clean(message.filename),{type:typeof message.contentType==='string'?message.contentType:'application/octet-stream'})]);
    current.popup.close();
   }catch{toast.error('The attachment could not be uploaded. Please try again.');}
   finally{clear();}
  };
  window.addEventListener('message',receive);
  return()=>{window.removeEventListener('message',receive);if(pending.current)clearInterval(pending.current.timer);};
 },[]);
 const open=()=>{
  if(pending.current){pending.current.popup.focus();return;}
  const nonce=crypto.randomUUID();
  const url=new URL(FILES+'/');
  url.searchParams.set('embed','true');url.searchParams.set('embed-target','file');
  url.searchParams.set('embed-delegate-authentication','false');url.searchParams.set('office-mail-picker',nonce);
  const popup=window.open(url.toString(),'office-file-picker-'+nonce,'popup,width=1100,height=780');
  if(!popup){toast.error('Allow pop-ups for Mail to open the Files picker.');return;}
  setBusy(true);
  const started=Date.now();
  const timer=setInterval(()=>{if(popup.closed||Date.now()-started>10*60*1000)clear();},700);
  pending.current={popup,nonce,timer};
 };
 return <Button type="button" variant="ghost" onClick={open} className="h-9 gap-1.5 px-2" title="Attach a file from your ownCloud account" data-testid="composer-attach-owncloud">
  {busy?<Loader2 className="h-4 w-4 animate-spin"/>:<Cloud className="h-4 w-4"/>}Files
 </Button>;
}
