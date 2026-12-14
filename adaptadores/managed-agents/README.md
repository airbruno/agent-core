# Despachante (Claude Managed Agents + GitHub Actions)

Regras: `docs/CONTRATO.md`, seção "Despachante". Aqui, só o que é cada arquivo e como ligar.

| Arquivo | O que é |
| --- | --- |
| `agents/despachante.md` | O agente no Managed Agents: Haiku, sem ferramenta de contêiner, duas ferramentas próprias (`ler_github`, `acionar_agente`) e a tabela no prompt. |
| `environments/despachante.yaml` | O ambiente dele: nuvem, rede fechada. |
| `tabela.py` | A tabela fixa em código: evento → gatilho → candidatos, conferência de cada acionamento e chave de idempotência. Só biblioteca padrão. |
| `despachante.py` | O executor que o Actions roda: classifica o evento, abre a sessão com teto de US$ 0,20, atende as ferramentas, dispara o agente e registra a linha `Execução:`. |
| `workflows/agent-core-despachante.yml` | A campainha: roda o executor a cada evento do fluxo. |
| `workflows/agent-core-agente.yml` | Roda o agente acionado no Claude Code (`anthropics/claude-code-action`), pela conta dos agentes. |
| `testes/` | Testes sem rede, sem chave e sem o SDK. |

O gerador do Claude Code copia os workflows e os dois scripts para o projeto quando o `config.md` traz `despachante: sim`.

## Ligar, uma vez (no agent-core)

1. Entrar no Console: `ant auth login` (ou `ANTHROPIC_API_KEY`). Precisa do `ant` 2.18.0 ou mais novo.
2. Nesta pasta, ver o plano sem criar nada:
   `ant apply --dry-run -v agents/despachante.md environments/despachante.yaml`
3. Com o plano aprovado pelo dono: `ant apply --yes agents/despachante.md environments/despachante.yaml`.
   Isso grava `claude-lock.json` aqui, com os ids do agente e do ambiente; ele entra no repositório por PR.
4. Para mudar o agente depois: editar o arquivo, rodar o passo 2 e, aprovado, o 3. O agente ganha uma versão nova
   e as sessões seguintes já a usam.

## Ligar, em cada projeto

1. Conta dos agentes (ex.: `airbruno-agents`): colaboradora com escrita no repositório do projeto, com um token
   pessoal clássico de escopo `repo`.
2. No `config.md` do projeto: `despachante: sim`. Rodar o gerador e fazer o PR com os arquivos gerados.
3. Em Settings → Secrets and variables → Actions do projeto:
   - segredos: `ANTHROPIC_API_KEY` (a sessão do despachante), `CLAUDE_CODE_OAUTH_TOKEN` (os agentes no Claude Code,
     pela assinatura; gerado com `claude setup-token`) e `AGENT_CORE_BOT_TOKEN` (o token da conta dos agentes);
   - variáveis: `AGENT_CORE_CONTA_AGENTES` (o login da conta), `AGENT_CORE_DESPACHANTE_AGENTE` e
     `AGENT_CORE_DESPACHANTE_AMBIENTE` (os ids do `claude-lock.json`).
4. Proteger a branch principal contra push direto (as regras do contrato continuam valendo).
5. Repositório público: em Settings → Actions → Policies, criar uma política ativa com alvo em
   `.github/workflows/agent-core-despachante.yml` e, com o aviso ligado, `.github/workflows/agent-core-aviso.yml`, e
   ligar "Restrict events". A lista "Allowed events" vem com todos os eventos: manter nela o `pull_request_target`,
   o `issues`, o `issue_comment` e o `check_suite`. Sem a política, o GitHub barra esses workflows nos PRs ("startup failure") e os eventos
   de PR não acionam ninguém. Regra: `docs/CONTRATO.md`, seção "Despachante", "Repositório público".

## Primeiro teste real: o que conferir

- O `claude-code-action` carrega o `.claude/settings.json` do projeto, com os ganchos de bloqueio e de merge.
- O agente acionado lê o próprio arquivo em `.claude/agents/` e publica pela conta dos agentes.
- Cada acionamento aparece na issue mãe como `Execução: <agente> (#N, despachante, chave …)`, e a sessão do
  despachante aparece no Console, em Sessions, com o custo.

Testes: `python3 -m unittest discover -s adaptadores/managed-agents/testes -t adaptadores/managed-agents/testes`.
