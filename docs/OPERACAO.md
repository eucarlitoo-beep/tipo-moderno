# Operação e produção

## Banco e backups

- Use uma instância MongoDB de produção com autenticação, TLS e rede restrita ao backend.
- Ative backups automatizados/PITR no provedor e teste uma restauração em ambiente isolado antes de depender dela.
- Guarde `MONGO_URL`, `DB_NAME` e as demais chaves no gerenciador de segredos do host; não copie `.env` para o Git.
- A API cria índices ao iniciar. Monitore os logs de `ensure_indexes`; índices únicos de chamados são bloqueadores de inicialização quando há duplicatas.

## Anexos

- Sem `S3_BUCKET`, os arquivos continuam no MongoDB, adequado para desenvolvimento e baixo volume.
- Para produção ou volume crescente, configure `S3_BUCKET`, `S3_REGION` e, se necessário, `S3_ENDPOINT_URL`. Use IAM role sempre que disponível; evite credenciais estáticas.
- Restrinja o bucket para acesso privado pelo backend, habilite criptografia e versionamento conforme sua política, e defina uma regra de retenção compatível com as necessidades da organização.
- Novos uploads passam a ser gravados no bucket; arquivos já salvos no MongoDB continuam legíveis. Inclua o bucket nos backups e testes de restauração. Não apague os dados antigos do Mongo até validar a recuperação do bucket.

## Disponibilidade e escala

- Use `/api/health/live` para liveness e `/api/health/ready` para readiness. O segundo responde 503 se o MongoDB não responder ao ping.
- Sem `REDIS_URL`, rode uma única instância/worker: presença, chamadas, fan-out WebSocket e rate limit usam estado local.
- Para múltiplas instâncias, configure Redis acessível por todas elas e um serviço TURN para chamadas em redes restritivas.
- Configure logs centralizados, alertas para erros 5xx/latência e monitore saturação de MongoDB, Redis e armazenamento.

## Segurança e dados

- Rotacione credenciais que tenham aparecido no histórico do Git; remover o arquivo atual não invalida segredos já publicados.
- Defina procedimento de retenção e exclusão para mensagens, chamados, anexos, histórico de IA, tokens OAuth e notificações push.
- Antes de habilitar um novo provedor, use escopos mínimos, callback HTTPS, chaves rotacionáveis e revisão dos dados armazenados.
- Rode `python check_config.py` no ambiente do backend antes do deploy. A checagem não substitui uma validação manual do painel Clerk, do acesso à rede MongoDB ou das permissões IAM do bucket.
