# Histórico e funções — PDV FEPI

## Regra obrigatória para a IA

A IA deve ler este ficheiro no início de cada sessão. A IA deve atualizar o ambiente antes de alterar o projeto. Para isso, deve ler `REQUIREMENTS` e todos os manifestos de tecnologia usados no projeto. Deve instalar ou atualizar as dependências declaradas, sem atualizar ferramentas globais sem autorização explícita. Deve registar neste ficheiro cada pedido, ação executada, erro, falha, solução, teste e risco pendente.

A IA deve usar frases curtas. Deve usar palavras simples. Deve usar voz ativa. Deve manter os termos consistentes. Em português, esta regra adapta os princípios da técnica ASD-STE100. Esta regra não declara conformidade formal com as regras de inglês técnico.

A IA não deve expor senhas, tokens, chaves, connection strings, dados pessoais, dados comerciais ou ficheiros privados. A IA não deve apagar, resetar, recriar ou substituir o banco Neon sem confirmação explícita. A IA não deve publicar em produção enquanto login, banco, venda, estoque, caixa, persistência após reinício e layout responsivo não estiverem validados.

## 2026-12-14 — Preparação inicial

### Pedido recebido

Preparar, migrar, publicar e modernizar o PDV/ERP da Livraria Ramiro Gama da FEPI. O destino previsto é PostgreSQL persistente no Neon, com publicação no Render. O anexo exige diagnóstico, testes, segurança, responsividade e registo completo das ações.

### Ações executadas

- Li o anexo recebido.
- Clonei `mauriciobtsso/pdv-fepi` para `/home/ubuntu/projects/pdv-fepi`.
- Confirmei a branch inicial `main` e os dois commits existentes.
- Criei a branch de trabalho `chore/preparacao-neon-render`.
- Confirmei as tecnologias declaradas: Python, FastAPI, Uvicorn, React 19, Vite, JavaScript, Docker e SQLite.
- Criei `backend/.venv`.
- Instalei as dependências de `backend/requirements.txt`.
- Instalei as dependências de `frontend/package-lock.json` com `npm ci`.
- Verifiquei as versões locais de Python, Node.js e npm.

### Estado encontrado

- Python disponível: 3.12.3.
- Node.js disponível: 22.23.4.
- npm disponível: 10.9.9.
- Docker não está disponível nesta sessão.
- Backend: FastAPI com Uvicorn.
- Frontend: React 19 com Vite.
- Banco: SQLite.
- PostgreSQL: não implementado.
- `DATABASE_URL`: não implementada.
- Render: não há configuração no repositório.
- Neon: não foi consultado nesta etapa.
- Testes: há testes Python com pytest e testes JavaScript do frontend.
- O `.gitignore` exclui bancos SQLite, backups, exportações, credenciais e ficheiros sensíveis.

### Riscos e falhas

- A migração para PostgreSQL ainda não começou.
- O `Dockerfile` usa SQLite como banco principal.
- O código contém operações específicas de SQLite, como `rowid`, `lastrowid`, `last_insert_rowid`, `PRAGMA`, `BEGIN IMMEDIATE`, `INSERT OR IGNORE` e `INSERT OR REPLACE`.
- Não é seguro publicar o estado atual como produção.
- Não foi possível validar o build Docker porque o executável `docker` não está instalado.

### Solução aplicada

- Mantive a branch `main` sem alterações.
- Separei o trabalho numa branch própria.
- Instalei as dependências do projeto em ambiente local isolado para permitir os testes.
- Não alterei o Neon, o Render ou dados de produção.

### Próximo passo

Completar o diagnóstico do código e apresentar o diagnóstico resumido antes de implementar a migração PostgreSQL, conforme o anexo.

## 2026-12-14 — Diagnóstico inicial e validação local

### Pedido executado

Inspecionar o repositório, confirmar a tecnologia atual, validar testes e verificar os recursos conectados antes da migração.

### Diagnóstico resumido

- Branch de trabalho: `chore/preparacao-neon-render`.
- Branch original: `main`.
- Commits existentes: `ebe2561` e `eada1ec`.
- Backend: FastAPI, Uvicorn, Pydantic e SQL direto com SQLite.
- Frontend: React 19, Vite, JavaScript/JSX e ZXing.
- Persistência atual: SQLite local, com `PDV_DB`.
- Docker: imagem multiestágio Node + Python. A imagem ainda usa SQLite.
- Render: nenhum serviço existe no workspace autorizado.
- Neon: o projeto `pdv-fepi` existe. A região é `aws-sa-east-1`.
- Neon: a branch `production` está pronta, é a branch padrão e tem proteção. Ela deve ser preservada.
- Base e tabelas Neon: aguardam a consulta de leitura desta fase.
- PostgreSQL no código: não existe adaptação.
- `DATABASE_URL`: não existe no código.
- Rotas: autenticação, utilizadores, produtos, importação MarketUP, clientes, vendas, pagamentos, estoque, caixa, auditoria, exportação, backup, recuperação, consignação, lucro, recebíveis, presença e terminais.
- Tabelas esperadas: utilizadores, papéis, sessões, produtos, vendas, linhas, pagamentos, caixa, movimentos de estoque, auditoria, clientes, MarketUP, consignação, lucro, recebíveis, terminais, presença, recuperação, backups e configurações.
- Dados privados possíveis: senhas cifradas, CPF, telefone, e-mail, clientes, vendas, custos, relatórios e referências MarketUP.

### Testes executados

- `python -m pytest -q` na raiz: falhou por não encontrar o pacote `pdv`. Causa: o projeto exige execução na pasta `backend` ou configuração de `PYTHONPATH`.
- `cd backend && ../backend/.venv/bin/python -m pytest -q`: passou. Resultado: 89 aprovados, 2 ignorados e 1 aviso de depreciação.
- `npm --prefix frontend run build`: passou. Resultado: build Vite concluído.
- `git diff --check`: ainda pendente após as alterações de migração.
- Build Docker: pendente. O executável Docker não está disponível.

### Recursos conectados

- Neon: projeto `pdv-fepi` encontrado.
- Render: workspace autorizado encontrado. Não há serviços listados.
- Não alterei dados, branches ou configurações do Neon.
- Não alterei serviços ou configurações do Render.

### Problemas encontrados

1. O backend depende de SQLite.
2. O `Dockerfile` define `PDV_DB=/data/pdv.sqlite3`.
3. Há SQL específico de SQLite em vários módulos.
4. O teste na raiz não funciona sem o diretório correto.
5. O frontend usa uma dependência que pede Node 24. A sessão usa Node 22. O build passou, mas o aviso permanece.
6. O projeto não possui serviço Render criado.
7. O projeto não possui configuração de deploy para Render.

### Riscos pendentes

- Não iniciar migração estrutural na branch `production` do Neon sem backup e confirmação dos dados.
- Não criar o serviço Render antes de existir um backend compatível com PostgreSQL.
- Não publicar o projeto atual.

## 2026-12-14 — Confirmação da base Neon

### Resultado

- Projeto confirmado: `pdv-fepi`.
- Região confirmada: `aws-sa-east-1`.
- Branch confirmada: `production`.
- Estado da branch: pronta.
- Base confirmada: `neondb`.
- Schema confirmado: `public`.
- A branch contém tabelas, sequências, índices e uma view de consignação.
- A branch não foi alterada.

### Falha corrigida no registo

O primeiro registo dizia que a consulta de base estava pendente. A consulta terminou depois. O resultado correto é `neondb`, com tabelas existentes. Este histórico foi atualizado para refletir o resultado confirmado.

### Risco

A existência de tabelas não prova que o esquema é compatível com o código atual. É necessário comparar colunas, tipos, constraints, índices e dados antes de usar a base.

## 2026-12-14 — Primeira camada local PostgreSQL

### Alterações

- Adicionei `psycopg[binary]` ao `backend/requirements.txt`.
- Adicionei a leitura de `DATABASE_URL` em `backend/pdv/db.py`.
- Mantive SQLite quando `DATABASE_URL` não está definida.
- Adicionei um cursor de compatibilidade para placeholders `?`, leitura por nome e operações simples de inserção.
- Evitei executar o DDL específico de SQLite quando o modo PostgreSQL está ativo.

### Validação

- A sintaxe Python passou.
- `git diff --check` passou.
- O driver PostgreSQL foi instalado no ambiente virtual.
- O resultado completo do pytest e do build frontend está nos logs temporários da sessão e será registado após a leitura.

### Limites conhecidos

- A migração ainda é parcial.
- Permanecem `rowid`, `last_insert_rowid`, `lastrowid`, `PRAGMA` e outras operações específicas de SQLite em módulos de negócio.
- Ainda não testei uma conexão real com o Neon. Não existe `DATABASE_URL` disponível nesta sessão, e nenhuma connection string foi exposta ou gravada.
- Não escrevi no Neon.
- Não criei nem publiquei serviço no Render.

### Resultado confirmado após a alteração

- Instalação das dependências: passou.
- `cd backend && ../backend/.venv/bin/python -m pytest -q`: passou. Resultado: 89 aprovados, 2 ignorados e 1 aviso de depreciação.
- `npm --prefix frontend run build`: passou.
- Build Vite: 290 módulos transformados.
- `python -m compileall -q backend/pdv`: passou.
- `git diff --check`: passou.

### Interpretação

Os testes locais SQLite continuam estáveis. Isto não prova que o PostgreSQL está pronto. A execução real contra o Neon continua pendente porque a sessão não recebeu uma `DATABASE_URL` utilizável. Não foi exibida nem gravada qualquer credencial.

## 2026-12-14 — Fecho da etapa executada

### Alterações finais

- Adicionei o endpoint `GET /health`.
- Ajustei o `Dockerfile` para escutar `PORT` quando o Render fornecer essa variável. O padrão local continua a ser `8000`.
- Documentei `DATABASE_URL` e `/health` no README.
- Adicionei testes unitários para a conversão inicial de SQL PostgreSQL.

### Testes finais

- `python -m compileall -q backend/pdv backend/tests`: passou.
- `cd backend && ../backend/.venv/bin/python -m pytest -q`: passou. Resultado: 93 aprovados, 2 ignorados e 1 aviso de depreciação.
- `npm --prefix frontend run build`: passou.
- Vite transformou 290 módulos.
- `git diff --check`: passou.

### Estado de publicação

- Neon: não alterado.
- Neon `production`: preservado.
- Neon `neondb`: apenas consultado em leitura.
- Render: não alterado.
- Render: não existe serviço no workspace autorizado.
- URL pública: não existe nesta etapa.
- Docker: não validado porque o executável não está instalado na sessão.

### Estado de prontidão

O projeto não está pronto para produção. A camada PostgreSQL ainda é parcial. Ainda há SQL específico de SQLite em módulos de negócio. Não validei login, vendas, estoque, caixa, recuperação após erro, concorrência e reinício contra o Neon. Não publiquei a aplicação.

### Próximo passo recomendado

Concluir a conversão de `rowid`, `last_insert_rowid`, `lastrowid`, `INSERT OR REPLACE`, `PRAGMA` e transações SQLite. Depois, validar todos os fluxos numa branch Neon de homologação com backup confirmado. Só depois criar o Web Service no workspace Render autorizado.

## 2026-12-14 — Conversão PostgreSQL e homologação Neon

### Pedido executado

Converter as ocorrências SQLite do código cloud, criar uma branch Neon de homologação, executar testes e preparar staging no Render.

### Ações executadas

- Substituí `rowid` por IDs explícitos nas tabelas com chave própria.
- Substituí `last_insert_rowid()` e `lastrowid` por `INSERT ... RETURNING id`.
- Fiz `stock.record` devolver o ID criado com `RETURNING id`.
- Substituí `INSERT OR IGNORE` e `INSERT OR REPLACE` por `ON CONFLICT`.
- Substituí as verificações cloud com `PRAGMA table_info` por `information_schema` no PostgreSQL. Mantive o acesso PRAGMA apenas dentro do modo SQLite local.
- Mantive backups, restauração e validação de ficheiros SQLite nos módulos locais.
- Adicionei ordenação de pagamentos por `payments.id` no PostgreSQL e por `rowid` apenas no SQLite local.
- Criei a branch Neon `homologacao-pdv-fepi` a partir da branch `production`.
- Confirmei a base `neondb`, as tabelas e a cópia isolada de dados.
- Executei quatro testes de compatibilidade PostgreSQL contra a branch Neon.
- Executei um smoke test da aplicação contra a branch Neon. O endpoint `/health` devolveu `200 ok`.
- Confirmei o workspace Render autorizado. Não havia serviços.

### Erros e soluções

- A criação inicial da branch Neon falhou porque a conta não permite alterar o intervalo de suspensão. Repeti a criação sem esse parâmetro. A branch foi criada com sucesso.
- A primeira suite local falhou por falta de `PYTHONPATH`. Reexecutei a suite a partir de `backend` com `PYTHONPATH=.`.
- A conversão inicial causou uma colisão entre a função `columns` e uma variável local. Renomeei a variável para `register_columns`.
- A ordenação inicial usou `payments.id` no SQLite local, onde a tabela histórica não tem essa coluna. Criei `payment_order` por backend e corrigi a consulta sem alias.
- A suite completa passou após as correções.

### Testes

- Backend local: `93 passed, 2 skipped, 1 warning`.
- Testes críticos locais: `24 passed, 1 warning`.
- Frontend: build Vite aprovado.
- PostgreSQL/Neon: `4 passed` em `test_postgres_compat.py`.
- Smoke Neon: `/health` devolveu HTTP 200 e estado `ok`.
- `compileall`: aprovado.
- `git diff --check`: aprovado.

### Estado e riscos

- A branch Neon `production` não foi alterada.
- A branch de homologação contém uma cópia isolada dos dados existentes. Os testes de integração escritos para SQLite não foram executados em massa contra a branch Neon para evitar misturar dados de teste com os dados copiados.
- O login, a venda real, a persistência após reinício e a responsividade ainda precisam de validação E2E no staging.
- O Docker não foi validado localmente porque não está instalado.
- O serviço Render ainda não foi criado.

## 2026-12-14 — Render staging

### Ações executadas

- Publiquei a branch Git `chore/preparacao-neon-render` no repositório GitHub.
- Criei o serviço Render `pdv-fepi-staging` no workspace autorizado.
- Configurei o runtime Docker com `./Dockerfile` e o contexto na raiz do repositório.
- Configurei a branch Git de staging e o deploy automático.
- Configurei `DATABASE_URL` como variável secreta do Render, apontando para a branch Neon de homologação.
- Configurei `PDV_MODE=demo` para o ambiente de staging.
- Usei o plano free e a região Oregon, valores aceites pela integração Render.

### Validação

- Build Render: concluído com sucesso.
- Serviço: disponível em `https://pdv-fepi-staging.onrender.com`.
- Endpoint público `/health`: HTTP 200, estado `ok`.
- Nenhum deploy de produção foi iniciado.

### Riscos pendentes

- O staging está público. Login, venda, caixa, estoque, reinício e layout responsivo ainda precisam de uma validação E2E completa.
- A região Oregon pode não ser a mais próxima dos utilizadores em Portugal ou no Brasil. Não alterei a região sem instrução específica.

## 2026-12-14 — Reset de acesso da homologação

### Pedido executado

Resetar a palavra-passe do utilizador administrador apenas na branch Neon de homologação.

### Ações executadas

- Atualizei a palavra-passe do utilizador `admin` somente na branch `homologacao-pdv-fepi`.
- Validei o hash com a política existente do projeto.
- Não alterei a branch Neon `production`.

### Erro encontrado

- O login no Render devolveu HTTP 500 depois do reset.
- O log mostrou `KeyError: 0` no `PostgresCursor` ao ler uma linha `RETURNING id` com `dict_row`.

### Solução

- O cursor agora lê `row['id']` quando o driver devolve uma linha por nome.
- Mantive a leitura por posição para cursores que devolvem tuplos.

### Testes

- 28 testes críticos aprovados.
- Inclui o teste do cursor PostgreSQL, vendas, exportações e lucro.
- Compilação Python aprovada.

### Risco pendente

- O Render precisa concluir o novo deploy antes de repetir a validação pública do login.

### Resultado final do reset

- O primeiro login após o reset devolveu HTTP 500.
- A causa foi a leitura de linhas PostgreSQL por posição em respostas `dict_row`.
- Corrigi o adaptador com `HybridRow`, que aceita acesso por nome e por posição.
- Testes locais críticos: 28 aprovados.
- Novo deploy Render publicado.
- Login no staging: HTTP 200 e token recebido.
- A produção não foi alterada.

## 2026-12-14 — Redesign visual baseado nos cinco ecrãs

### Pedido recebido

Modernizar a interface pública do `pdv-fepi` com base no PDF `01-dashboard.pdf`. Usar os cinco ecrãs como referência visual principal. Preservar a identidade FEPI e Livraria Ramiro Gama. Não copiar o layout de forma pixel a pixel.

### Ambiente atualizado antes da alteração

- Li este histórico antes de editar.
- Li `backend/requirements.txt`.
- Li `frontend/package.json`.
- Confirmei Python 3.12.3, Node.js 22.23.4 e npm 10.9.9.
- Confirmei FastAPI 0.168.0, Uvicorn 0.57.0, Pydantic 2.14.4 e psycopg 3.3.10 no ambiente virtual.
- Confirmei React 19.3.1, React DOM 19.3.1, Vite 6.4.6 e ZXing 0.2.1/0.23.0.

### Ações executadas

- Inspecionei `frontend/src/main.jsx`, `style.css`, `design-v04.css`, `appearance.css`, `mobile.css`, `compact.css` e `brand.jsx`.
- Criei `frontend/src/design-system.css`.
- Importei a nova folha depois das folhas existentes. Isso consolida as regras sem alterar os componentes de negócio.
- Apliquei sidebar azul-marinho no modo claro, acento verde-água, cartões brancos, bordas suaves, sombras leves, cabeçalho compacto, tabelas mais claras e estados consistentes.
- Mantive a navegação recolhível em telas médias e pequenas.
- Mantive alvos de toque com pelo menos 44 px.
- Mantive a paleta alternativa `Azul FEPI` e o controlo de tamanho de texto.
- Não alterei endpoints, banco Neon, Render, credenciais, sessões ou dados.

### Resultado da validação

- `npm run build` em `frontend`: passou. Vite transformou 291 módulos.
- `node --test tests/*.test.mjs` em `frontend`: passou. Cinco testes aprovados.
- `vite preview` local: respondeu HTTP 200.
- `git diff --check`: passou.

### Erro e solução

O comando inicial `npm test --if-present` foi executado na raiz. A raiz não possui `package.json`, por isso o npm devolveu `ENOENT`. Reexecutei os testes em `frontend` com `node --test tests/*.test.mjs`. Os cinco testes passaram.

### Riscos

- O PDF apresenta uma visão geral com cartões e gráficos. A aplicação atual não possui uma rota separada de dashboard. O redesign usa os componentes de métricas existentes e não inventa dados.
- A paginação real das listas continua a ser uma etapa separada. Esta alteração é visual.
- A validação visual foi feita por inspeção de código, build e preview HTTP. A sessão não tem browser local habilitado para captura visual.
- O staging ainda precisa receber o commit corrigido desta etapa antes da validação pública.


### Deploy e validação pública

- Commit visual publicado: `d863dbe`.
- Render reconheceu o novo commit no serviço `pdv-fepi-staging`.
- Deploy concluído com estado `live`.
- URL pública de staging respondeu HTTP 200.
- O bundle público contém os tokens do design system, incluindo `--ds-navy` e `#102b4a`.
- A branch de trabalho continua separada de `main`.
- Neon e dados de produção não foram alterados.


### Erro de manutenção do histórico

Durante o registo dos resultados, uma escrita sem modo de anexação substituiu o conteúdo completo do histórico em duas ocasiões. A causa foi o uso do modo de escrita padrão em vez do modo de anexação. Restaurei o ficheiro a partir do commit anterior, reapliquei os blocos no fim e conferi o total de linhas. O commit corrigido preserva o histórico completo. O frontend não foi afetado.


## 2026-12-14 — Correção da importação de produtos MarketUP

### Pedido recebido

O arquivo `Produtos3.xlsx`, exportado pelo MarketUP, falhava com a mensagem `Arquivo inválido: Cabeçalhos vazios ou duplicados`. A tela Catálogo não permitia cadastrar produtos, não tinha botão claro de importação e não mostrava o progresso.

### Diagnóstico do arquivo

A planilha tem a aba `Plan 1`, 2.370 linhas de produtos e 39 cabeçalhos válidos. O arquivo também contém uma 40ª coluna vazia no fim. O parser tratava essa coluna final como erro. A planilha usa os nomes oficiais do MarketUP, como `Código de Barras`, `Descrição`, `Preço de Custo`, `Preço Venda Varejo` e `Quantidade em Estoque`.

Foram encontrados 12 registros com estoque `-1`. O banco do PDV não aceita estoque negativo.

### Ações executadas

- Ajustei o parser para remover somente colunas vazias no fim da linha de cabeçalho.
- Mantive a rejeição de cabeçalhos vazios no meio e de cabeçalhos duplicados.
- Mantive o preenchimento seguro de linhas menores que o cabeçalho.
- Adicionei mapeamento automático para os nomes oficiais do MarketUP.
- Adicionei leitura opcional do preço de custo.
- Converti saldos negativos do MarketUP para estoque zero antes da gravação local.
- Adicionei o endpoint `POST /api/catalog/product` para cadastro manual.
- O cadastro manual valida SKU duplicado e código de barras duplicado.
- O cadastro manual grava o movimento inicial de estoque e a auditoria.
- Adicionei o botão `Preparar arquivo`.
- Adicionei o botão `Preparar estoque` para arquivos separados.
- Mantive a conferência antes da aplicação.
- Adicionei uma barra de progresso com as etapas de leitura, conferência e aplicação.
- Adicionei o botão `Cadastrar produto` na tela Catálogo.
- Adicionei formulário para SKU, código de barras, nome, preço, estoque inicial e custo.

### Testes

- Parser com o arquivo real: 39 cabeçalhos e 2.370 produtos lidos.
- Parser com estoque negativo: valor convertido para zero.
- Testes de PDV e comércio: 23 aprovados.
- Suíte completa backend: 95 aprovados, 2 ignorados e 1 aviso conhecido.
- Testes frontend: 5 aprovados.
- Build Vite: aprovado, 291 módulos transformados.
- `git diff --check`: aprovado.

### Erros encontrados e soluções

O primeiro teste isolado de `test_commerce.py` não encontrou o fixture `client`. Executei os testes junto com `test_pdv.py`, que fornece o fixture, e obtive 23 aprovações.

Durante a edição, duas escritas sem modo de anexação substituíram temporariamente o arquivo de teste e a folha de design system. Restaurei ambos a partir do Git e reapliquei somente os novos blocos em modo de anexação. O conteúdo original foi preservado. O erro foi registrado para evitar repetição.

### Riscos

O progresso exibido é por etapas do pedido HTTP. Não é um percentual de linhas processadas no servidor. Uma futura versão pode usar uma fila de importação e consulta de progresso real para arquivos muito grandes.

Saldos negativos são convertidos para zero. O usuário deve revisar esses itens na conferência do MarketUP.

A importação continua a substituir ou atualizar o catálogo conforme as regras atuais. Nenhum dado do Neon foi alterado nesta etapa.

## 2026-12-14 — Publicação da correção do importador e do cadastro

### Pedido

Publicar a correção da importação MarketUP e do cadastro manual de produtos. Verificar o deploy automático no Render, a URL pública de staging e o bundle publicado.

### Ações executadas

- Publiquei o commit `973b0c5` na branch `chore/preparacao-neon-render`.
- Confirmei que a branch local e a remota estão sincronizadas.
- Verifiquei o deploy do serviço Render `srv-dcg0c8ss728c73epf440`.
- O Render iniciou o deploy por novo commit e terminou com estado `live`.
- Testei `https://pdv-fepi-staging.onrender.com/`.
- A URL respondeu `HTTP 200`.
- O bundle ativo foi `assets/index-BD6OytiY.js`.
- Confirmei no bundle os textos `Preparar arquivo`, `Preparar estoque` e `Cadastrar produto`.

### Erros e falhas

- Não houve erro no push, no deploy ou no teste HTTP.
- Durante a verificação, a primeira consulta encontrou o deploy em `update_in_progress`. Aguardei a conclusão e confirmei o estado final `live`.

### Riscos

- A validação pública confirma a resposta HTTP e a presença dos textos no bundle. Não substitui um teste manual completo no navegador com login e dados reais.
- Nenhum dado do Neon foi alterado nesta publicação.

## 2026-12-14 — Login simples, tela inicial clara e troca de operador

### Pedido

Simplificar a caixa de login, que tinha informação a mais. Deixar claro o que fazer na tela após o login, porque os voluntários têm pouca familiaridade com tecnologia. No login do terminal, quando o sistema identifica que já existe sessão, dar a opção de sair e entrar com o usuário atual, ou não sair.

### Diagnóstico

A tela de login tinha quatro blocos: texto longo de boas-vindas, formulário, cadastro de operador e recuperação de senha. O bloco de ajuda mostrava todos os campos de uma vez, porque a regra genérica `form{display:grid}` anulava o estado fechado do elemento `details`. Isso valia para toda a aplicação.

Depois do login, a página inicial abria direto na venda. Duas barras técnicas de estado (MarketUP e contagem de PDVs) e uma etiqueta "CONTINGÊNCIA LOCAL" apareciam no topo. O menu tinha 12 itens com nomes longos.

O login recusava o segundo acesso ao mesmo terminal com a mensagem "PDV já está aberto neste terminal ou navegador". Não mostrava quem estava na sessão e não oferecia escolha.

### Ações executadas

- Criei `frontend/src/login.jsx` com uma tela por objetivo.
- A tela de entrada mostra só usuário, senha e o botão Entrar.
- O código do PDV ficou recolhido em "Onde estou atendendo".
- Cadastro de operador, recuperação de senha e link do portal ficaram em "Precisa de ajuda?".
- Criei `frontend/src/login-helpers.js` com os textos de erro e de conflito.
- Criei `frontend/src/home.jsx` com a tela Início.
- A tela Início mostra o próximo passo: caixa fechado, caixa aberto ou modo gestão.
- A tela Início mostra quatro ações grandes: Vender, Consultar um livro, Caixa e Clientes.
- As demais tarefas ficam em "Outras tarefas".
- Adicionei Início ao menu e passei a abrir essa tela após a conferência do caixa.
- Encurtei os nomes do menu: Venda, Caixa, Consulta, Custos, Usuários e Serviços.
- Retirei do topo as barras técnicas e a etiqueta de contingência.
- Mantive um aviso simples quando o modo é demonstração.
- Guardei a sessão em `sessionStorage` para sobreviver a uma atualização da página.
- Ao recarregar, o sistema mostra "Você já está conectado" com dois botões: "Continuar como <usuário>" e "Sair e entrar com outra pessoa".
- O servidor passa a devolver o nome do operador e a hora de início quando o PDV está ocupado.
- A tela mostra "Este PDV já está aberto" com dois botões: "Encerrar a sessão e entrar" e "Não entrar agora".
- A troca de operador grava o evento de auditoria `terminal_takeover`.
- Corrigi a regra global para que blocos `details` fechados não ocupem espaço.
- Reforcei a borda dos campos do login e acrescentei a dica "Digite o valor contado para continuar".
- Troquei o texto "Etapa 2 de 2" por "Conferência do caixa".

### Testes executados

- Suíte completa do backend: 96 aprovados, 2 ignorados e 1 aviso conhecido.
- Testes do frontend: 9 aprovados, sendo 4 novos para as mensagens do login.
- Build Vite: aprovado, 294 módulos transformados.
- `git diff --check`: aprovado.
- Teste visual no navegador, em modo demonstração:
  - Login simplificado.
  - Abertura e conferência do caixa.
  - Tela Início com as ações.
  - Recarga da página com a opção de continuar a sessão.
  - Segundo acesso ao mesmo PDV com o aviso de terminal ocupado.
  - Troca de operador pela tela.
  - Tela de venda sem alterações.

### Erros encontrados e soluções

O conteúdo dos blocos de ajuda aparecia fora do cartão de login. A causa era a regra `form{display:grid}` da folha antiga, que anulava o estado fechado do `details`. A correção foi `details:not([open]) > *:not(summary){display:none!important}` no design system.

O comando `node --test tests/` falhou porque a versão do Node não aceita uma pasta como argumento. Usei `node --test "tests/*.test.mjs"`.

### Riscos

A troca de operador é permitida a qualquer usuário que acerte a senha no mesmo PDV. O evento fica na auditoria. O caixa não fecha.

A sessão guardada vale por separador do navegador. Ao fechar o separador, o usuário entra novamente.

O botão "Continuar" depende da sessão ainda válida. O sistema mantém a sessão viva enquanto mostra a pergunta.

Nenhum dado do Neon foi alterado.

## 2026-12-14 — Login centrado e legível nos dois temas

### Pedido

Melhorar a tela de login. Centralizar as informações. Usar estilo profissional, com espaçamento correto e letras pequenas e elegantes. Mostrar o logotipo e o nome da livraria. Manter usuário e senha, com a senha sempre oculta. Corrigir as cores do texto quando o tema muda para azul, porque o texto digitado não era visível. Manter "onde estou atendendo" e a opção de trocar. Manter a ajuda, com os formulários de senha e de cadastro menores e mais elegantes. Publicar no GitHub sem esperar o Render.

### Diagnóstico

No tema azul, o cartão de login ficava azul-escuro. Os campos ficavam brancos, mas o texto usava a cor clara do tema. O texto digitado ficava quase invisível. O mesmo ocorria com os títulos e os rótulos dentro do cartão.

O mesmo erro existia nos outros campos da aplicação, porque a folha global pinta os campos de branco e o tema azul define o texto como claro.

### Ações executadas

- Refiz `frontend/src/login.jsx` com um único cartão centrado.
- Coloquei o logotipo e o nome da livraria no topo, em coluna e centrados.
- Usei o título "Entrar no PDV" com uma linha curta de apoio.
- Diminuí os títulos, os rótulos e os textos auxiliares.
- Deixei os campos com 46 px de altura e texto de 0,95 rem.
- Mantive a senha com `type="password"`, sempre oculta.
- Separei as cores do login em variáveis: `--login-ink`, `--login-muted`, `--login-line` e `--login-field-ink`.
- Os campos ficam sempre brancos, com texto escuro, nos dois temas.
- Criei uma regra global para os campos brancos: `input, select, textarea { color: #16283c }`.
- Coloquei "Onde estou atendendo: PDV SEDE-01" numa linha própria, com o link "Trocar".
- O campo do código do PDV só aparece quando o utilizador clica em "Trocar".
- O valor do PDV vai num campo oculto dentro do formulário.
- Transformei "Precisa de ajuda?" num acordeão com duas caixas: "Esqueci minha senha" e "Cadastrar operador de PDV".
- Dividi a recuperação de senha em dois passos: "1. Peça o código" e "2. Use o código".
- Encurtei o texto do cadastro de operador.
- Os botões da ajuda ficaram brancos, com texto escuro e largura natural.
- Os painéis "Você já está conectado" e "Este PDV já está aberto" usam o mesmo formato.
- Removi o import não utilizado de `RecoverPassword` em `main.jsx`.

### Testes executados

- Testes do frontend: 9 aprovados.
- Build Vite: aprovado.
- Teste visual no tema claro: cartão centrado, campos legíveis e troca de PDV.
- Teste visual no tema azul: texto digitado escuro sobre campo branco, rótulos claros e botão teal.
- Teste visual da ajuda: caixas compactas, dois passos na senha e botões brancos.
- Medição das cores no tema claro: título `#102b4a`, rótulos `#55687b`, texto do campo `#16283c` e cartão `#ffffff`.

### Erros encontrados e soluções

O navegador mostrou o pacote antigo depois do build. Usei um parâmetro na URL para forçar a leitura do novo pacote.

O primeiro cartão de ajuda tinha os botões com largura total e fundo azul-claro. Ajustei a largura e usei fundo branco com texto escuro.

### Riscos

A regra global de cor dos campos parte do princípio de que todos os campos têm fundo branco. Se um campo futuro tiver fundo escuro, precisa de uma regra própria.

O Render não foi verificado nesta etapa, conforme o pedido.

## 2026-12-14 — Tela de vendas: carregamento e ações mais claras

### Pedido

Melhorar a tela de vendas. O login ficava muito tempo em "Carregando informações do caixa…". Depois, a tela mostrava nomes e caixas grandes. A tela principal também estava confusa. Os botões devem ficar alinhados, uniformes e elegantes.

### Diagnóstico

Depois do login, `refresh()` fazia três chamadas ao servidor em sequência: status, produtos e contexto do caixa. A tela ficava à espera de todas as respostas. Durante esse tempo, o `CashGate` mostrava apenas uma mensagem simples.

A tela de abertura usava um cartão grande, com muitos títulos e ações misturadas. A tela Início usava cartões de ação altos e uma lista de botões com larguras diferentes.

### Ações executadas

- Alterei `frontend/src/main.jsx` para carregar status, produtos e contexto do caixa em paralelo com `Promise.all`.
- Mantive a atualização de cada estado depois de todas as consultas necessárias.
- Reorganizei o `CashGate` em `frontend/src/cash.jsx`.
- Separei a marca, o botão de tamanho de texto, a saudação e o estado do caixa.
- Troquei a mensagem longa por um estado curto: "A preparar o caixa".
- Acrescentei indicação visual para caixa aberto, caixa fechado e carregamento.
- Mantive as instruções para conferir o caixa, abrir o caixa, trocar operador e consultar livros.
- Alinhei as ações inferiores e dei a todos os botões o mesmo tratamento visual.
- Reduzi o tamanho dos títulos e das caixas de estado.
- Ajustei `frontend/src/design-system.css` para a tela de abertura, a animação de carregamento e a versão móvel.
- Ajustei a tela Início: ações principais em grelha uniforme de quatro colunas, duas colunas em ecrãs médios e uma coluna em telemóveis.
- Ajustei "Outras tarefas" para uma grelha uniforme, em vez de botões com larguras dependentes do texto.
- Mantive a identidade FEPI e as cores já usadas no projeto.

### Testes executados

- Testes do frontend: 9 aprovados.
- Build Vite: aprovado; 294 módulos transformados.
- `git diff --check`: aprovado.
- Validação estática dos blocos alterados: concluída.
- Não foram alterados o backend, o Neon ou dados reais.

### Erros encontrados e soluções

A validação inicial com `node --check` falhou porque o Node não valida diretamente ficheiros `.jsx` como módulos JavaScript. O erro não era do código da aplicação. Usei o build Vite, que analisa o JSX com o compilador correto, e o build passou.

### Riscos

O carregamento paralelo reduz a espera, mas a tela continua dependente da resposta do endpoint mais lento. Se um dos pedidos falhar, a operação continua a usar o tratamento de erro global já existente.

A grelha de quatro colunas depende do espaço disponível. As regras responsivas reduzem para duas colunas e depois para uma coluna.

O Render não foi iniciado nem verificado nesta etapa, conforme o pedido de trabalhar localmente e publicar sem aguardar o deploy.

## 2026-12-14 — Caixa: abertura independente entre plantões e densidade visual menor

### Pedido

Reduzir os textos, as caixas e os elementos visuais. Corrigir a abertura do caixa entre plantões. O operador seguinte pode encontrar zero, mais ou menos dinheiro. O valor do último fechamento não deve ser usado como valor obrigatório para a nova abertura.

### Diagnóstico

`backend/pdv/cash.py` usava o último fechamento do terminal como `opening_reference`. A abertura comparava o valor contado com esse fechamento e exigia justificativa quando os valores eram diferentes.

A tela também passava `context.previous.counted` para o formulário de abertura. Assim, mostrava o fechamento anterior como se fosse o valor esperado do novo plantão.

A folha visual tinha uma densidade alta: raiz de 18 px, títulos grandes, cartões com raio de 22 px, botões com 50 px ou mais e campos com 52 px ou mais.

### Ações executadas

- Removi a comparação obrigatória entre o novo valor contado e o último fechamento.
- Mantive `previous_id` para histórico e rastreabilidade.
- Passei `opening_reference` como nulo na nova abertura.
- Mantive o fechamento anterior visível apenas com a indicação "informativo".
- Acrescentei a mensagem: "Este valor não define a abertura atual. Conte o dinheiro presente neste plantão."
- Ajustei o auditor para não marcar a ligação histórica como referência inconsistente quando `opening_reference` é nulo.
- Atualizei o teste de troca de plantão para abrir com R$ 140,00 depois de um fechamento anterior de R$ 149,00, sem justificativa obrigatória.
- Reduzi a densidade visual da aplicação em `frontend/src/design-system.css`.
- Reduzi títulos, cartões, botões, campos, grelhas, listas, indicadores e espaçamentos.
- Mantive regras responsivas para ecrãs médios e telemóveis.

### Resultado funcional

- Cada plantão começa com o dinheiro contado no momento da abertura.
- O operador pode abrir com zero, com mais ou com menos dinheiro que o plantão anterior.
- A diferença do plantão anterior continua registada no fechamento e na auditoria.
- O último fechamento continua disponível no histórico, mas não bloqueia a abertura seguinte.
- A conferência depois de voltar ao mesmo caixa continua a usar o valor esperado do caixa atualmente aberto.

### Testes executados

- Suíte completa do backend: 96 aprovados, 2 ignorados.
- Teste específico de troca de plantão: aprovado.
- Testes do frontend: 9 aprovados.
- Build Vite: aprovado; 294 módulos transformados.
- `git diff --check`: aprovado.
- Compilação Python de `cash.py`: aprovada.

### Erros encontrados e soluções

O primeiro teste após a alteração ainda encontrou uma ocorrência de auditoria antiga. A causa era o auditor comparar `previous_id` com `opening_reference` mesmo quando a referência estava nula. A condição passou a verificar a ligação apenas quando existe uma referência de abertura.

Depois, o teste ainda esperava duas ocorrências de auditoria automática. A expectativa foi atualizada para uma ocorrência: a diferença real do fechamento anterior.

### Riscos

A abertura deixa de exigir igualdade com o fechamento anterior. A responsabilidade passa a ser a contagem física e a justificativa de qualquer diferença observada no fechamento do próprio plantão.

O valor anterior continua no histórico. Ele não é usado como saldo inicial automático.

O Render não foi iniciado nem verificado nesta etapa. Nenhum dado do Neon foi alterado.

## 2026-12-14 — Diagnóstico do erro 422 na abertura do caixa

### Pedido e erro observado

Depois da correção da troca de plantão, a abertura do caixa continuou a devolver HTTP 422. O valor informado não alterava o resultado. O ecrã não avançava.

### Diagnóstico

A versão atual de `backend/pdv/cash.py` não compara mais a abertura com o último fechamento. O teste de troca de plantão abre um novo caixa com valor diferente, sem justificativa, e passa.

O erro observado indica que o processo Uvicorn usado pelo ecrã ainda carregava a versão antiga do módulo. A versão antiga exigia justificativa quando o valor de abertura era diferente do último fechamento. Uvicorn sem `--reload` não lê alterações no módulo enquanto o processo continua ativo.

O código atual só deve devolver 422 na abertura por validação do corpo, por exemplo valor ausente, valor acima do limite ou formato inválido. A regra antiga de diferença entre plantões foi removida.

### Ações executadas

- Confirmei a regra atual no backend.
- Confirmei o teste de troca de plantão com abertura diferente do fechamento anterior.
- Executei a suíte completa do backend: 96 aprovados, 2 ignorados.
- Mantive o valor anterior apenas como histórico.
- Registei que o processo local deve ser reiniciado para carregar o código atual.

### Solução operacional

Parar o processo Uvicorn antigo e iniciar o backend novamente. Depois, atualizar a página do PDV sem usar o pacote antigo do navegador. Não é necessário alterar o Neon.

### Risco pendente

O corpo da resposta 422 do processo antigo não ficou no log apresentado. Se o erro continuar depois do reinício, é necessário guardar a resposta JSON de `POST /api/cash/open`, pois ela identifica se a causa é validação do valor ou outra regra do servidor.

## 2026-12-14 — Dashboard reformulado e entrada direta no modo administração

### Pedido

Depois de abrir o caixa, o botão "Somente administração" deve levar ao dashboard, e não diretamente aos relatórios. O dashboard deve ser reformulado. Todos os botões devem seguir o padrão compacto, alinhado e uniforme usado nas telas anteriores.

### Diagnóstico

O callback de administração em `main.jsx` escolhia a primeira tela disponível entre relatórios, usuários e catálogo. Quando o operador tinha permissão de relatórios, entrava diretamente em "Relatórios".

O dashboard anterior misturava a saudação, o caixa e as ações numa sequência simples. As tarefas principais e as tarefas de gestão tinham tratamentos diferentes. A leitura visual podia ficar confusa para operadores com pouca experiência.

### Ações executadas

- Alterei o botão "Somente administração" para ativar o modo de gestão e abrir `page='inicio'`.
- Reescrevi `frontend/src/home.jsx` como um dashboard com grupos claros.
- Criei o cabeçalho "Painel principal" com operador, terminal e indicador de modo.
- Separei "Acesso rápido" de "Gestão e apoio".
- Mantive as ações de venda, consulta, caixa e clientes no grupo principal quando estão disponíveis.
- Mantive relatórios, consignações, mensalidades, catálogo, equipa, exportações, custos e serviços no grupo secundário.
- No modo administração, mostrei as consultas disponíveis sem ações de venda ou caixa.
- Mantive o cartão de situação do caixa apenas no modo operacional.
- Troquei textos longos por descrições curtas.
- Dei aos botões a mesma altura, largura de grelha, espaçamento, tipografia e raio.
- Mantive a adaptação para quatro colunas, duas colunas e uma coluna.
- Mantive o botão "Voltar ao caixa" no modo administração.

### Testes executados

- Build Vite: aprovado; 294 módulos transformados.
- Testes do frontend: 9 aprovados.
- `git diff --check`: aprovado.
- Nenhum dado do Neon foi alterado.

### Riscos

O dashboard mostra apenas as tarefas permitidas pelo perfil atual. Um operador sem determinada permissão não vê o botão correspondente.

O Render não foi iniciado nem verificado nesta etapa.

## 2026-12-14 — Catálogo organizado e produtos importados visíveis

### Pedido

Organizar a tela Catálogo. Separar cada tarefa. Mostrar uma descrição pequena para cada área. Mostrar também a lista de produtos, porque houve uma importação e os produtos não estavam a aparecer.

### Diagnóstico

A página juntava o acervo inicial, a atualização completa do MarketUP, a importação flexível e o catálogo local sem uma sequência visual clara.

A lista local usava `useProductFilters`. Quando não havia pesquisa nem filtro, `queryProducts` devolvia uma lista vazia. Por isso, os produtos importados só apareciam depois de uma pesquisa ou de um filtro.

### Ações executadas

- Criei um cabeçalho de catálogo com o fluxo em três passos:
  1. Atualizar MarketUP.
  2. Importar planilha.
  3. Consultar produtos.
- Separei visualmente o acervo inicial.
- Separei a atualização completa com os três XLSX do mesmo lote.
- Separei a importação flexível com mapeamento de colunas.
- Separei a consulta local dos produtos do PDV.
- Acrescentei pequenas descrições para cada área.
- Alterei o catálogo local para mostrar todos os produtos quando não existe pesquisa ou filtro.
- Mantive pesquisa, filtros por editora, categoria e disponibilidade.
- Mostrei a contagem de produtos carregados quando a lista está sem filtro.
- Adicionei uma área com rolagem para listas grandes.
- Mantive o layout responsivo e os botões no padrão compacto do dashboard.

### Resultado

Depois de uma importação bem-sucedida, os produtos são atualizados pelo `refresh()` e aparecem automaticamente na lista local. O utilizador não precisa de pesquisar para confirmar que a importação foi carregada.

### Testes executados

- Build Vite: aprovado; 294 módulos transformados.
- Testes do frontend: 9 aprovados.
- `git diff --check`: aprovado.
- Nenhum dado do Neon foi alterado.

### Riscos

A lista inicial pode ser grande. Por isso, a tabela tem altura máxima e rolagem. A pesquisa e os filtros continuam disponíveis.

O Render não foi iniciado nem verificado nesta etapa.

## 2026-12-14 — Submenus de Catálogo separados por função

### Pedido

Criar submenus no menu Catálogo. O submenu Produtos deve mostrar livros e todos os produtos cadastrados ou importados. O submenu Importações deve conter apenas as opções de importação. O submenu Exportações deve conter apenas as exportações. Cada área deve ser dividida, explicada e seguir o design das telas anteriores.

### Diagnóstico

O catálogo tinha uma única rota. A mesma página misturava consulta de produtos, atualização do MarketUP, importação flexível e exportações em outros pontos do menu.

### Ações executadas

- Criei três rotas no menu:
  - `catalogo-produtos` — Produtos.
  - `catalogo-importacoes` — Importações.
  - `catalogo-exportacoes` — Exportações.
- Criei um grupo visual "CATÁLOGO" na barra lateral.
- Coloquei os três itens como submenus alinhados e com estado ativo.
- Usei o ícone de catálogo em Produtos e Importações.
- Usei o ícone de exportação em Exportações.
- Removi o item antigo "Catálogo" único.
- Removi o item separado "Exportações" da lista principal.
- Atualizei o dashboard para abrir as novas rotas.
- A rota Produtos mostra apenas a lista e o cadastro local.
- A rota Importações mostra o acervo inicial, a atualização completa do MarketUP e a importação flexível.
- A rota Exportações mostra apenas o componente de exportação.
- Acrescentei descrições curtas em cada submenu.
- Mantive a densidade visual, as grelhas e os botões do padrão anterior.

### Erros encontrados e soluções

A primeira validação encontrou espaços no fim de duas linhas novas. Removi os espaços e o `git diff --check` passou.

### Testes executados

- Build Vite: aprovado; 294 módulos transformados.
- Testes do frontend: 9 aprovados.
- `git diff --check`: aprovado.
- Nenhum dado do Neon foi alterado.

### Riscos

O submenu Exportações exige a permissão de relatórios. O utilizador só vê os submenus autorizados pelo seu perfil.

O Render não foi iniciado nem verificado nesta etapa.

## 2026-12-14 — Atualização de produtos, histórico, menu recolhível e paginação

### Pedido

Após a importação inicial, as próximas cargas devem apenas atualizar produtos existentes. A correspondência deve usar o código do produto. A carga não deve cadastrar códigos novos. Cada produto deve guardar o histórico de movimentação e atualização. A lista deve permitir editar, desativar e excluir. O menu Catálogo deve seguir ordem alfabética nos submenus. O grupo não deve ficar aberto de forma fixa. Também foi solicitado confirmar a proteção da lista contra sobrecarga e lentidão.

### Diagnóstico

A importação por arquivo usava `ON CONFLICT` e aceitava novos códigos em cargas seguintes. O lote completo do MarketUP também aceitava códigos novos. O histórico de estoque já existia em `stock_movements`, mas não havia um histórico específico para alterações dos campos do produto. A lista tinha apenas uma altura máxima com rolagem. Não havia paginação da tabela. O grupo Catálogo ficava sempre aberto.

### Ações executadas

- A primeira carga continua a criar os produtos recebidos.
- Depois de existir uma carga de catálogo, a importação MarketUP valida todos os códigos antes de gravar.
- Se existir código novo, toda a carga é bloqueada. Nenhum produto é gravado parcialmente.
- Os produtos existentes são atualizados pelo código.
- A atualização altera os campos recebidos, incluindo nome, código de barras, preço, estoque e origem, quando aplicável.
- Apliquei a mesma regra ao lote completo de três arquivos do MarketUP.
- Criei a tabela imutável `product_history`.
- Registei no histórico:
  - criação manual;
  - atualização manual;
  - criação por importação;
  - atualização por importação;
  - ativação;
  - desativação;
  - exclusão lógica;
  - movimentos de estoque já existentes.
- Criei a opção Editar na lista.
- Criei a opção Desativar e Reativar.
- Criei a opção Excluir.
- A exclusão é lógica. O produto deixa de aparecer na lista, mas os movimentos e o histórico permanecem.
- Criei a consulta de Histórico por produto.
- O menu Catálogo passou a ter um botão recolhível.
- Os submenus ficaram em ordem alfabética:
  - Exportações;
  - Importações;
  - Produtos.
- O grupo abre apenas quando o utilizador clica.
- A lista renderiza no máximo 50 produtos por página.
- Mantive pesquisa, filtros e rolagem da tabela.
- Acrescentei botões Anterior e Seguinte.

### Erros e soluções

A primeira execução da suíte backend não encontrou o módulo `pdv` porque o caminho do pacote não estava definido. Repeti os testes com `PYTHONPATH=backend`. A suíte passou.

Durante a alteração da função de listagem, duas tentativas de substituição automática falharam por aspas triplas no script de edição. O código do projeto não foi alterado por essas tentativas. A função foi depois substituída com segurança por linhas delimitadas e passou na compilação.

### Testes executados

- Backend completo: 96 aprovados, 2 ignorados.
- Frontend: 9 aprovados.
- Build Vite: aprovado; 294 módulos transformados.
- `git diff --check`: aprovado.
- Nenhum dado do Neon foi alterado.
- O Render não foi iniciado nem verificado.

### Riscos e limites

A lista ainda carrega os produtos que o PDV precisa para venda e consulta. A tabela do catálogo limita a renderização a 50 linhas por página, o que evita uma tabela extensa no DOM. Uma paginação no endpoint poderá reduzir também o tráfego de rede numa etapa futura, se o volume real justificar.

A exclusão é lógica para preservar vendas, movimentos de estoque e auditoria. Não existe exclusão física de dados históricos.

## 2026-12-14 — Reformulação completa do módulo Catálogo

### Pedido

Reformular todo o módulo Catálogo com visão profissional de programação, biblioteconomia e cadastro de produtos. O módulo deve conter os campos necessários para produtos de livraria. Os menus devem seguir a ordem de prioridades. A operação deve ser intuitiva, elegante e simples para voluntários.

### Diagnóstico

O cadastro anterior tinha apenas SKU, ISBN ou código de barras, título, preço, estoque e custo opcional. Faltavam campos bibliográficos e campos de gestão. A tela misturava cadastro, lista, histórico e importação sem uma ficha estruturada. A importação também não oferecia mapeamento para os campos bibliográficos.

### Ações executadas

- Reestruturei a ficha do produto em três blocos de prioridade:
  - Identificação.
  - Ficha bibliográfica.
  - Venda e estoque.
- Adicionei os campos:
  - código do produto / SKU;
  - ISBN / código de barras;
  - título;
  - subtítulo;
  - autor ou autora;
  - editora;
  - edição;
  - ano de publicação;
  - idioma;
  - formato e encadernação;
  - número de páginas;
  - categoria ou área;
  - palavras-chave;
  - sinopse ou descrição;
  - preço de venda;
  - custo unitário;
  - estoque inicial;
  - estoque mínimo;
  - fornecedor;
  - localização física.
- Mantive o estoque como movimento. A edição do cadastro não altera o saldo sem um movimento registado.
- Mantive o código como identificador estável.
- A importação continua a atualizar produtos pelo código.
- As importações posteriores continuam a bloquear códigos novos.
- Acrescentei o mapeamento opcional dos novos campos na importação CSV/XLSX.
- Mantive a primeira importação apta a criar os produtos iniciais.
- Mantive o histórico de alterações, importações, vendas, estoque, ativação, desativação e exclusão lógica.
- Mantive a paginação visual de 50 produtos por página.
- Mantive as ações Editar, Desativar, Reativar, Excluir e Histórico.
- Organizei a tela com uma ação principal clara: Novo produto.
- Separei a lista da ficha de cadastro.
- Melhorei a tabela para mostrar obra, ficha, venda, estoque e ações.
- Usei textarea para a sinopse.
- Organizei o menu Catálogo pela prioridade de operação:
  - Produtos;
  - Importações;
  - Exportações.
- Mantive o grupo recolhível.
- Preservei a identidade visual FEPI e Livraria Ramiro Gama.

### Decisões de cadastro

O SKU é o identificador estável do ERP. O título, ISBN, autor, editora e demais dados bibliográficos podem ser atualizados. O estoque inicial só aparece no novo cadastro. Alterações futuras de saldo devem passar por importação ou movimento de estoque.

A exclusão continua lógica. O produto sai da lista operacional, mas o histórico permanece para proteger vendas, auditoria e conferência.

### Erros e soluções

A primeira tentativa de atualizar o mapeamento visual da importação encontrou uma âncora diferente da linha real do JSX. A linha foi localizada e atualizada sem alterar o restante do componente.

A primeira execução da migração apresentou aspas incompatíveis no valor padrão do idioma. A definição foi corrigida e passou na compilação Python.

### Testes executados

- Backend completo: 96 aprovados, 2 ignorados.
- Frontend: 9 aprovados.
- Build Vite: aprovado; 294 módulos transformados.
- `git diff --check`: aprovado.
- Nenhum dado do Neon foi alterado.
- O Render não foi iniciado nem verificado.

### Riscos

Os campos novos são opcionais, para não bloquear ficheiros antigos do MarketUP. A qualidade do cadastro depende da qualidade dos dados recebidos no ERP.

A lista ainda carrega os produtos que o PDV precisa para venda. A tabela renderiza no máximo 50 linhas por página. Se o catálogo crescer muito, a próxima melhoria recomendada é paginação também no endpoint da API.
