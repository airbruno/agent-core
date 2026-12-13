# Aviso ao dono (GitHub Actions + Telegram)

Regras: `docs/CONTRATO.md`, seção "Aviso ao dono". Aqui, só o que é cada arquivo e como ligar.

| Arquivo | O que é |
| --- | --- |
| `aviso.py` | O script que o Actions roda a cada evento da conta dos agentes: decide em código se o trabalho passou a depender do dono, marca-o como responsável e manda a mensagem no Telegram. Só biblioteca padrão. |
| `workflows/agent-core-aviso.yml` | O workflow que roda o script. Só dispara para ações da conta dos agentes. |
| `testes/` | Testes sem rede, sem token e sem o Telegram de verdade. |

O gerador do Claude Code copia o workflow para `.github/workflows/` e o script para `.github/agent-core/` quando o
`config.md` traz `aviso-dono: sim`. Não depende do despachante.

## Ligar, uma vez: o bot do Telegram

1. No Telegram, abrir uma conversa com o `@BotFather`, mandar `/newbot`, escolher um nome e um usuário terminado em
   `bot`. Ele responde com o token do bot. Guardar o token só no gerenciador de senhas.
2. Abrir uma conversa com o bot novo e mandar qualquer mensagem (o bot só fala com quem falou com ele antes).
3. Pegar o chat id: abrir no navegador `https://api.telegram.org/bot<TOKEN>/getUpdates` e copiar o número em
   `"chat":{"id": ...}`. Esse endereço tem o token: não compartilhar nem colar em chat nenhum.
4. No app do GitHub no celular: Configurações → Notificações → ligar o push para "Participando" (é como chega a
   marcação como responsável).

## Ligar, em cada projeto

1. A conta dos agentes e a variável `AGENT_CORE_CONTA_AGENTES` (já existem com o despachante). Sem ela, o aviso não
   faz nada: ele só reage ao que a conta dos agentes faz.
2. Em Settings → Secrets and variables → Actions do projeto, os segredos `TELEGRAM_BOT_TOKEN` (o token do passo 1) e
   `TELEGRAM_CHAT_ID` (o número do passo 3). Sem eles, o aviso só marca o dono no GitHub.
3. No `config.md` do projeto: `aviso-dono: sim`. Rodar o gerador e fazer o PR com os arquivos gerados (alto risco:
   só o dono mescla).

## Primeiro teste real

- Marcar uma sub-issue de teste como `agente:bloqueada` pela conta dos agentes, com um comentário `Motivo: 3`: o dono
  vira responsável e a mensagem chega com o motivo e o link.
- O log do job diz o que foi feito ("dono marcado", "aviso enviado ao Telegram" ou "só a marcação no GitHub"), sem
  mostrar o token.

Testes: `python3 -m unittest discover -s adaptadores/avisos/testes -t adaptadores/avisos/testes`.
