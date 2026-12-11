# Nexus

Workspace colaborativo com autenticação Clerk, chat em tempo real, canais, mensagens diretas, notícias, chamados de TI, versículo do dia, recursos de IA, emoji no perfil e tipografia personalizável.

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

Copie `backend/.env.example` para `backend/.env` e substitua pelos valores reais. Não versione o arquivo `.env`. Defina:

- MONGO_URL: URL do MongoDB.
- DB_NAME: nome do banco.
- CORS_ORIGINS: origens permitidas, separadas por vírgulas.
- CLERK_PUBLISHABLE_KEY e CLERK_SECRET_KEY: chaves do Clerk.
- CLERK_JWT_ISSUER: emissor esperado dos tokens Clerk, opcional; por padrão, é derivado da Publishable Key.
- EMERGENT_LLM_KEY: chave usada pelos recursos de IA e tradução de notícias.
- GIPHY_API_KEY: chave opcional para busca de GIFs.
- APP_TZ: fuso horário padrão, opcional.
- ADMIN_USER_IDS: IDs de usuário do Clerk separados por vírgula com papel de administrador do workspace.
- REDIS_URL: opcional; habilita fan-out WebSocket entre workers, estado de chamadas e limite de requisições compartilhado. Sem Redis, execute um worker.
- TURN_URLS, TURN_USERNAME e TURN_CREDENTIAL: opcionais; dados do serviço TURN para chamadas em redes restritivas.
- VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY_PATH e VAPID_SUBJECT: chaves e contato para Web Push. Gere o par com `python -m pip install pywebpush` e `vapid --gen --applicationServerKey`; configure a chave privada fora do Git e a chave pública no servidor.
- GITHUB_WEBHOOK_SECRET e GITHUB_WEBHOOK_CHANNEL: webhook opcional do GitHub para avisar sobre PRs.
- GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI, GOOGLE_TOKEN_ENCRYPTION_KEY e FRONTEND_URL: OAuth opcional para Drive e Agenda.

`CORS_ORIGINS` deve conter apenas as origens reais do frontend, separadas por vírgula (por exemplo, `http://localhost:3000,https://app.exemplo.com`). Em produção (`pk_live_`), essa variável é obrigatória; o backend rejeita origens curinga. Tokens de sessão são verificados contra o emissor derivado da Publishable Key do Clerk e, quando contêm `azp`, contra essa lista de origens. Configure `CLERK_JWT_ISSUER` somente se precisar sobrescrever o emissor.

Defina o seu ID Clerk em `ADMIN_USER_IDS` no `backend/.env` e também nas variáveis do ambiente de produção. Sem configuração, ninguém recebe privilégios administrativos (fail-closed). O ID é exibido no Clerk Dashboard em Users; ele não é o e-mail. Administradores podem criar canais, fixar mensagens, gerenciar chamados/categorias, ver estatísticas e chamados de todos, acessar canais privados e DMs e gerenciar papéis pela interface. Administradores definidos em `ADMIN_USER_IDS` não podem ser rebaixados pela interface. Usuários comuns podem colaborar, mas só veem conversas privadas das quais participam e chamados que abriram ou foram atribuídos.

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

O workflow em `.github/workflows/ci.yml` executa testes unitários de permissões, autenticação e validação de uploads, além de typecheck, lint e build do frontend. A instalação do frontend usa `yarn.lock` com `--frozen-lockfile` para manter as versões reproduzíveis. Ainda faltam testes de endpoints com banco isolado e specs E2E.

## Recursos implementados

- Itens salvos e tarefas com prazo, conclusão e lembrete persistente de vencimento.
- Atividade, notificações por canal, chamados gerados por mensagem/reação e integração com GitHub.
- Integração opcional com Google Drive e Agenda.
- Chamadas de áudio/vídeo, emoji no nome e tipografia por usuário.
- Autenticação Clerk em português, leitura de notícias em voz alta e notícias salvas para depois.
- Envio da imagem do versículo ao canal, anexos e comentários em chamados e notificações do navegador.
- Administração para gerenciar papéis, suspender/restaurar membros com trilha de auditoria, canvas por canal e paginação de mensagens e threads.
- Tickets WebSocket de uso único e curta duração, com TURN configurável para chamadas.
- Push notifications criptografadas para atividades enquanto o usuário estiver offline, mediante consentimento e configuração de chaves VAPID.

## Próximas melhorias

- Ampliar os testes de integração com banco isolado e os fluxos E2E além da tela pública.
- Configurar TURN, Redis e VAPID no ambiente de produção para ativar chamadas resilientes, fan-out compartilhado e push offline; sem Redis, mantenha uma única instância/worker.
- Rotacionar credenciais da conta de teste que aparecem no histórico público do Git.

## Segurança operacional

O histórico público do repositório contém credenciais de uma conta de teste. Troque ou desative essa conta no provedor de autenticação. Remover credenciais de arquivos atuais não remove os valores do histórico Git; faça a rotação antes de qualquer limpeza do histórico.
