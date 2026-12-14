import React from "react";
import { money } from "./api.js";

const openedAt = (value) => {
  if (!value) return "";
  const date = new Date(String(value).replace(" ", "T") + "Z");
  return Number.isNaN(date.getTime())
    ? ""
    : date.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
};

const tasks = [
  { page: "venda", title: "Vender", note: "Registrar uma venda", permission: "sell" },
  { page: "acervo", title: "Consultar um livro", note: "Ver preço e estoque", permission: "sell" },
  { page: "caixa", title: "Caixa", note: "Conferir, sangria ou fechar", permission: "cash" },
  { page: "clientes", title: "Clientes", note: "Cadastrar e consultar", permission: "customers" },
  { page: "relatorios", title: "Relatórios", note: "Vendas e auditoria", permission: "reports" },
  { page: "consignacao", title: "Consignações", note: "Livros em consignação", permission: "consignment" },
  { page: "mensalidades", title: "Mensalidades", note: "Receber mensalidades", permission: "members_receive" },
  { page: "catalogo", title: "Catálogo", note: "Produtos e importação", permission: "catalog" },
  { page: "usuarios", title: "Usuários e perfis", note: "Equipe e PDVs", permission: "users" },
  { page: "exportacoes", title: "Exportações", note: "Baixar arquivos", permission: "reports" },
  { page: "custos", title: "Custos e taxas", note: "Configurar custos", permission: "profit_admin" },
  { page: "servicos", title: "Serviços e backup", note: "Cópia de segurança", permission: null },
];

export function Home({
  user,
  cash,
  can,
  go,
  onOpenCash,
  management,
  consultOnly,
  onBack,
  status,
}) {
  const allowed = tasks
    .filter((t) => !t.permission || can(t.permission))
    .filter(
      (t) => !(management || consultOnly) || !["venda", "caixa"].includes(t.page),
    );
  const main = allowed.filter((t) =>
    ["venda", "acervo", "caixa", "clientes"].includes(t.page),
  );
  const others = allowed.filter((t) => !main.includes(t));
  const showCash = can("cash");
  return (
    <>
      <section className="card home-hero">
        <div>
          <h2>Olá, {user.username}</h2>
          <p className="muted">
            PDV {user.terminal_code} · Livraria Ramiro Gama
          </p>
        </div>
      </section>
      {(management || consultOnly) && (
        <section className="card home-cash">
          <div>
            <h2>{management ? "Você está no modo gestão" : "Modo consulta"}</h2>
            <p>
              {management
                ? "As telas de venda e caixa ficam escondidas."
                : "Você pode consultar o acervo sem caixa aberto."}
            </p>
          </div>
          <button onClick={onBack}>Abrir o caixa</button>
        </section>
      )}
      {showCash && !management && !consultOnly && (
        <section className={"card home-cash" + (cash ? "" : " closed")}>
          <div>
            <h2>{cash ? "Caixa aberto" : "Caixa fechado"}</h2>
            <p>
              {cash
                ? `Aberto às ${openedAt(cash.opened)}. Dinheiro esperado: ${money(cash.expected)}.`
                : "Abra o caixa para começar a atender."}
            </p>
          </div>
          <button onClick={cash ? () => go("caixa") : onOpenCash}>
            {cash ? "Ver o caixa" : "Abrir o caixa"}
          </button>
        </section>
      )}
      <section className="card">
        <h2>O que você quer fazer?</h2>
        <div className="home-grid">
          {main.map((t) => (
            <button
              key={t.page}
              className={
                "home-action" +
                (t.page === "venda" && cash ? " primary" : "")
              }
              onClick={() => go(t.page)}
            >
              <strong>{t.title}</strong>
              <small>{t.note}</small>
            </button>
          ))}
        </div>
        {others.length > 0 && (
          <>
            <h3 className="home-subtitle">Outras tarefas</h3>
            <div className="home-list">
              {others.map((t) => (
                <button
                  key={t.page}
                  className="secondary"
                  onClick={() => go(t.page)}
                >
                  {t.title}
                </button>
              ))}
            </div>
          </>
        )}
      </section>
    </>
  );
}
