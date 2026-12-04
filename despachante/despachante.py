#!/usr/bin/env python3
"""Despachante do agent-core sobre o Claude Managed Agents (teste).

Dois comandos:

  setup     Cria uma vez o ambiente e o agente no Managed Agents e grava os IDs em
            despachante/ids.json. Rodar de novo atualiza o agente (nova versão).
  despachar Lê o evento do GitHub Actions (GITHUB_EVENT_NAME, GITHUB_EVENT_PATH),
            aplica a tabela fixa de disparo sem modelo e, se uma linha casar, abre
            uma sessão do agente com o repositório do projeto e o vault montados.
            Não espera a sessão terminar: o trabalho segue no Managed Agents.

Credenciais (nunca em arquivo):
  ANTHROPIC_API_KEY          chave da API (ou outro meio que o SDK aceite)
  DESPACHANTE_GITHUB_TOKEN   token fine-grained com Contents, Issues e Pull requests
                             em leitura e escrita no projeto e no knowledge-vault

Configuração por variável:
  DESPACHANTE_PROJETO        dono/nome do repositório do projeto (padrão: o do evento)
  DESPACHANTE_VAULT          dono/nome do vault (padrão: airbruno/knowledge-vault)
  DESPACHANTE_DONOS          logins que valem como dono, separados por vírgula
  DESPACHANTE_ORCAMENTO      teto por sessão em centavos de dólar (padrão: 500 = US$ 5)
"""

import json
import os
import sys
from pathlib import Path

PASTA = Path(__file__).resolve().parent
IDS = PASTA / "ids.json"
MODELO = "claude-opus-5-5"

SISTEMA = """Você é o orquestrador do Contrato Neutro de Agentes (agent-core), acionado pelo despachante.
Fale e escreva em português do Brasil. Ninguém responde perguntas durante a sessão: decida, registre e pare.

O repositório do projeto está montado em /workspace/projeto e o vault em /workspace/vault.
Antes de agir, leia no projeto `.claude/agents/orquestrador.md`, `.claude/commands/feature.md`,
`config.md` e as fichas em `.claude/agents/` dos agentes que for acionar. Faça você mesmo o papel de
cada agente, seguindo a ficha dele, um de cada vez, e registre "Execução: <agente>" na issue mãe.
O vault é a pasta /workspace/vault: crie o link `ln -s /workspace/vault /workspace/projeto/.vault`.

GitHub: use a API REST com curl em https://api.github.com/repos/<dono>/<repo>/...; o token é
injetado pelo proxy, não o procure nem o escreva. Faça push por git nas branches `feature/...` e
`tarefa/...`. Nunca faça merge na main e nunca apague nada.

A ação a executar vem na mensagem. Faça só essa ação e pare."""


def cliente():
    import anthropic
    return anthropic.Anthropic()


def setup():
    c = cliente()
    ids = json.loads(IDS.read_text()) if IDS.exists() else {}
    if "environment_id" not in ids:
        env = c.beta.environments.create(
            name="agent-core-despachante",
            config={
                "type": "cloud",
                "networking": {
                    "type": "limited",
                    "allow_package_managers": True,
                    "allowed_hosts": ["api.github.com", "github.com"],
                },
            },
        )
        ids["environment_id"] = env.id
    ferramentas = [{
        "type": "agent_toolset_20260401",
        # Sem ninguém para aprovar, as ferramentas rodam sem pausa. O limite é o token,
        # restrito ao projeto e ao vault, e o orçamento da sessão.
        "default_config": {"enabled": True, "permission_policy": {"type": "always_allow"}},
        "configs": [
            {"name": "web_fetch", "enabled": False},
            {"name": "web_search", "enabled": False},
        ],
    }]
    if "agent_id" in ids:
        agente = c.beta.agents.update(ids["agent_id"], system=SISTEMA, tools=ferramentas, model=MODELO)
    else:
        agente = c.beta.agents.create(name="agent-core-despachante", model=MODELO,
                                      system=SISTEMA, tools=ferramentas)
    ids["agent_id"], ids["agent_version"] = agente.id, agente.version
    IDS.write_text(json.dumps(ids, indent=2) + "\n")
    print(json.dumps(ids, indent=2))


# Tabela fixa de disparo -------------------------------------------------------


def eh_mae(corpo):
    return "## Sua vez" in (corpo or "") and "## Objetivo" in (corpo or "")


def escolher_acao(nome_evento, evento, donos):
    """Devolve (acao, numero_da_issue) ou (None, motivo). Sem modelo."""
    if nome_evento == "issues" and evento.get("action") == "opened":
        issue = evento["issue"]
        if issue["user"]["login"] in donos and not eh_mae(issue.get("body")):
            return "PLANEJAR", issue["number"]
        return None, "issue aberta por quem não é dono, ou já é issue mãe"
    if nome_evento == "issue_comment" and evento.get("action") == "created":
        issue, comentario = evento["issue"], evento["comment"]
        if ("pull_request" not in issue and eh_mae(issue.get("body"))
                and comentario["user"]["login"] in donos
                and "aprovado" in comentario["body"].lower()):
            return "EXECUTAR", issue["number"]
        return None, "comentário que não é aprovação do dono numa issue mãe"
    if nome_evento == "pull_request" and evento.get("action") == "closed":
        pr = evento["pull_request"]
        if pr.get("merged") and pr["base"]["ref"] == evento["repository"]["default_branch"]:
            return "FECHAR", pr["number"]
        return None, "PR fechado sem merge na branch principal"
    return None, f"evento sem linha na tabela: {nome_evento}"


INSTRUCOES = {
    "PLANEJAR": ("A issue #{n} é um pedido novo do dono. Transforme esta mesma issue na issue mãe, no modelo "
                 ".github/ISSUE_TEMPLATE/feature.md, guardando o pedido em Objetivo. Consulte o vault como o "
                 "bibliotecário de consulta, escreva o plano, revise-o como o revisor de plano e ajuste. Atribua o "
                 "dono, escreva no Sua vez \"comente aprovado para seguir\" e pare, sem criar sub-issues."),
    "EXECUTAR": ("O dono aprovou o plano da issue mãe #{n}. Siga o comando feature e a ficha do orquestrador daqui "
                 "em diante: sub-issues, branch da feature, implementador, revisor (e jurídico ou segurança pelo "
                 "critério), merge dos PRs de tarefa na branch da feature, bibliotecário de registro quando couber "
                 "(PR no vault), PR final para a main sem \"Closes\" da issue mãe, dono atribuído. Pare aí."),
    "FECHAR": ("O PR #{n} foi mesclado na main. Ache a issue mãe que ele entrega (ela pode já estar fechada). "
               "Atualize Sua vez para \"nada pendente de você\" e Estado atual para entregue, feche as sub-issues "
               "abertas, tire a atribuição do dono, comente a devolução final no formato do contrato e feche a "
               "issue mãe, se ainda estiver aberta."),
}


def despachar():
    nome_evento = os.environ["GITHUB_EVENT_NAME"]
    evento = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    donos = {d.strip() for d in os.environ.get("DESPACHANTE_DONOS", "airbruno").split(",") if d.strip()}
    acao, alvo = escolher_acao(nome_evento, evento, donos)
    if not acao:
        print(f"nada a despachar: {alvo}")
        return 0
    ids = json.loads(IDS.read_text())
    projeto = os.environ.get("DESPACHANTE_PROJETO") or evento["repository"]["full_name"]
    vault = os.environ.get("DESPACHANTE_VAULT", "airbruno/knowledge-vault")
    token = os.environ["DESPACHANTE_GITHUB_TOKEN"]
    c = cliente()
    sessao = c.beta.sessions.create(
        agent={"type": "agent", "id": ids["agent_id"], "version": ids["agent_version"]},
        environment_id=ids["environment_id"],
        title=f"{acao} {projeto}#{alvo}",
        budget={"type": "limit", "max_list_cost": {
            "amount": os.environ.get("DESPACHANTE_ORCAMENTO", "500"), "currency": "USD"}},
        resources=[
            {"type": "github_repository", "url": f"https://github.com/{projeto}",
             "mount_path": "/workspace/projeto", "authorization_token": token},
            {"type": "github_repository", "url": f"https://github.com/{vault}",
             "mount_path": "/workspace/vault", "authorization_token": token},
        ],
    )
    texto = f"Ação: {acao}. Repositório: {projeto}. " + INSTRUCOES[acao].format(n=alvo)
    c.beta.sessions.events.send(session_id=sessao.id, events=[
        {"type": "user.message", "content": [{"type": "text", "text": texto}]}])
    print(f"{acao} {projeto}#{alvo}: sessão {sessao.id}")
    print(f"Acompanhar: https://platform.claude.com/workspaces/default/sessions/{sessao.id}")
    return 0


if __name__ == "__main__":
    comando = sys.argv[1] if len(sys.argv) > 1 else ""
    if comando == "setup":
        setup()
    elif comando == "despachar":
        sys.exit(despachar())
    else:
        print(__doc__)
        sys.exit(2)
