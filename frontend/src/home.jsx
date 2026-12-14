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
  { page: "acervo", title: "Consultar livros", note: "Ver preço e estoque", permission: "sell" },
  { page: "caixa", title: "Caixa", note: "Conferir e fechar", permission: "cash" },
  { page: "clientes", title: "Clientes", note: "Cadastrar e consultar", permission: "customers" },
  { page: "relatorios", title: "Relatórios", note: "Vendas e auditoria", permission: "reports" },
  { page: "consignacao", title: "Consignações", note: "Livros consignados", permission: "consignment" },
  { page: "mensalidades", title: "Mensalidades", note: "Receber pagamentos", permission: "members_receive" },
  { page: "catalogo-produtos", title: "Produtos", note: "Livros e itens do PDV", permission: "catalog" },
  { page: "catalogo-importacoes", title: "Importações", note: "Atualizar catálogo e estoque", permission: "catalog" },
  { page: "catalogo-exportacoes", title: "Exportações", note: "Baixar ficheiros", permission: "reports" },
  { page: "usuarios", title: "Equipe e PDVs", note: "Usuários e perfis", permission: "users" },

  { page: "custos", title: "Custos e taxas", note: "Configurar custos", permission: "profit_admin" },
  { page: "servicos", title: "Serviços", note: "Backup e integrações", permission: null },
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
}) {
  const allowed = tasks
    .filter((task) => !task.permission || can(task.permission))
    .filter(
      (task) =>
        !(management || consultOnly) || !["venda", "caixa"].includes(task.page),
    );
  const main = allowed.filter((task) =>
    ["venda", "acervo", "caixa", "clientes"].includes(task.page),
  );
  const others = allowed.filter((task) => !main.includes(task));
  const showCash = can("cash");
  const modeTitle = management ? "Modo administração" : "Modo consulta";
  const modeText = management
    ? "Consulte as áreas de gestão. O atendimento e o caixa estão protegidos."
    : "Consulte o acervo sem abrir o caixa.";

  return (
    <div className="dashboard">
      <section className="card dashboard-hero">
        <div>
          <span className="eyebrow">Painel principal</span>
          <h2>Olá, {user.username}</h2>
          <p className="muted">
            PDV {user.terminal_code} · Livraria Ramiro Gama
          </p>
        </div>
        <span className="dashboard-status">{management ? "Gestão" : "Operação"}</span>
      </section>

      {(management || consultOnly) && (
        <section className="card dashboard-mode">
          <div>
            <span className="dashboard-kicker">Acesso atual</span>
            <h2>{modeTitle}</h2>
            <p>{modeText}</p>
          </div>
          <button className="secondary" onClick={onBack}>
            Voltar ao caixa
          </button>
        </section>
      )}

      {showCash && !management && !consultOnly && (
        <section className={"card dashboard-cash" + (cash ? "" : " closed")}>
          <div>
            <span className="dashboard-kicker">Situação do caixa</span>
            <h2>{cash ? "Caixa aberto" : "Caixa fechado"}</h2>
            <p>
              {cash
                ? `Aberto às ${openedAt(cash.opened)} · Dinheiro esperado: ${money(cash.expected)}.`
                : "Abra o caixa para começar o atendimento."}
            </p>
          </div>
          <button onClick={cash ? () => go("caixa") : onOpenCash}>
            {cash ? "Ver caixa" : "Abrir caixa"}
          </button>
        </section>
      )}

      <section className="card dashboard-actions">
        <div className="dashboard-section-heading">
          <div>
            <span className="dashboard-kicker">Acesso rápido</span>
            <h2>{management || consultOnly ? "Consultas disponíveis" : "O que você quer fazer?"}</h2>
          </div>
          <small>{main.length} opções</small>
        </div>
        <div className="home-grid">
          {main.map((task) => (
            <button
              key={task.page}
              className={
                "home-action" + (task.page === "venda" && cash ? " primary" : "")
              }
              onClick={() => go(task.page)}
            >
              <strong>{task.title}</strong>
              <small>{task.note}</small>
            </button>
          ))}
        </div>
        {others.length > 0 && (
          <div className="dashboard-secondary">
            <div className="dashboard-section-heading">
              <div>
                <span className="dashboard-kicker">Mais opções</span>
                <h3>Gestão e apoio</h3>
              </div>
              <small>{others.length} opções</small>
            </div>
            <div className="home-grid home-grid-secondary">
              {others.map((task) => (
                <button
                  key={task.page}
                  className="home-action secondary-action"
                  onClick={() => go(task.page)}
                >
                  <strong>{task.title}</strong>
                  <small>{task.note}</small>
                </button>
              ))}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
