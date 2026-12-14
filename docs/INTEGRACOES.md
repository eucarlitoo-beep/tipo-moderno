# Integrações

## Disponíveis no código

- **Google Drive e Agenda:** OAuth 2.0 por usuário; solicita leitura de arquivos e eventos. Tokens de acesso e atualização são criptografados com Fernet antes de serem salvos no MongoDB. Configure `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `GOOGLE_TOKEN_ENCRYPTION_KEY` e `FRONTEND_URL` no backend. Cadastre no Google Cloud o callback `https://<dominio-do-app>/api/integrations/google/callback` e habilite as APIs Drive e Calendar.
- **GitHub:** webhook assinado para eventos de pull request. Configure `GITHUB_WEBHOOK_SECRET` e `GITHUB_WEBHOOK_CHANNEL` no backend e cadastre `https://<dominio-do-app>/api/integrations/github/webhook` como webhook no repositório. Selecione o evento Pull requests e use o mesmo segredo.

A tela Integrações mostra a configuração real do servidor e não apresenta esses serviços como conectados antes da configuração. As chaves ficam no ambiente do backend, nunca no frontend.

## Próximos conectores

Microsoft 365, OneDrive, Outlook Calendar e outros serviços ainda não têm integração implementada. Para adicionar um conector, seguir o padrão existente: endpoints backend isolados por provedor, OAuth com `state` de uso único e validade curta, escopos mínimos, tokens criptografados por usuário, revogação na desconexão e estado `configured/connected` retornado à interface. Webhooks devem validar assinatura em tempo constante, limitar o tamanho do payload e rejeitar eventos não suportados.

Não existe configuração externa que ative Microsoft 365 hoje; é necessário implementar o fluxo OAuth e os endpoints Microsoft Graph antes de habilitar esse conector.
