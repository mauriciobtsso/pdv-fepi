import React, { useEffect, useState } from "react";
import { Brand, PortalLink } from "./brand.jsx";
import { EnrollOperator } from "./enrollment.jsx";
import { RecoverPassword } from "./recovery.jsx";
import { conflictSummary } from "./login-helpers.js";

function LoginHead({ title, note }) {
  return (
    <div className="login-head">
      <h1>{title}</h1>
      {note && <p>{note}</p>}
    </div>
  );
}

export function LoginScreen({
  login,
  busy,
  err,
  msg,
  enrollment,
  onRegistered,
  stored,
  onResume,
  onDiscard,
  conflict,
  onTakeover,
  onKeep,
}) {
  const [terminal, Terminal] = useState(
    () => localStorage.getItem("pdv-terminal-code") || "SEDE-01",
  );
  const [change, Change] = useState(false);
  useEffect(() => {
    if (enrollment?.terminal_code) Terminal(enrollment.terminal_code);
  }, [enrollment]);
  const alerts = (
    <>
      {err && (
        <p role="alert" className="error">
          {err}
        </p>
      )}
      {msg && (
        <p role="status" className="success">
          {msg}
        </p>
      )}
    </>
  );
  if (stored)
    return (
      <div className="login">
        <section className="card login-card">
          <header className="login-brand">
            <Brand />
          </header>
          <LoginHead title="Você já está conectado" />
          <p className="login-note">
            <strong>{stored.user.username}</strong> está neste computador, no
            PDV <strong>{stored.user.terminal_code}</strong>.
          </p>
          <div className="login-actions">
            <button className="login-submit" onClick={onResume}>
              Continuar como {stored.user.username}
            </button>
            <button className="secondary" onClick={onDiscard} disabled={busy}>
              Sair e entrar com outra pessoa
            </button>
          </div>
          {alerts}
        </section>
      </div>
    );
  if (conflict)
    return (
      <div className="login">
        <section className="card login-card">
          <header className="login-brand">
            <Brand />
          </header>
          <LoginHead title="Este PDV já está aberto" />
          <p className="login-note">{conflictSummary(conflict)}</p>
          <p className="login-note muted">
            Para entrar como {conflict.values?.username}, encerre a sessão
            aberta. O caixa e as vendas ficam guardados.
          </p>
          <div className="login-actions">
            <button
              className="login-submit"
              onClick={() => onTakeover(conflict.values)}
              disabled={busy}
            >
              {busy ? "Entrando…" : "Encerrar a sessão e entrar"}
            </button>
            <button className="secondary" onClick={onKeep} disabled={busy}>
              Não entrar agora
            </button>
          </div>
        </section>
      </div>
    );
  return (
    <div className="login">
      <section className="card login-card">
        <header className="login-brand">
          <Brand />
        </header>
        <LoginHead title="Entrar no PDV" note="Use o seu usuário e a sua senha." />
        <form className="login-form" onSubmit={login}>
          <label>
            Usuário
            <input
              name="username"
              defaultValue={enrollment?.username || ""}
              autoComplete="username"
              required
              autoFocus
            />
          </label>
          <label>
            Senha
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              required
            />
          </label>
          <input type="hidden" name="terminal_code" value={terminal} />
          <button className="login-submit" disabled={busy}>
            {busy ? "Entrando…" : "Entrar"}
          </button>
        </form>
        <div className="login-terminal">
          <span>
            Onde estou atendendo: <strong>PDV {terminal}</strong>
          </span>
          <button
            type="button"
            className="link-button"
            onClick={() => Change(!change)}
            aria-expanded={change}
          >
            {change ? "Fechar" : "Trocar"}
          </button>
        </div>
        {change && (
          <label className="login-terminal-field">
            Código do PDV
            <input
              value={terminal}
              onChange={(e) => Terminal(e.target.value.toUpperCase())}
              maxLength={30}
              autoFocus
            />
          </label>
        )}
        {alerts}
        <details className="login-help">
          <summary>Precisa de ajuda?</summary>
          <RecoverPassword />
          <EnrollOperator onRegistered={onRegistered} />
          <div className="login-footer">
            <PortalLink />
            <small>PDV FEPI · v0.15.0</small>
          </div>
        </details>
      </section>
    </div>
  );
}
