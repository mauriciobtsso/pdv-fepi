import React,{useState} from 'react';
export function Brand(){
 const [source,Source]=useState('/brand/logo-fepi.webp');
 return <div className="brand"><div className="brand-logo">{source?<img src={source} alt="Logomarca oficial da Federação Espírita Piauiense" width="62" height="62" referrerPolicy="no-referrer" onError={()=>Source(null)}/>:<strong aria-label="Federação Espírita Piauiense">FEPI</strong>}</div><div><strong>Ramiro Gama</strong><small>Livraria · FEPI</small></div></div>;
}
export function PortalLink(){return <a className="portal-link" href="https://fepiaui.org.br/" target="_blank" rel="noopener noreferrer">Portal oficial da FEPI <span aria-hidden="true">↗</span></a>}
export function NavIcon({name}){
 const paths={inicio:'M3 11l9-7 9 7 M5 10v10h5v-6h4v6h5V10',venda:'M4 5h16v11H4z M8 20h8 M12 16v4',caixa:'M4 7h16v12H4z M7 7V4h10v3 M4 12h16 M10 15h4',movimentos:'M4 8h15 M15 4l4 4-4 4 M20 16H5 M9 12l-4 4 4 4',consignacao:'M4 7h16v13H4z M8 7V4h8v3 M4 12h16 M9 15h6',catalogo:'M4 5h7v15H4z M11 5h5l4 15h-5z',acervo:'M4 5h16v14H4z M4 9h16 M9 9v10',exportacoes:'M12 3v12 M7 10l5 5 5-5 M4 16v5h16v-5',relatorios:'M4 4v16h16 M8 16v-4 M12 16V8 M16 16V5',usuarios:'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M4 21v-3a8 8 0 0 1 16 0v3',servicos:'M4 12h4l2-6 4 12 2-6h4'};
 return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" className="nav-icon"><path d={paths[name]||paths.venda}/></svg>
}
