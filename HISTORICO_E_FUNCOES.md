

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
