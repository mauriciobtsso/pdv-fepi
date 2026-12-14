import React,{useState,useEffect} from 'react';
import {request} from './api.js';
export function RecoverPassword(){
 const [message,M]=useState(''),[busy,B]=useState(false);
 async function submit(e,reset){e.preventDefault();const f=Object.fromEntries(new FormData(e.target));M('');B(true);try{if(reset&&f.password!==f.confirm)throw Error('Senhas diferentes');delete f.confirm;const r=await request(reset?'/recovery/reset':'/recovery/request','',f);M(r.message);if(reset)e.target.reset()}catch(err){M(err.message)}finally{B(false)}}
 return <details><summary>Esqueci minha senha</summary>
  <p className="help-step">1. Peça o código</p>
  <p className="muted">O código vai para o e-mail cadastrado.</p>
  <form onSubmit={e=>submit(e,false)}><label>Usuário<input name="username" required autoComplete="username"/></label><button className="secondary" disabled={busy}>Pedir código</button></form>
  <p className="help-step">2. Use o código</p>
  <form onSubmit={e=>submit(e,true)}>
   <label>Usuário<input name="username" required autoComplete="username"/></label>
   <label>Código recebido<input name="code" required autoComplete="one-time-code"/></label>
   <label>Nova senha<input name="password" type="password" minLength={6} maxLength={12} autoComplete="new-password" required/></label>
   <label>Confirmar senha<input name="confirm" type="password" minLength={6} maxLength={12} autoComplete="new-password" required/></label>
   <button className="secondary" disabled={busy}>Redefinir senha</button>
  </form>
  <p role="status">{message}</p>
 </details>
}

export function RecoveryContacts({call,act,M,busy}){const [data,D]=useState(null);const load=async()=>D(await call('/recovery/contacts'));useEffect(()=>{act(load)},[]);return <section className="card"><h2>Recuperação de acesso</h2><p>{data?.smtp_configured?'Servidor de e-mail configurado; teste o envio antes de utilizar.':'Envio SMTP ainda não configurado. Consulte o manual.'}</p><details><summary>Cadastrar e-mail de recuperação</summary><p>O administrador deve conferir a titularidade do endereço antes de cadastrar. Não utilize um e-mail compartilhado por operadores.</p>{data?.users.map(u=><form key={u.id} onSubmit={e=>{e.preventDefault();const form=e.target;const f=Object.fromEntries(new FormData(form));act(async()=>{await call('/recovery/contacts/'+u.id,f,'PUT');form.elements.admin_password.value='';await load();M('Contato atualizado')})}}><strong>{u.username}</strong><label>E-mail de recuperação<input type="email" name="email" defaultValue={u.email||''}/></label><label>Confirme a senha do administrador<input type="password" name="admin_password" required autoComplete="current-password"/></label><button disabled={busy}>Salvar contato</button></form>)}</details></section>}
