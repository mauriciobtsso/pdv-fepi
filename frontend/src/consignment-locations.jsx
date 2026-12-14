import React,{useEffect,useState,useRef,useId} from 'react';
import {money} from './api.js';
const day=v=>v?v.split('-').reverse().join('/'):'—';
const plural=n=>`${n} ${n===1?'exemplar':'exemplares'}`;
const days=n=>`${n} ${n===1?'dia':'dias'}`;
// Only the read-only product location endpoint is used; never creates movements.
export function ConsignmentLocation({product,call}){
 const [open,Open]=useState(false),[data,Data]=useState(null),[error,ErrorText]=useState('');
 const api=useRef(call);api.current=call;const panel=useId();
 const reserved=product.reserved||0,legacy=product.legacy_consignment||0;
 useEffect(()=>{
  if(!open)return;
  let alive=true,sequence=0;
  const load=async()=>{const ticket=++sequence;try{const result=await api.current('/products/consignment-locations?sku='+encodeURIComponent(product.sku));if(alive&&ticket===sequence){Data(result);ErrorText('')}}catch(e){if(alive&&ticket===sequence)ErrorText(e.message)}};
  Data(null);ErrorText('');load();const timer=setInterval(load,10000);window.addEventListener('focus',load);
  return()=>{alive=false;clearInterval(timer);window.removeEventListener('focus',load)};
 },[open,product.sku,reserved,legacy]);
 if(!reserved&&!legacy&&!open)return null;
 return <div className="consignment-location">
  <button type="button" className="consignment-marker" aria-expanded={open} aria-controls={panel} onClick={()=>Open(v=>!v)}>
   <span aria-hidden="true">▣</span> {reserved?`Consignação · ${reserved}`:legacy?'Consignação anterior':'Consignação · atualizada'} <span aria-hidden="true">{open?'▴':'▾'}</span>
  </button>
  {open&&<div className="consignment-location-panel" id={panel}>
   <h3>Onde estão os exemplares?</h3>
   {error&&<p role="alert">Não foi possível atualizar: {error}{data?' (última consulta abaixo)':''}</p>}
   {!data&&!error&&<p role="status">Consultando...</p>}
   {data&&<><p><strong>{money(data.price)}</strong> · {plural(data.available)} disponíveis na FEPI</p>
    {data.locations.map(l=><article key={l.contract_id}>
     <strong>{l.center}</strong><small className="block">{l.address}</small>
     <p>{plural(l.quantity)} · <span className={'consignment-state '+(l.status==='overdue'?'overdue':'')}>{l.status==='reserved'?'Reservado — aguardando entrega':l.status==='overdue'?'Prazo vencido':l.status==='due_today'?'Vence hoje':'Entregue ao centro'}</span></p>
     {l.delivered_on?<><p>Entrega: {day(l.delivered_on)} · há {days(l.elapsed_days)}</p><p>Vencimento inicial: {day(l.due_on)} · {l.days_left<0?`${days(-l.days_left)} de atraso`:l.days_left===0?'vence hoje':`${days(l.days_left)} restantes`}</p></>:<p>Reserva: {day(l.reserved_on)} · há {days(l.reservation_days)}. O prazo de 90 dias começa na entrega.</p>}
     <small className="block">Confirme com o centro antes de indicar a retirada.</small>
    </article>)}
    {data.legacy_consignment>0&&<article className="consignment-legacy"><strong>Registro anterior do MarketUP</strong><p>{plural(data.legacy_consignment)} no relatório original, sem centro, data ou prazo confirmados. Não somar à reserva local; necessita conciliação.</p></article>}
    {!data.locations.length&&!data.legacy_consignment&&<p>Nenhuma consignação em aberto para este título.</p>}
    <small className="block">Consulta local de {day(data.as_of)}. Prazo inicial contratual de {data.term_days} dias; prorrogações externas exigem confirmação.</small>
   </>}
  </div>}
 </div>;
}
