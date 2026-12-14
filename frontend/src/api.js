import {isMobile} from './mobile-backup.js';
export async function request(path,token,body,method=body===undefined?'GET':'POST') {
  const res=await fetch('/api'+path,{method,headers:{'X-PDV-Mobile':isMobile()?'1':'0',...(token?{Authorization:`Bearer ${token}`} : {}),...(body!==undefined?{'Content-Type':'application/json'}:{})},body:body===undefined?undefined:JSON.stringify(body)});
  const data=await res.json();
  if(!res.ok){const d=data.detail;const e=Error(typeof d==='string'?d:(d&&d.message)||JSON.stringify(d||data));e.status=res.status;e.detail=d&&typeof d==='object'?d:null;throw e;}
  return data;
}
export const money=n=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(n/100);
export const cents=n=>Math.round(Number(n)*100);
