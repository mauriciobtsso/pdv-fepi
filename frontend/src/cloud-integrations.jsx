import React,{useEffect,useRef,useState} from 'react';
import {money} from './api.js';

const erp='https://fepi.marketup.com';
const fileLimit=5_000_000;
const destinations=[
  ['Produtos', '#/item'],
  ['Estoque Padrão', '#/stock_location/detail/1'],
  ['Consignação', '#/stock_location/detail/2']
];

function encode(file) {
  if (!file || file.size>fileLimit) return Promise.reject(new Error('Cada arquivo pode ter até 5 MB.'));
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(String(reader.result).split(',')[1]);
    reader.onerror=()=>reject(new Error('O arquivo não pôde ser lido.'));
    reader.readAsDataURL(file);
  });
}

export function ConfirmDialog({title,children,confirmLabel='Confirmar',onConfirm,onClose,kind='complete',disabled=false}) {
  const ref=useRef(null);
  useEffect(()=>{
    const dialog=ref.current;
    const trigger=document.activeElement;
    if (!dialog.open) dialog.showModal();
    return ()=>{
      if (dialog.open) dialog.close();
      if (trigger?.isConnected) trigger.focus();
    };
  },[]);
  return <dialog className="fepi-dialog" ref={ref} aria-labelledby="confirm-heading" onCancel={e=>{e.preventDefault();onClose()}}>
    <header><h2 id="confirm-heading">{title}</h2><button type="button" className="icon-button" onClick={onClose} aria-label="Fechar diálogo">×</button></header>
    <div className="dialog-content">{children}</div>
    <footer><button type="button" className="secondary" autoFocus onClick={onClose}>Voltar</button>
      <button type="button" onClick={onConfirm} className={kind} disabled={disabled}>{confirmLabel}</button></footer>
  </dialog>;
}

export function MarketupBatch({call,act,refresh,busy,M}) {
  const [files,F]=useState([]), [payload,P]=useState(null), [preview,V]=useState(null);
  const [origin,Origin]=useState('files'),[ids,Ids]=useState(['','','']);
  const [confirm,C]=useState(false), [agree,A]=useState(false), [error,E]=useState('');
  function reset(){V(null);P(null);A(false);C(false);E('');}
  async function inspect(e){
    e.preventDefault();
    await act(async()=>{
      const body=origin==='drive'?{drive_ids:ids.map(x=>x.trim())}:{files:await Promise.all(files.map(encode))};
      V(await call('/marketup/catalog',body));P(body);
    });
  }
  async function publish(){
    E('');
    await act(async()=>{
      try {
        const result=await call('/marketup/catalog',{...payload,preview_id:preview.preview_id,confirmed:true});
        reset();await refresh();M(result.rows+' itens conferidos. O saldo do PDV foi atualizado.');
      } catch(e) { E(e.message); }
    });
  }
  return <section className="card cloud-card">
    <div className="service-heading"><div><h2>Importar catálogo e estoque do MarketUP</h2>
      <p>Baixe Produtos e as duas posições atuais na conta da FEPI. A consignação fica separada do saldo vendável.</p></div><span className="pill info">XLSX</span></div>
    <div className="row wrap">{destinations.map(([label,path])=><a key={path} className="portal-link" href={erp+'/'+path} target="_blank" rel="noreferrer">{label} ↗</a>)}</div>
    <form onSubmit={inspect}>
      <label>Origem do lote<select value={origin} onChange={e=>{Origin(e.target.value);reset()}}>
        <option value="files">Selecionar XLSX</option><option value="drive">Pasta de entrada no Drive</option>
      </select></label>
      {origin==='files'?<label>Três XLSX do mesmo lote<input type="file" accept=".xlsx" multiple required
        onChange={e=>{F(Array.from(e.target.files));reset()}}/></label>:
        <div className="fields wrap">{destinations.map(([label],i)=><label key={label}>ID no Drive • {label}
          <input required value={ids[i]} onChange={e=>{Ids(ids.map((id,j)=>j===i?e.target.value:id));reset()}}/></label>)}</div>}
      <button type="submit" disabled={busy||(origin==='files'?files.length!==3:ids.some(id=>!id.trim()))}>Conferir os arquivos</button>
    </form>
    {preview&&<>
      <div className="metrics">
        {[['Cadastros',preview.rows],['Novos',preview.new],['Ausentes',preview.missing],['Preços diferentes',preview.changed],
          ['Bloqueios',preview.blocked],['Entrega pendente',preview.due],['Em consignação',preview.consigned],['Unidades vendáveis',preview.available]].map(([label,value])=>
          <div key={label}><small>{label}</small><strong>{value}</strong></div>)}
      </div>
      <p className={preview.pending||preview.consignments?'notice':'muted'}>{preview.pending||preview.consignments?
        'Concilie vendas e consignações pendentes para aplicar este lote.':
        'Confira a data e os itens ausentes. O lote define os saldos de trabalho do PDV.'}</p>
      <button disabled={busy||!!preview.pending||preview.consignments} onClick={()=>{A(false);C(true)}}>Revisar atualização</button>
    </>}
    {confirm&&<ConfirmDialog title="Aplicar estoque do MarketUP?" onClose={()=>C(false)} onConfirm={publish}
      confirmLabel="Atualizar o PDV" disabled={busy||!agree}>
      <p>Os dados de {new Date(preview.date).toLocaleString('pt-BR',{timeZone:'America/Fortaleza'})} serão usados neste PDV. Produtos ausentes serão inativados e ficarão no histórico.</p>
      <label className="check"><input type="checkbox" checked={agree} onChange={e=>A(e.target.checked)}/>Conferi os arquivos da FEPI e as baixas já registradas no ERP.</label>
      {error&&<p className="error" role="alert">{error}</p>}
    </ConfirmDialog>}
  </section>;
}

export function OrderEvidence({sale,call,act,busy,refresh,M}) {
  const [open,O]=useState(false),[file,F]=useState(null),[order,N]=useState(''),[checked,C]=useState(false),[error,E]=useState('');
  async function finish(){
    E('');
    await act(async()=>{
      try {
        const result=await call('/marketup/sales/'+encodeURIComponent(sale.id)+'/evidence',{
          file:await encode(file), order, checked
        });
        O(false);await refresh();M('Pedido '+result.number+' conferido pela exportação.');
      } catch(e) { E(e.message); }
    });
  }
  return <article className="pending-sale">
    <h3>{sale.id} <span className="pill pending">Pendente</span></h3>
    <strong>{money(sale.total)}</strong>
    <ul>{sale.lines.map(line=><li key={line.sku}>{line.quantity} × {line.name} ({line.sku})</li>)}</ul>
    <div className="row wrap">
      <a className="portal-link" href={erp+'/#/sale_order/new'} target="_blank" rel="noreferrer">Novo pedido no ERP ↗</a>
      <button className="secondary" onClick={()=>{F(null);N('');C(false);E('');O(true)}}>Conferir pela exportação</button>
    </div>
    {open&&<ConfirmDialog title="Conferir pedido no MarketUP" confirmLabel="Vincular pedido" onClose={()=>O(false)}
      onConfirm={finish} disabled={busy||!file||!/^[0-9]{1,18}$/.test(order)||!checked}>
      <p>Em <b>Vendas → Pedidos</b>, filtre a emissão e baixe o XLS. O número deve indicar pedido pago, entregue, finalizado e com total de {money(sale.total)}.</p>
      <label>Número do pedido<input value={order} onChange={e=>N(e.target.value)} inputMode="numeric" maxLength={18}/></label>
      <label>Exportação de Pedidos (.xls)<input type="file" accept=".xls" onChange={e=>F(e.target.files[0])}/></label>
      <label className="check"><input type="checkbox" checked={checked} onChange={e=>C(e.target.checked)}/>Conferi código, quantidade e desconto de cada item no pedido do ERP.</label>
      {error&&<p className="error" role="alert">{error}</p>}
    </ConfirmDialog>}
  </article>;
}

const driveState={queued:['Na fila','info'],retry:['Em nova tentativa','pending'],
  review:['Revisar divergência','failed'],verified:['Recebido e conferido','done']};
const driveURL=id=>'https://drive.google.com/file/d/'+encodeURIComponent(id)+'/view';

export function DriveDeliveries({call,act,can,busy}) {
  const [data,D]=useState(null),[draft,Q]=useState(null);
  const permitted=can('reports')||can('backup')||can('sync');
  async function refresh(){D(await call('/drive/delivery'));}
  useEffect(()=>{
    if(!permitted) return;
    let active=true;
    const check=()=>call('/drive/delivery').then(r=>{if(active)D(r)}).catch(()=>{});
    check();
    const timer=setInterval(check,25000);
    return ()=>{active=false;clearInterval(timer)};
  },[permitted]);
  if(!permitted||!data) return null;
  function receipt(row) {
    const subject='PDV FEPI · Fechamento '+(row.closing_id||'');
    const body=['O fechamento está disponível para as pessoas já autorizadas no Drive.',
      '', driveURL(row.remote_id),'', 'Arquivo: '+row.name,'SHA-256: '+row.checksum].join('\n');
    const compose='mailto:?subject='+encodeURIComponent(subject)+'&body='+encodeURIComponent(body);
    Q({subject,body,compose});
  }
  return <section className="card cloud-card">
    <div className="service-heading"><div><h2>Entregas ao Google Drive</h2>
      <p>{data.configured?'O servidor confirma pasta, tamanho e SHA-256 de cada entrega.':'Ative o OAuth no servidor para enviar e confirmar os arquivos no Drive.'}</p></div>
      <span className={'pill '+(data.configured?'info':'pending')}>{data.configured?'Rota configurada':'Configuração pendente'}</span></div>
    <div className="metrics">{Object.entries(driveState).map(([k,[label]])=><div key={k}><small>{label}</small><strong>{data.counts[k]||0}</strong></div>)}</div>
    <button className="secondary" onClick={()=>act(refresh)} disabled={busy}>Atualizar entregas</button>
    <div className="delivery-list">{data.files.map(row=>{
      const [label,color]=driveState[row.state];
      return <article key={row.name} className="delivery-row"><div><strong>{row.kind==='backup'?'Backup criptografado':'Relatório de fechamento'}</strong>
        <small>{row.name}</small><span className={'pill '+color}>{label}</span>
        {row.reason&&<p className={row.state==='review'?'error':'muted'}>{row.reason}</p>}</div>
        {row.state==='verified'&&<div className="row wrap"><a className="portal-link" href={driveURL(row.remote_id)} target="_blank" rel="noreferrer">Ver no Drive ↗</a>
          {row.kind==='report'&&row.name.endsWith('.zip')&&can('reports')&&<button className="secondary" onClick={()=>receipt(row)}>Preparar e-mail</button>}</div>}
      </article>;
    })}</div>
    {draft&&<ConfirmDialog title="Preparar entrega do relatório" confirmLabel="Abrir rascunho no e-mail"
      onClose={()=>Q(null)} onConfirm={()=>{window.location.assign(draft.compose);Q(null);}}>
      <p>O rascunho inclui somente o link restrito e a identificação do arquivo. Informe o destinatário no seu cliente de e-mail.</p>
      <label>Assunto<input readOnly value={draft.subject}/></label><label>Mensagem<textarea readOnly rows={7} value={draft.body}/></label>
    </ConfirmDialog>}
  </section>;
}

