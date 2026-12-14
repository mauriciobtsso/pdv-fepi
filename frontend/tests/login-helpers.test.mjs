import test from "node:test";
import assert from "node:assert/strict";
import {
  conflictSummary,
  sessionSummary,
  loginErrorMessage,
} from "../src/login-helpers.js";

test("explica quem está no terminal e desde quando", () => {
  const text = conflictSummary({
    code: "terminal_busy",
    terminal_code: "SEDE-01",
    username: "maria",
    started: "2026-12-14T13:20:00+00:00",
  });
  assert.match(text, /PDV SEDE-01/);
  assert.match(text, /maria/);
  assert.match(text, /10:20/);
});

test("não inventa conflito para outros erros", () => {
  assert.equal(conflictSummary(null), "");
  assert.equal(conflictSummary({ code: "outro" }), "");
});

test("resume a sessão guardada", () => {
  assert.equal(
    sessionSummary({ user: { username: "joao", terminal_code: "FEIRA-02" } }),
    "joao · PDV FEIRA-02",
  );
  assert.equal(sessionSummary(null), "");
});

test("traduz os erros comuns de acesso", () => {
  assert.equal(loginErrorMessage({ status: 401 }), "Usuário ou senha incorretos.");
  assert.match(loginErrorMessage({ status: 429 }), /cinco minutos/);
  assert.equal(
    loginErrorMessage({ status: 500, message: "Falha interna" }),
    "Falha interna",
  );
  assert.match(loginErrorMessage(null), /^$/);
});
