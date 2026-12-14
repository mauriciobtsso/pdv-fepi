import React, { useEffect, useState } from "react";
import { Brand, PortalLink } from "./brand.jsx";
import { EnrollOperator } from "./enrollment.jsx";
import { RecoverPassword } from "./recovery.jsx";
import { conflictSummary } from "./login-helpers.js";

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
  useEffect(() => {
    if (enrollment?.terminal_code) Terminal(enrollment.terminal_code);
  }, [enrollment]);
  if (stored)
    return (
      <div className="login">
        <section className="card login-card">
          <Brand />
          <h1>Você já está conectado</h1>
          <p>
            <strong>{stored.user.username}</strong> está usando este computador
            no PDV <strong>{stored.user.terminal_code}</strong>.
          </p>
          <button className="login-submit" onClick={onResume}>
            Continuar como {stored.user.username}
          </button>
          <button className="secondary" onClick={onDiscard} disabled={busy}>
            Sair e entrar com outra pessoa
          </button>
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
        </section>
      </div>
    );
  if (conflict)
    return (
      <div className="login">
        <section className="card login-card">
          <Brand />
          <h1>Este PDV já está aberto</h1>
          <p>{conflictSummary(conflict)}</p>
          <p className="muted">
            Para entrar como {conflict.values?.username}, encerre a sessão
            aberta. O caixa e as vendas ficam guardados.
          </p>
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
        </section>
      </div>
    );
  return (
    <div className="login">
      <section className="card login-card">
        <Brand />
        <h1>Entrar no PDV</h1>
        <p className="muted">Digite seu usuário e sua senha.</p>
        <form onSubmit={login}>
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
          <button className="login-submit" disabled={busy}>
            {busy ? "Entrando…" : "Entrar"}
          </button>
          <details className="login-terminal">
            <summary>Onde estou atendendo: PDV {terminal}</summary>
            <label>
              Código do PDV
              <input
                name="terminal_code"
                value={terminal}
                onChange={(e) => Terminal(e.target.value.toUpperCase())}
                required
                maxLength={30}
              />
            </label>
          </details>
        </form>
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
