import {isMobile} from './mobile-backup.js';
export async function request(path,token,body,method=body===undefined?'GET':'POST') {
  const res=await fetch('/api'+path,{method,headers:{'X-PDV-Mobile':isMobile()?'1':'0',...(token?{Authorization:`Bearer ${token}`} : {}),...(body!==undefined?{'Content-Type':'application/json'}:{})},body:body===undefined?undefined:JSON.stringify(body)});
  const data=await res.json();
  if(!res.ok){const e=Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail||data));e.status=res.status;throw e;}
  return data;
}
export const money=n=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(n/100);
export const cents=n=>Math.round(Number(n)*100);
