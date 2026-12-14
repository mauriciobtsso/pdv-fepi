# PDV FEPI — Livraria Ramiro Gama

Aplicação de ponto de venda e gestão da Livraria Ramiro Gama, da Federação Espírita Piauiense (FEPI).

## Stack

- Frontend: React 19 + Vite
- Backend: FastAPI + Uvicorn
- Container: Docker
- Banco local atual: SQLite para desenvolvimento/homologação

## Aviso de publicação

Este repositório público contém apenas código e dados demonstrativos. O banco SQLite, snapshots do MarketUP, clientes, vendas, custos, DRE, credenciais e arquivos de operação não fazem parte do repositório.

A imagem Docker atual foi preparada para o modo local SQLite. Antes de usar Neon/PostgreSQL no Render, é necessário concluir a migração da camada de persistência: conexão por `DATABASE_URL`, schema/migrações PostgreSQL, substituição das operações específicas de SQLite e revisão dos backups/rotinas de integridade. Não use este estado como produção.

## Desenvolvimento local

```bash
cd backend
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
export PDV_MODE=demo
export PDV_ADMIN_PASSWORD='Troque9!senha'
python -m uvicorn pdv.main:app --host 127.0.0.1 --port 8000
```

Em outro terminal:

```bash
cd frontend
npm ci
npm run dev
```

## Segurança

Use variáveis de ambiente/secret manager para senhas e tokens. Nunca faça commit de `.env`, banco local, arquivos de backup, chaves, exportações do MarketUP ou dados de clientes.
