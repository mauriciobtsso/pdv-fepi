const when = (value) => {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Fortaleza",
  });
};

export function conflictSummary(detail) {
  if (!detail || detail.code !== "terminal_busy") return "";
  const terminal = detail.terminal_code || "PDV";
  const user = detail.username || "outro operador";
  const start = when(detail.started);
  return start
    ? `O PDV ${terminal} está aberto por ${user} desde ${start}.`
    : `O PDV ${terminal} está aberto por ${user}.`;
}

export function sessionSummary(stored) {
  if (!stored || !stored.user) return "";
  return `${stored.user.username} · PDV ${stored.user.terminal_code}`;
}

export function loginErrorMessage(error) {
  if (!error) return "";
  if (error.status === 429) return "Muitas tentativas. Aguarde cinco minutos.";
  if (error.status === 401) return "Usuário ou senha incorretos.";
  if (error.status === 403) return "Este usuário não pode entrar neste PDV.";
  return error.message || "Não foi possível entrar. Tente novamente.";
}
