# Dados locais

O banco SQLite local não faz parte do repositório. Em desenvolvimento, a aplicação pode criar `data/pdv.sqlite3` ao iniciar. Em produção, use um banco PostgreSQL configurado por variável de ambiente após a migração da camada de persistência.
