# Aviso ao dono (GitHub Actions + Telegram)

Regras: `docs/CONTRATO.md`, seção "Aviso ao dono". Aqui, só o que é cada arquivo e como ligar.

| Arquivo | O que é |
| --- | --- |
| `aviso.py` | O script que o Actions roda a cada evento da conta dos agentes: decide em código se o trabalho passou a depender do dono, marca-o como responsável e manda a mensagem no Telegram. Só biblioteca padrão. |
| `workflows/agent-core-aviso.yml` | O workflow que roda o script. Só dispara para ações da conta dos agentes. |
| `testes/` | Testes sem rede, sem token e sem o Telegram de verdade. |

O gerador do Claude Code copia o workflow para `.github/workflows/` e o script para `.github/agent-core/` quando o
`config.md` traz `aviso-dono: sim`. Não depende do despachante.

## Ligar

O que sai do GitHub: a mensagem leva ao Telegram, serviço de fora do Brasil e sem criptografia ponta a ponta nas
mensagens de bot, o nome do repositório, o que falta do dono, o número do item, o motivo do bloqueio e o link; o
título e até cinco linhas do "Sua vez" só quando foram escritos pela conta dos agentes ou pelo dono. As mensagens
ficam no histórico do seu Telegram. Ao criar o bot você aceita os termos da plataforma de bots do Telegram; o bot só
escreve para o seu próprio chat.

1. No Telegram, abrir uma conversa com o `@BotFather`, mandar `/newbot`, escolher um nome e um usuário terminado em
   `bot`. Ele responde com o token do bot. Depois, abrir o bot novo e mandar qualquer mensagem a ele.
2. Na sua máquina, com o `gh` autenticado, de dentro do agent-core:

   ```
   python3 adaptadores/avisos/configurar.py ~/caminho/do/projeto [outro/projeto ...] [--repo dono/repo]
   ```

   O script pede o token em entrada oculta, acha o seu chat, grava `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` nos
   segredos do Actions de cada repositório, põe `aviso-dono: sim` no `config.md` de cada pasta, roda o gerador e manda
   uma mensagem de teste. Pasta sem `config.md` (como o próprio agent-core) só recebe os segredos; `--repo` grava os
   segredos num repositório sem pasta local. Ele não grava o token em arquivo, não o imprime e não faz commit.
3. Em cada projeto, fazer o commit e o PR com os arquivos gerados (toca `.github/` e o `config.md`, tópico `governanca-dos-agentes`: só o dono mescla).
4. Repositório público: em Settings → Actions → Policies, criar uma política ativa com alvo em
   `.github/workflows/agent-core-aviso.yml` e ligar "Restrict events". A lista "Allowed events" vem com todos os
   eventos: manter nela o `pull_request_target`, o `issues` e o `issue_comment`. Sem a política, o GitHub
   barra o workflow nos PRs ("startup failure") e o PR aberto pela conta dos agentes não avisa. Vale também para o
   próprio agent-core, que é público.
5. No app do GitHub no celular: Configurações → Notificações → ligar o push para "Participando" (é como chega a
   marcação como responsável).

O aviso só reage ao que a conta dos agentes faz: o repositório precisa da variável `AGENT_CORE_CONTA_AGENTES` (já
existe com o despachante). O script avisa quando ela falta.

| Arquivo extra | O que é |
| --- | --- |
| `configurar.py` | O script acima, roda na máquina do dono. Só biblioteca padrão e o `gh`. |

## Primeiro teste real

- Marcar uma sub-issue de teste como `agente:bloqueada` pela conta dos agentes, com um comentário `Motivo: 3`: o dono
  vira responsável e a mensagem chega com o motivo e o link.
- O log do job diz o que foi feito ("dono marcado", "aviso enviado ao Telegram" ou "só a marcação no GitHub"), sem
  mostrar o token.

Testes: `python3 -m unittest discover -s adaptadores/avisos/testes -t adaptadores/avisos/testes`.
