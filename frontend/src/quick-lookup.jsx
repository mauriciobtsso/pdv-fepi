import React,{useState,useRef,useEffect} from 'react';
import {money} from './api.js';
import {Camera} from './commerce.jsx';
import {ConsignmentLocation} from './consignment-locations.jsx';
import {ProductFilters,useProductFilters,emptyFilters} from './filters.jsx';
import {exactCode} from './quick-lookup.js';
import {isMobile} from './mobile-backup.js';
export function QuickLookup({products,call,act,busy,refresh,onAdd,canAdd,user}){
 const [q,Q]=useState(''),[code,Code]=useState(''),[camera,CameraOpen]=useState(false),[limit,Limit]=useState(50),[notice,Notice]=useState('');
 const search=useRef(null),scanner=useRef(null);const filter=useProductFilters(products,q),mobile=!!user?.mobile||isMobile();
 const found=code?exactCode(products,code):filter.found;const searching=!!code||filter.searching;
 useEffect(()=>{(mobile?search:scanner).current?.focus()},[mobile]);
 function scan(value){const v=String(value??'').trim();if(!v)return;Q('');filter.F(emptyFilters);Code(v);Limit(50);Notice('');}
 function add(p){const result=onAdd?.(p);if(result!==true)Notice(result||'Abra o caixa antes de adicionar.');}
 return <section className="card quick-lookup"><div className="row"><h2>Consulta rápida</h2><a className="portal-link" href="https://fepiaui.org.br/livraria/" target="_blank" rel="noopener noreferrer">Vitrine institucional ↗</a></div><p className="muted">Consulte preço, saldo livre e consignações. A leitura não registra venda nem reserva estoque.</p>
 <div className="quick-inputs"><form onSubmit={e=>{e.preventDefault();scan(scanner.current.value);scanner.current.select()}}><label>Código de barras / ISBN<input ref={scanner} type="text" inputMode="numeric" autoComplete="off" placeholder="Leia ou digite o código"/></label><button type="submit">Consultar código</button></form><label>Pesquisar título, autor ou editora<input ref={search} type="search" value={q} onChange={e=>{Q(e.target.value);Code('');Notice('');Limit(50)}} placeholder="Digite para pesquisar"/></label></div>
 <div className="scanner-actions"><button type="button" onClick={()=>CameraOpen(true)}>{mobile?'Abrir câmera do celular':'Ler com câmera'}</button><button className="secondary" onClick={()=>{scanner.current?.focus();scanner.current?.select()}}>Leitor USB / Bluetooth</button><button className="secondary" disabled={busy} onClick={()=>act(()=>refresh())}>Atualizar saldo</button><button className="secondary" onClick={()=>{Q('');Code('');Notice('');filter.F(emptyFilters);if(scanner.current)scanner.current.value='';CameraOpen(false)}}>Limpar consulta</button></div>
 {camera&&<Camera onCode={v=>{scan(v);if(scanner.current)scanner.current.value=v}} onClose={()=>CameraOpen(false)}/>}
 {code?<p role="status">Código consultado: <strong>{code}</strong>{found.length>1?' · Mais de um cadastro: escolha a edição correta.':''} <button className="secondary" onClick={()=>{Code('');Q('')}}>Voltar à busca por texto</button></p>:<ProductFilters products={products} {...filter}/>}
 {notice&&<p role="alert" className="notice">{notice}</p>}<p className="muted" aria-live="polite">{searching?`${found.length} resultado(s)`:'Leia um código ou digite um título para começar.'}</p>
 <div className="product-list">{found.slice(0,limit).map(p=><article className="lookup-result" key={p.sku}><div><strong>{p.name}</strong><small className="block">{p.barcode||p.sku} · {p.publisher} · {p.category}</small><ConsignmentLocation product={p} call={call}/></div><div className="lookup-numbers"><strong>{money(p.price)}</strong><span><b>{p.active===0?0:p.available}</b> disponíveis</span><small>{p.reserved||0} reservados · {p.stock_total??p.available} total</small></div><button disabled={busy||!canAdd||p.active===0||p.available<=0} onClick={()=>add(p)}>{p.active===0||p.available<=0?'Indisponível':'+ Colocar no carrinho'}</button></article>)}</div>{found.length>limit&&<button className="secondary" onClick={()=>Limit(limit+50)}>Mostrar mais</button>}{searching&&!found.length&&<p>Nenhum livro encontrado. Confira o código ou pesquise pelo título.</p>}
 </section>
}
