# Nexus

Workspace colaborativo com autenticação Clerk, chat em tempo real, canais, mensagens diretas, notícias, chamados de TI, versículo do dia e recursos de IA.

## Tecnologias

- Frontend: React 19, TypeScript, Vite, Tailwind CSS e TanStack Query.
- Backend: FastAPI, Python assíncrono e MongoDB.
- Atualizações em tempo real: WebSocket.
- Autenticação: Clerk.
- Testes: pytest no backend e Playwright preparado para E2E.

## Estrutura

- backend/server.py monta a API com prefixo /api.
- backend/routers/ contém as rotas de chat, notícias, chamados, GIFs, versículos, IA e WebSocket.
- backend/models/ contém os modelos Pydantic.
- frontend/src/pages/ e frontend/src/components/views/ contêm as telas.
- frontend/src/lib/api.ts contém o cliente HTTP tipado.
- tests/ contém a configuração Playwright.

## Configuração local

Crie backend/.env e não versione esse arquivo. Defina:

- MONGO_URL: URL do MongoDB.
- DB_NAME: nome do banco.
- CORS_ORIGINS: origens permitidas, separadas por vírgulas.
- CLERK_PUBLISHABLE_KEY e CLERK_SECRET_KEY: chaves do Clerk.
- EMERGENT_LLM_KEY: chave usada pelos recursos de IA e tradução de notícias.
- GIPHY_API_KEY: chave opcional para busca de GIFs.
- APP_TZ: fuso horário padrão, opcional.
- TICKET_ADMIN_USER_IDS: IDs Clerk separados por vírgula com permissão para gerenciar chamados e categorias.

Sem TICKET_ADMIN_USER_IDS, as rotas de alteração de chamados e criação de categorias retornam 403.

## Executar em desenvolvimento

Instale e inicie o backend em um terminal:

    cd backend
    python -m venv .venv
    .venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    uvicorn server:app --host 0.0.0.0 --port 8001 --reload

Inicie o frontend em outro terminal:

    cd frontend
    yarn install
    yarn dev

O Vite usa a porta 3000 e encaminha chamadas /api para o backend na porta 8001. O MongoDB deve estar disponível pela URL definida em MONGO_URL.

## Verificações

No frontend, a partir da pasta frontend:

    yarn typecheck
    yarn lint
    yarn build

No backend, a partir da pasta backend:

    pytest

O workflow em .github/workflows/ci.yml executa os testes unitários do backend, typecheck, lint e build do frontend. Ainda faltam testes de endpoints e specs E2E. O frontend também não possui yarn.lock; gere e versione o lockfile para tornar a instalação da CI reproduzível.

## Pendências de produto registradas

- Traduzir as telas de login e cadastro do Clerk para português.
- Adicionar leitura em voz alta às notícias.
- Permitir salvar notícias para ler depois.
- Enviar imagens de versículos diretamente para um canal.

## Segurança operacional

O histórico público do repositório contém credenciais de uma conta de teste. Troque ou desative essa conta no provedor de autenticação. Remover credenciais de arquivos atuais não remove os valores do histórico Git; faça a rotação antes de qualquer limpeza do histórico.
