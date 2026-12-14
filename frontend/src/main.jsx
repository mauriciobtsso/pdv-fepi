import {LoginScreen} from './login.jsx';
import {Home} from './home.jsx';
import {loginErrorMessage} from './login-helpers.js';
import {ConfirmDialog,DriveDeliveries,MarketupBatch,OrderEvidence} from './cloud-integrations.jsx';
import {ReceiptFinder} from './receipt-actions.jsx';
import {QuickLookup} from './quick-lookup.jsx';
import {EnrollOperator,OperatorInvites} from './enrollment.jsx';
import {ProductFilters,useProductFilters} from "./filters.jsx";
import {RecoveryContacts} from "./recovery.jsx";
import {ProtectionAlerts,ProtectionPanel,ClosingProtection} from './protection.jsx';
import {ConsignmentLocation} from './consignment-locations.jsx';
import React,{useState,useEffect,useRef} from 'react';
import {createRoot} from 'react-dom/client';
import {request,money,cents} from './api.js';
import './style.css';
import './design-v04.css';
import './mobile.css';
import './compact.css';
import {MarketupImport,Customers,Members} from './commerce.jsx';
import {Exports} from './exports.jsx';
import {ProfitSettings,ProfitReceipt} from './profit.jsx';
import {Receivables,ClosingReport} from './receivables.jsx';
import {Brand,PortalLink,NavIcon} from './brand.jsx';
import {Consignments} from './consignment.jsx';
import {Checkout,matches} from './checkout.jsx';
import {TerminalSettings,PromotionSettings} from './terminals.jsx';
import {deviceId,PresencePanel} from './presence.jsx';
import {CashGate,CashPanel,Movements,AuditPanel,CashHistory,StockHistory} from './cash.jsx';
import './appearance.css';
import './design-system.css';
const permissions={sell:'Vender',price_override:'Alterar preço na venda',discount:'Descontos',catalog:'Gerenciar catálogo',cash:'Caixa',reports:'Relatórios',users:'Usuários e perfis',sync:'Reconciliação',backup:'Backup',customers:'Clientes',members_admin:'Importar e consultar mensalidades',members_receive:'Receber mensalidades',profit_admin:'Configurar custos e taxas',profit_view:'Consultar resultado gerencial',consignment:'Gerenciar consignações'};
const nav=[['inicio','Início',null],['venda','Venda','sell'],['caixa','Caixa','cash'],['catalogo-produtos','Produtos','catalog','catalogo'],['catalogo-importacoes','Importações','catalog','catalogo'],['catalogo-exportacoes','Exportações','reports','exportacoes'],['consignacao','Consignações','consignment'],['acervo','Consulta','sell'],['clientes','Clientes','customers'],['mensalidades','Mensalidades','members_receive'],['relatorios','Relatórios','reports'],['custos','Custos','profit_admin'],['usuarios','Usuários','users'],['servicos','Serviços',null]];
const payMethods=['dinheiro','pix','debito','credito','outro'];
function App(){
 const [token,T]=useState(''),[user,U]=useState(null),[page,P]=useState('venda'),[err,E]=useState(''),[msg,M]=useState(''),[products,Q]=useState([]),[status,S]=useState(null),[cash,C]=useState(null),[busy,B]=useState(false);
 const [context,Context]=useState(null),[ready,Ready]=useState(false),[management,Management]=useState(false),[consultOnly,ConsultOnly]=useState(false);
 const [menuOpen,MenuOpen]=useState(false),[closing,Closing]=useState(null);
 const [presence,Presence]=useState(null),[presenceError,PresenceError]=useState('');
 const [enrollment,Enrollment]=useState(null);const checkoutRef=useRef(null);
 const [scale,Scale]=useState(()=>localStorage.getItem('pdv-text-size')||'medium');
 const large=scale==='large',Large=v=>Scale(v?'large':'medium');
 useEffect(()=>{document.documentElement.classList.remove('large-text');document.documentElement.dataset.textSize=scale;localStorage.setItem('pdv-text-size',scale)},[scale]);
 const [theme,Theme]=useState(()=>localStorage.getItem('pdv-theme')==='blue'?'blue':'light');
 const [exit,Exit]=useState(false);
 const [stored,Stored]=useState(null),[conflict,Conflict]=useState(null);
 useEffect(()=>{
   document.documentElement.dataset.theme=theme;
   localStorage.setItem('pdv-theme',theme);
 },[theme]);
 useEffect(()=>{if(!token)return;sessionStorage.setItem('pdv-session',token)},[token]);
 useEffect(()=>{const saved=sessionStorage.getItem('pdv-session');if(!saved||token)return;let live=true;request('/me',saved).then(u=>{if(live)Stored({token:saved,user:u})}).catch(()=>{sessionStorage.removeItem('pdv-session')});return()=>{live=false}},[token]);
 useEffect(()=>{if(!stored||token)return;let live=true;const beat=()=>request('/presence/heartbeat',stored.token,{}).catch(e=>{if(live&&[401,409].includes(e.status)){sessionStorage.removeItem('pdv-session');Stored(null)}});beat();const t=setInterval(beat,20000);return()=>{live=false;clearInterval(t)}},[stored,token]);
 const sizeControl=<div className="appearance-controls">
   <label className="size-control">Tema<select aria-label="Tema visual" value={theme} onChange={e=>Theme(e.target.value)}>
     <option value="light">Branco FEPI</option><option value="blue">Azul FEPI</option>
   </select></label>
   <label className="size-control">Texto<select aria-label="Tamanho do texto" value={scale} onChange={e=>Scale(e.target.value)}>
     <option value="small">Pequeno</option><option value="medium">Médio</option><option value="large">Grande</option>
   </select></label>
 </div>;
 const call=(path,body,method)=>request(path,token,body,method);
 const can=p=>user?.permissions.includes(p);
 const operational=!!user&&(can('cash')||can('sell'));
 const allowed=n=>n[0]==='inicio'||((!n[2]||can(n[2]))&&(!consultOnly||n[0]==='acervo')&&(!management||!['venda','caixa','movimentos','mensalidades'].includes(n[0])));
 async function clearSession(){sessionStorage.removeItem('pdv-session');try{await call('/logout',{})}catch(e){if(![401,409].includes(e.status))throw e}Presence(null);PresenceError('');Closing(null);U(null);T('');Ready(false);Management(false);ConsultOnly(false);Context(null);C(null);Q([])}
 async function logout(){if(cash){Exit(true);return}await act(clearSession)}
 async function refresh(u=user){ const wantsProducts=u?.permissions?.some(p=>['sell','catalog','reports','consignment'].includes(p)); const wantsCash=u?.permissions?.includes('cash'); const [s,rows,c]=await Promise.all([call('/status'),wantsProducts?call('/products'):Promise.resolve(null),wantsCash?call('/cash/context'):Promise.resolve(null)]); S(s); if(rows)Q(rows); if(c){Context(c);C(c.current);} }
 async function act(fn){E('');M('');B(true);try{await fn()}catch(e){E(e.message)}finally{B(false)}}
 useEffect(()=>{if(!token)return;Ready(false);Management(false);ConsultOnly(false);Context(null);act(async()=>{const u=await call('/me');U(u);P(nav.find(n=>!n[2]||u.permissions.includes(n[2]))[0]);await refresh(u)})},[token]);
 useEffect(()=>{if(!token||!user||!user.permissions.some(p=>['sell','catalog','reports','consignment'].includes(p)))return;let active=true;const pull=()=>call('/products').then(rows=>{if(active)Q(rows)}).catch(()=>{});const timer=setInterval(pull,10000);window.addEventListener('focus',pull);return()=>{active=false;clearInterval(timer);window.removeEventListener('focus',pull)}},[token,user]);
 useEffect(()=>{if(!token||!user)return;let live=true;const pull=()=>call('/status').then(r=>{if(live)S(r)}).catch(()=>{});pull();const t=setInterval(pull,30000);return()=>{live=false;clearInterval(t)}},[token,user]);
 useEffect(()=>{if(!token||!user)return;let live=true;const beat=()=>call('/presence/heartbeat',{}).then(r=>{if(live){Presence(r);PresenceError('')}}).catch(e=>{if(live)PresenceError(e.message)});beat();const t=setInterval(beat,20000);window.addEventListener('focus',beat);return()=>{live=false;clearInterval(t);window.removeEventListener('focus',beat)}},[token,user]);
 async function doLogin(values,takeover){E('');M('');Conflict(null);B(true);try{const code=String(values.terminal_code||'SEDE-01').trim().toUpperCase();const r=await request('/login','',{device_id:deviceId(),username:values.username,password:values.password,terminal_code:code,takeover:!!takeover});localStorage.setItem('pdv-terminal-code',code);sessionStorage.setItem('pdv-session',r.token);Stored(null);T(r.token)}catch(e){if(e.status===409&&e.detail?.code==='terminal_busy'){Conflict({...e.detail,values});return}E(loginErrorMessage(e))}finally{B(false)}}
 async function login(e){e.preventDefault();const f=Object.fromEntries(new FormData(e.target));await doLogin(f,false)}
 async function discardSession(){await act(async()=>{try{await request('/logout',stored.token,{})}catch(e){if(![401,409].includes(e.status))throw e}sessionStorage.removeItem('pdv-session');Stored(null);M('Sessão encerrada. Entre com outra pessoa.')})}
 if(!user)return <LoginScreen login={login} busy={busy} err={err} msg={msg} enrollment={enrollment} onRegistered={Enrollment} stored={stored} onResume={()=>{const s=stored;Stored(null);T(s.token)}} onDiscard={discardSession} conflict={conflict} onTakeover={values=>doLogin(values,true)} onKeep={()=>{Conflict(null);M('Você optou por não entrar.')}}/>;
 if(closing)return can('profit_view')?<ClosingReport closing={closing} call={call} finish={()=>act(clearSession)}/>:<main className="card"><h1>Caixa fechado</h1><ClosingProtection closing={closing}/><button onClick={()=>act(clearSession)}>Encerrar sessão</button></main>;
 if(operational&&!ready&&!management&&!consultOnly)return <>{presenceError&&<div role="alert" className="error gate-error">{presenceError} <button className="secondary" onClick={()=>act(clearSession)}>Voltar ao login</button></div>}{err&&<div role="alert" className="error gate-error">{err}</div>}{can('cash')?<CashGate context={context} user={user} call={call} act={act} busy={busy} large={large} toggleLarge={()=>Large(!large)} logout={logout} reload={()=>act(()=>refresh())} consult={can('sell')?()=>{ConsultOnly(true);P('acervo')}:null} management={can('reports')||can('users')||can('catalog')?()=>{Management(true);P('inicio')}:null} done={async()=>{await refresh();Ready(true);P('inicio');M('Conferência registrada. Caixa disponível.')}}/>:<div className="cash-gate"><section className="card"><h1>Acesso ao caixa</h1><p>Peça ao administrador para incluir a permissão de caixa no seu perfil.</p><button onClick={logout}>Sair</button></section></div>}</>;
 return <div className="layout">
 {exit&&<ConfirmDialog title="Encerrar sua sessão?" confirmLabel="Sair do PDV" onClose={()=>Exit(false)} kind="secondary" onConfirm={async()=>{Exit(false);await act(clearSession)}}>
   <p>O caixa continua aberto. Na volta, confira o dinheiro para retomar o turno.</p>
 </ConfirmDialog>}
 <aside className={menuOpen?"nav-open":"nav-closed"}><Brand/><button className="mobile-menu" aria-expanded={menuOpen} onClick={()=>MenuOpen(!menuOpen)}>{menuOpen?'Fechar menu':'Abrir menu'}</button><div className="side-title">MENU</div>{nav.filter(n=>!n[0].startsWith('catalogo-')).filter(allowed).map(n=><button className={page===n[0]?'active':''} aria-current={page===n[0]?'page':undefined} key={n[0]} onClick={()=>{P(n[0]);MenuOpen(false);E('');M('')}}><NavIcon name={n[3]||n[0]}/><span>{n[1]}</span></button>)}{nav.some(n=>n[0].startsWith('catalogo-')&&allowed(n))&&<><div className="side-title catalog-menu-title">CATÁLOGO</div>{nav.filter(n=>n[0].startsWith('catalogo-')).filter(allowed).map(n=><button className={'catalog-submenu '+(page===n[0]?'active':'')} aria-current={page===n[0]?'page':undefined} key={n[0]} onClick={()=>{P(n[0]);MenuOpen(false);E('');M('')}}><NavIcon name={n[3]||'catalogo'}/><span>{n[1]}</span></button>)}</>}<footer><div className="operator-name"><strong>{user.username}</strong><small>{user.role} · {user.terminal_code}</small></div><PortalLink/>{consultOnly&&<button onClick={()=>{ConsultOnly(false);Ready(false);act(()=>refresh())}}>Abrir / conferir caixa</button>}{management&&<button onClick={()=>{Management(false);Ready(false);act(()=>refresh())}}>Abrir / conferir caixa</button>}<button onClick={logout}>Sair</button></footer></aside>
 <main><header><div><small className="eyebrow">Livraria Ramiro Gama</small><h1>{nav.find(n=>n[0]===page)[1]}</h1></div><div className="header-actions">{sizeControl}</div></header>
 {status?.mode==='demo'&&<div className="demo-banner" role="status">Modo demonstração: as vendas não são reais.</div>}
 {consultOnly&&<div className="notice">Consulta sem caixa aberto. <button className="secondary" onClick={()=>{ConsultOnly(false);Ready(false);act(()=>refresh())}}>Abrir / conferir caixa</button></div>}
 {presenceError&&<div className="notice warning" role="alert"><strong>A sessão deste computador terminou.</strong> Outra pessoa pode ter entrado neste PDV. <button className="secondary" onClick={()=>act(clearSession)}>Entrar novamente</button></div>}
 <ProtectionAlerts status={status}/>{err&&<div role="alert" className="error">{err}</div>}{msg&&<div role="status" className="success">{msg}</div>}
 {can('sell')&&ready&&!management&&cash&&<div hidden={page!=='venda'}><Checkout {...{products:products.filter(p=>p.terminal_allowed!==false),cash,can,call,act,refresh,M,busy,user,token,checkoutRef,active:page==='venda',goCash:()=>P('caixa')}}/></div>}
 {page==='inicio'&&<Home user={user} cash={cash} can={can} go={P} status={status} management={management} consultOnly={consultOnly} onOpenCash={()=>{Ready(false);P('caixa')}} onBack={()=>{Management(false);ConsultOnly(false);Ready(false);act(()=>refresh())}}/>}
 {page==='caixa'&&<CashWorkspace refresh={refresh} M={M}><CashPanel {...{cash,call,act,busy}} done={async(r,kind)=>{await refresh();if(kind==='close'){Ready(false);Closing(r);M('Caixa fechado. Dinheiro contado: '+money(r.counted)+'. Diferença: '+money(r.difference))}else M('Conferência registrada. Diferença: '+money(r.difference))}}/><Movements {...{cash,call,act,busy,refresh,M}}/></CashWorkspace>}
 {page==='catalogo-produtos'&&<div className="catalog-page"><section className="card catalog-intro"><div><span className="eyebrow">Catálogo · Produtos</span><h2>Produtos</h2><p>Veja livros e todos os produtos cadastrados ou importados para o PDV.</p></div></section><Catalog {...{products,status,call,act,refresh,M,busy}}/></div>}
 {page==='catalogo-importacoes'&&<div className="catalog-page"><section className="card catalog-intro"><div><span className="eyebrow">Catálogo · Importações</span><h2>Importações</h2><p>Atualize o catálogo e o estoque. Confira os dados antes de gravar.</p></div></section><section className="catalog-block"><div className="catalog-block-heading"><div><span className="dashboard-kicker">Base de referência</span><h3>Acervo inicial</h3><p>Resumo do arquivo de origem. Não altera a lista local.</p></div></div><Snapshot call={call}/></section><section className="catalog-block"><div className="catalog-block-heading"><div><span className="dashboard-kicker">Atualização completa</span><h3>Atualizar catálogo e estoque</h3><p>Use os três arquivos XLSX do mesmo lote do MarketUP.</p></div></div><MarketupBatch {...{call,act,refresh,M,busy}}/></section>{!status?.cloud&&<section className="catalog-block"><div className="catalog-block-heading"><div><span className="dashboard-kicker">Importação flexível</span><h3>Importar uma planilha</h3><p>Mapeie as colunas de produtos e confira os dados antes de gravar.</p></div></div><MarketupImport {...{call,act,refresh,M,busy}}/></section>}</div>}
 {page==='catalogo-exportacoes'&&<div className="catalog-page"><section className="card catalog-intro"><div><span className="eyebrow">Catálogo · Exportações</span><h2>Exportações</h2><p>Baixe os ficheiros do catálogo, das vendas e do estoque. Esta área não importa dados.</p></div></section><Exports {...{call,act,busy,can,status,M}}/></div>}
 {page==='consignacao'&&<Consignments {...{products,call,act,refresh,busy,can,M}}/>}
 {page==='clientes'&&<Customers {...{call,act,busy}}/>}
 {page==='mensalidades'&&<Members {...{call,act,busy,can,refresh,M}}/>}
 {page==='acervo'&&<QuickLookup {...{call,act,busy,products:products.filter(p=>p.terminal_allowed!==false),refresh,user}} canAdd={!!cash&&ready&&!management&&can('sell')} onAdd={p=>{const result=checkoutRef.current?.addFromLookup(p.sku);if(result===true){P('venda');M('Livro colocado no carrinho. Confira a quantidade antes de finalizar.')}return result}}/>}
 {page==='relatorios'&&<>{can('profit_view')&&<Receivables call={call} initialId={cash?.id}/>}<AuditPanel call={call}/><CashHistory call={call}/><StockHistory call={call}/><Reports {...{call,act,can,busy,token}}/></>}

 {page==='custos'&&<ProfitSettings {...{call,act,busy}}/>}
 {page==='usuarios'&&<><TerminalSettings {...{call,act,busy,M,products}}/><PromotionSettings {...{call,act,busy,M,products}}/><OperatorInvites {...{call,act,busy}}/><RecoveryContacts {...{call,act,M,busy}}/><Users {...{call,act,M,busy,user}}/></>}
 {page==='servicos'&&<>{(can('users')||can('reports'))&&<PresencePanel call={call}/>}<ProtectionPanel {...{status,call,act,refresh,M,busy,can}}/><DriveDeliveries {...{call,act,can,busy}}/><Services {...{status,call,act,refresh,M,busy,can}}/></>}
 </main></div>
}

function CashWorkspace({children}){const [tab,T]=useState(0);return <><nav className="cash-tabs" aria-label="Operações do caixa">{['Conferência e fechamento','Sangrias e reforços'].map((t,i)=><button key={t} aria-pressed={tab===i} className={tab===i?'':'secondary'} onClick={()=>T(i)}>{t}</button>)}</nav><div hidden={tab!==0}>{children[0]}</div><div hidden={tab!==1}>{children[1]}</div></>}
function Snapshot({call}){const [data,D]=useState(null),[err,E]=useState('');useEffect(()=>{call('/catalog/snapshot').then(D).catch(e=>E(e.message))},[]);if(err)return <p role="alert">{err}</p>;if(!data?.summary)return null;return <section className="card"><h2>Acervo inicial MarketUP</h2><p>Relatório de estoque fornecido pela administração. Não é uma consulta em tempo real.</p><div className="metrics"><div><small>Registros de origem</small><strong>{data.summary.rows}</strong></div><div><small>Estoque Padrão</small><strong>{data.summary.locations['Estoque Padrão'].rows} produtos</strong></div><div><small>Bloqueados para revisão</small><strong>{data.holds.length}</strong></div></div><details><summary>Conferir divergências e consignação</summary>{data.holds.map(h=><p key={h.sku}>{h.name} · {h.reason}</p>)}<h3>Consignação (não disponível para venda neste caixa)</h3>{data.consignment.map(p=><p key={p.barcode}>{p.name} · {p.quantity} un.</p>)}</details></section>}
function Catalog({products,status,call,act,refresh,M,busy}){
 const [file,F]=useState(null),[q,Q]=useState(''),[showForm,ShowForm]=useState(false),[form,Form]=useState({sku:'',barcode:'',name:'',price:'',stock:'0',unit_cost:''});
 const filter=useProductFilters(products,q);const visible=filter.searching?filter.found:products;const set=(key,value)=>Form(old=>({...old,[key]:value}));
 async function createProduct(e){e.preventDefault();await call('/catalog/product',{sku:form.sku.trim(),barcode:form.barcode.trim(),name:form.name.trim(),price:cents(form.price),stock:Number(form.stock||0),unit_cost:form.unit_cost===''?null:cents(form.unit_cost)});Form({sku:'',barcode:'',name:'',price:'',stock:'0',unit_cost:''});ShowForm(false);await refresh();M('Produto cadastrado no catálogo.')}
 return <><section className="card"><div className="section-heading"><div><h2>Catálogo local</h2><p className="muted">Cadastre um produto local ou importe a exportação oficial do MarketUP.</p></div><button onClick={()=>ShowForm(!showForm)}>{showForm?'Fechar cadastro':'Cadastrar produto'}</button></div>{showForm&&<form className="product-create-form" onSubmit={e=>act(createProduct)}><div className="fields wrap"><label>SKU / código interno<input value={form.sku} onChange={e=>set('sku',e.target.value)} required maxLength={100}/></label><label>Código de barras<input value={form.barcode} onChange={e=>set('barcode',e.target.value)} maxLength={100}/></label></div><label>Nome do produto<input value={form.name} onChange={e=>set('name',e.target.value)} required maxLength={300}/></label><div className="fields wrap"><label>Preço de venda (R$)<input inputMode="decimal" value={form.price} onChange={e=>set('price',e.target.value)} placeholder="0,00" required/></label><label>Estoque inicial<input type="number" min="0" step="1" value={form.stock} onChange={e=>set('stock',e.target.value)} required/></label><label>Preço de custo (R$)<input inputMode="decimal" value={form.unit_cost} onChange={e=>set('unit_cost',e.target.value)} placeholder="Opcional"/></label></div><button disabled={busy}>Salvar produto</button></form>}<label>Buscar produto<input type="search" value={q} onChange={e=>Q(e.target.value)} placeholder="Título, ISBN ou código"/></label><ProductFilters products={products} {...filter}/><p className="muted">{filter.searching?`${filter.found.length} resultado(s) encontrado(s)`: `${products.length} produto(s) carregado(s)`}</p><div className="table-wrap"><table><thead><tr><th>Produto</th><th>Preço</th><th>Estoque</th><th>Ação</th></tr></thead><tbody>{visible.map(p=><tr key={p.sku}><td><strong>{p.name}</strong><small className="block">{p.sku} · {p.publisher} · {p.category} · {p.active===0?'Inativo':'Ativo'}</small><ConsignmentLocation product={p} call={call}/></td><td>{money(p.price)}</td><td>{p.available} disponíveis<small className="block">{p.stock_total} total · {p.reserved} reservados</small></td><td><button className={p.active===0?'secondary':'danger-text'} disabled={busy} onClick={()=>{if(p.active===0||window.confirm('Desativar este produto somente no catálogo local? O histórico será preservado.'))act(async()=>{await call('/catalog/'+encodeURIComponent(p.sku)+'/active?active='+(p.active===0),undefined,'PUT');await refresh();M('Catálogo atualizado')})}}>{p.active===0?'Reativar':'Desativar'}</button></td></tr>)}</tbody></table></div><details><summary>Importar catálogo do MarketUP</summary><p>Use o importador acima. A aplicação mostra a conferência antes de gravar.</p><input type="file" accept=".json" onChange={e=>F(e.target.files[0])}/><button disabled={!file||busy||!status} onClick={()=>act(async()=>{const data=JSON.parse(await file.text());const r=await call('/catalog/import',{products:data.products||data,source:status.mode==='demo'?'demo':'marketup_export'});await refresh();M(`${r.imported} produtos importados`)})}>Importar JSON</button></details></section></>
}


function Table({rows,cols}){return <div className="table-wrap"><table><thead><tr>{cols.map(c=><th key={c}>{({sku:'SKU',barcode:'Código de barras',name:'Produto',price:'Preço',stock:'Estoque',source:'Origem',publisher:'Editora',created:'Data',total:'Total',username:'Usuário',status:'Situação',external_ref:'Ref. ERP',role:'Perfil',active:'Ativo',event:'Evento',detail:'Detalhe'})[c]||c}</th>)}</tr></thead><tbody>{rows.map((r,i)=><tr key={r.id||r.sku||i}>{cols.map(c=><td key={c}>{['price','total'].includes(c)?money(r[c]):String(r[c]??'—')}</td>)}</tr>)}</tbody></table></div>}
function Reports({call,act,can,busy,token}){const [rows,R]=useState([]),[aud,A]=useState([]),[saleQuery,SQ]=useState(''),[recent,Recent]=useState(false);const results=saleQuery.trim()?rows.filter(r=>[r.id,r.terminal_code,r.event_name,r.customer_name,r.seller_name].some(v=>String(v||'').toLowerCase().includes(saleQuery.trim().toLowerCase()))):recent?rows.slice(0,50):[];useEffect(()=>{act(async()=>{R(await call('/sales'));A(await call('/audit'))})},[]);return <section className="card"><h2>Vendas</h2><ReceiptFinder {...{token,call}}/><label>Buscar código da venda, PDV ou evento<input type="search" value={saleQuery} onChange={e=>SQ(e.target.value)}/></label><button className="secondary" onClick={()=>Recent(!recent)}>{recent?'Ocultar últimas vendas':'Mostrar últimas 50 vendas'}</button><p className="muted" role="status">{results.length} venda(s) exibida(s)</p><Table rows={results} cols={['id','created','terminal_code','event_name','register_id','username','seller_name','customer_name','total','status','external_ref','device_ip','terminal_mac']}/>{can('profit_view')&&<details><summary>Demonstrativos gerenciais das vendas</summary>{results.map(r=><div key={r.id}><p>{r.created} · {r.seller_name} · {money(r.total)}</p><ProfitReceipt {...{call,act,busy}} saleId={r.id}/></div>)}</details>}<h2>Auditoria</h2><Table rows={aud} cols={['created','event','detail']}/></section>}
function Users({call,act,M,busy,user}){const [roles,R]=useState([]),[users,U]=useState([]),[role,N]=useState(''),[perms,P]=useState([]);const reload=async()=>{R(await call('/roles'));U(await call('/users'))};useEffect(()=>{act(reload)},[]);return <section className="card"><h2>Perfis</h2>{roles.map(r=><button className="secondary" key={r.name} onClick={()=>{N(r.name);P(r.permissions)}}>{r.name}</button>)}<form onSubmit={e=>{e.preventDefault();act(async()=>{await call('/roles',{name:role,permissions:perms});await reload();M('Perfil salvo')})}}><label>Nome do perfil<input value={role} onChange={e=>N(e.target.value)} required/></label><div className="fields wrap">{Object.entries(permissions).filter(([p])=>p!=='users').map(([p,l])=><label className="check" key={p}><input type="checkbox" checked={perms.includes(p)} onChange={e=>P(old=>e.target.checked?[...old,p]:old.filter(x=>x!==p))}/>{l}</label>)}</div><button disabled={busy||role==='Administrador'}>Salvar perfil</button></form><h2>Usuários</h2><details><summary>Identificação para os comprovantes</summary><p>CPF completo fica no cadastro administrativo; apenas os dois últimos dígitos são impressos, por privacidade.</p>{users.map(u=><form key={'identity-'+u.id} onSubmit={e=>{e.preventDefault();const f=new FormData(e.target);act(async()=>{await call('/users/'+u.id+'/identity',Object.fromEntries(f),'PUT');await reload();M('Identificação atualizada')})}}><b>{u.username} · {u.cpf_masked||'CPF não cadastrado'}</b><label>Nome completo<input name="full_name" defaultValue={u.full_name||''} minLength={3} required/></label><label>CPF<input name="cpf" inputMode="numeric" autoComplete="off" minLength={11} maxLength={14} required/></label><button disabled={busy}>Salvar identificação</button></form>)}</details><form onSubmit={e=>{e.preventDefault();let f=new FormData(e.target);act(async()=>{await call('/users',Object.fromEntries(f));await reload();M('Usuário criado')})}}><div className="fields wrap"><label>Usuário<input name="username" required minLength="3"/></label><label>Senha inicial (6–12; maiúscula, número e símbolo)<input name="password" type="password" minLength={6} maxLength={12} pattern="(?=.*[A-Z])(?=.*[0-9])(?=.*[^A-Za-z0-9])[!-~]{6,12}" title="6 a 12 caracteres, com maiúscula, número e símbolo; sem espaços" autoComplete="new-password" required/></label><label>Perfil<select name="role">{roles.map(r=><option key={r.name}>{r.name}</option>)}</select></label></div><button disabled={busy}>Criar usuário</button></form>{users.map(u=><form className="row wrap" key={u.id} onSubmit={e=>{e.preventDefault();let f=new FormData(e.target);act(async()=>{await call('/users/'+u.id,{role:f.get('role'),active:f.has('active'),password:f.get('password')||null},'PUT');await reload();M('Usuário atualizado')})}}><b>{u.username}</b><select name="role" defaultValue={u.role} disabled={u.id===user.id}>{roles.map(r=><option key={r.name}>{r.name}</option>)}</select><label className="check"><input type="checkbox" name="active" defaultChecked={!!u.active} disabled={u.id===user.id}/>Ativo</label><input name="password" type="password" placeholder="Nova senha (opcional)" minLength={6} maxLength={12} pattern="(?=.*[A-Z])(?=.*[0-9])(?=.*[^A-Za-z0-9])[!-~]{6,12}" title="6 a 12 caracteres, com maiúscula, número e símbolo; sem espaços" autoComplete="new-password" disabled={u.id===user.id}/><button disabled={busy||u.id===user.id}>Atualizar</button></form>)}</section>}
function Services({status,call,act,refresh,M,busy,can}){
 const [rows,setRows]=useState([]);
 const reload=async()=>{await refresh();if(can('sync'))setRows(await call('/sync/pending'));};
 useEffect(()=>{act(reload);},[]);
 return <section className="card cloud-card">
   <h2>MarketUP e serviços do PDV</h2>
   <div className="metrics">
     {[
       ['Banco do PDV',status?.database==='online'?'Em operação':'A verificar'],
       ['Auditoria',status?.cash_audit?.error?'Falha':status?.cash_audit?.last_run?'Em operação':'Aguardando'],
       ['Ocorrências',status?.cash_audit?.count??'—'],
       ['ERP disponível via HTTPS',status?.connectivity?.marketup_https?.reachable===true?'Respondeu':'A verificar'],
       ['Lançamento no MarketUP','Assistido'],
       ['Pendentes de lançamento',status?.pending??'—'],
       ['Conciliadas',status?.confirmed??'—'],
       ['Importação mais recente',status?.last_import||'Aguardando']
     ].map(([label,value])=><div key={label}><small>{label}</small><strong>{value}</strong></div>)}
   </div>
   <div className="row wrap">
     <button className="secondary" onClick={()=>act(reload)} disabled={busy}>Atualizar status</button>
     {can('backup')&&<button onClick={()=>act(async()=>M('Backup criado: '+(await call('/backup',{})).file))}
       disabled={busy}>Gerar backup</button>}
   </div>
   {can('sync')&&<section className="erp-queue"><h3>Conciliação de vendas</h3>
     <p>Registre o pedido no MarketUP, confira o pagamento e a baixa e vincule o número pela exportação do ERP.</p>
     {!rows.length&&<p className="empty">Nenhuma venda pendente.</p>}
     {rows.map(sale=><OrderEvidence key={sale.id} {...{sale,call,act,busy,M}} refresh={reload}/>)}
   </section>}
 </section>;
}
createRoot(document.getElementById('root')).render(<App/>);
