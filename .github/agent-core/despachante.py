#!/usr/bin/env python3
"""Executor do despachante do agent-core, rodado pelo GitHub Actions a cada evento.

1. Lê o evento (GITHUB_EVENT_NAME, GITHUB_EVENT_PATH) e o classifica pela tabela fixa (tabela.py).
   Evento fora da tabela: termina sem abrir sessão nenhuma, sem custo.
2. Abre uma sessão do agente `despachante` no Managed Agents, com teto de gasto, e entrega o gatilho.
3. Atende as ferramentas da sessão:
   - `ler_github`: leitura de issue, PR, comentários ou arquivos do PR, só neste repositório;
   - `acionar_agente`: confere o pedido contra a tabela e a chave de idempotência, dispara o
     workflow do agente e registra a linha "Execução:" na issue mãe.
O agente nunca vê token nenhum: as credenciais ficam neste processo.

Variáveis: ANTHROPIC_API_KEY, AGENT_CORE_BOT_TOKEN, AGENT_CORE_CONTA_AGENTES, AGENT_CORE_DESPACHANTE_AGENTE,
AGENT_CORE_DESPACHANTE_AMBIENTE, GITHUB_REPOSITORY, GITHUB_EVENT_NAME, GITHUB_EVENT_PATH.
Opcional: AGENT_CORE_TETO_CENTAVOS (padrão 20 = US$ 0,20), AGENT_CORE_WORKFLOW_AGENTE.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tabela  # noqa: E402

API = "https://api.github.com"
# Só esta resposta é JSON; a de conteúdo cru (`vnd.github.raw+json`) é o texto do arquivo.
JSON = "application/vnd.github+json"
PRAZO_SEGUNDOS = 15 * 60
LIMITE_TEXTO = 12000


class GitHub:
    def __init__(self, repo, token):
        self.repo, self.token = repo, token

    def _pedido(self, metodo, caminho, dados=None, aceitar=None):
        aceitar = aceitar or JSON
        url = caminho if caminho.startswith("http") else f"{API}/repos/{self.repo}{caminho}"
        corpo = json.dumps(dados).encode("utf-8") if dados is not None else None
        req = urllib.request.Request(url, data=corpo, method=metodo, headers={
            "Authorization": f"Bearer {self.token}", "Accept": aceitar,
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "agent-core-despachante"})
        for tentativa in range(4):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    bruto = r.read().decode("utf-8")
                    return json.loads(bruto) if bruto and aceitar == JSON else bruto
            except urllib.error.HTTPError as e:
                if e.code < 500 or tentativa == 3:
                    raise
            except urllib.error.URLError:
                if tentativa == 3:
                    raise
            time.sleep(2 ** tentativa)

    def get(self, caminho, **kw):
        return self._pedido("GET", caminho, **kw)

    def post(self, caminho, dados):
        return self._pedido("POST", caminho, dados)

    def delete(self, caminho):
        return self._pedido("DELETE", caminho)

    def comentarios(self, numero):
        todos, pagina = [], 1
        while True:
            lote = self.get(f"/issues/{numero}/comments?per_page=100&page={pagina}")
            todos += lote
            if len(lote) < 100:
                return todos
            pagina += 1

    def arquivo(self, caminho, ref):
        try:
            return self.get(f"/contents/{urllib.parse.quote(caminho)}?ref={urllib.parse.quote(ref)}",
                            aceitar="application/vnd.github.raw+json")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return ""
            raise


def encontrar_mae(gh, numero, eh_pr):
    """A issue mãe do alvo: a linha `Issue mãe:` dele, ou da sub-issue que o PR fecha."""
    item = gh.get(f"/pulls/{numero}" if eh_pr else f"/issues/{numero}")
    mae = tabela.issue_mae(item.get("body"))
    if mae is not None or not eh_pr:
        return mae
    for sub in tabela.issues_fechadas(item.get("body")):
        mae = tabela.issue_mae(gh.get(f"/issues/{sub}").get("body"))
        if mae is not None:
            return mae
    return None


def _corte(texto):
    texto = texto if isinstance(texto, str) else json.dumps(texto, ensure_ascii=False)
    return texto if len(texto) <= LIMITE_TEXTO else texto[:LIMITE_TEXTO] + "\n[... cortado]"


def ler_github(gh, entrada):
    tipo, numero = entrada.get("tipo"), entrada.get("numero")
    if not isinstance(numero, int) or numero <= 0:
        raise ValueError("numero deve ser inteiro positivo")
    if tipo == "issue":
        i = gh.get(f"/issues/{numero}")
        return _corte({"numero": numero, "titulo": i.get("title"), "estado": i.get("state"),
                       "etiquetas": [l["name"] for l in i.get("labels", [])], "corpo": i.get("body") or ""})
    if tipo == "pr":
        p = gh.get(f"/pulls/{numero}")
        return _corte({"numero": numero, "titulo": p.get("title"), "estado": p.get("state"),
                       "mesclado": p.get("merged"), "base": p["base"]["ref"], "head": p["head"]["ref"],
                       "sha": p["head"]["sha"], "rascunho": p.get("draft"), "corpo": p.get("body") or ""})
    if tipo == "comentarios":
        cs = gh.comentarios(numero)[-30:]
        return _corte([{"autor": c["user"]["login"], "data": c["created_at"], "texto": c["body"]} for c in cs])
    if tipo == "arquivos_pr":
        arqs = gh.get(f"/pulls/{numero}/files?per_page=100")
        return _corte([{"arquivo": a["filename"], "estado": a["status"], "trecho": (a.get("patch") or "")[:800]}
                       for a in arqs])
    raise ValueError(f"tipo desconhecido: {tipo!r}")


def acionar(gh, entrada, gatilho, contexto):
    ok, motivo = tabela.conferir_acionamento(entrada, gatilho)
    if not ok:
        return f"Recusado: {motivo}.", True
    agente = entrada["agente"]
    chave = tabela.chave(agente, gatilho)
    mae = contexto["mae"]
    if tabela.ja_acionado(chave, [c["body"] for c in gh.comentarios(mae)]):
        return f"{agente} já foi acionado para este estado (chave {chave}); nada feito.", False
    gh.post(f"/actions/workflows/{contexto['workflow']}/dispatches", {
        "ref": contexto["principal"],
        "inputs": {"agente": agente, "numero": str(gatilho["numero"]), "tarefa": tabela.tarefa(agente, gatilho),
                   "chave": chave}})
    gh.post(f"/issues/{mae}/comments", {"body": tabela.linha_execucao(agente, gatilho, chave)
                                        + f"\nRegra: {str(entrada['regra']).strip()[:300]}"})
    if gatilho["gatilho"] == "tarefa-pronta" and agente == "implementador":
        n = gatilho["numero"]
        gh.post(f"/issues/{n}/labels", {"labels": ["agente:em-andamento"]})
        try:
            gh.delete(f"/issues/{n}/labels/agente%3Apronto")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
    return f"{agente} acionado para #{gatilho['numero']} (chave {chave}).", False


def mensagem_inicial(gatilho, contexto, nome_evento):
    return (
        f"Repositório: {contexto['repo']}. Branch principal: {contexto['principal']}. "
        f"Issue mãe: #{contexto['mae']}.\n"
        f"Evento do GitHub: {nome_evento}. Gatilho da tabela: {gatilho['gatilho']}, alvo #{gatilho['numero']}"
        + (f", commit {gatilho['sha']}" if gatilho.get("sha") else "") + ".\n"
        f"Agentes que este gatilho pode acionar: {', '.join(gatilho['candidatos'])}.\n"
        "Leia o estado atual com ler_github, decida pela tabela e acione com acionar_agente. "
        "Se nenhuma regra se aplicar, termine sem acionar."
    )


def preparar(gh, nome_evento, payload, principal, conta):
    """Classifica o evento; devolve (gatilho, mae) ou (None, motivo)."""
    pr = None
    if nome_evento == "issue_comment" and "pull_request" in (payload.get("issue") or {}):
        pr = gh.get(f"/pulls/{payload['issue']['number']}")
    elif nome_evento == "check_suite":
        prs = (payload.get("check_suite") or {}).get("pull_requests") or []
        if prs:
            pr = gh.get(f"/pulls/{prs[0]['number']}")
    config = ""
    if nome_evento == "pull_request" and ((payload.get("pull_request") or {}).get("base") or {}).get("ref") == principal:
        config = gh.arquivo("config.md", principal)
    gatilho = tabela.classificar(nome_evento, payload, principal, conta, pr=pr, config_principal=config)
    if gatilho is None:
        return None, "evento fora da tabela"
    eh_pr = gatilho["gatilho"] != "tarefa-pronta"
    mae = encontrar_mae(gh, gatilho["numero"], eh_pr)
    if mae is None:
        return None, "alvo sem issue mãe: fora do fluxo do agent-core"
    return gatilho, mae


def rodar_sessao(gatilho, contexto, gh, nome_evento):
    import anthropic  # só aqui: os testes da tabela rodam sem o SDK

    cliente = anthropic.Anthropic()
    teto = os.environ.get("AGENT_CORE_TETO_CENTAVOS", "20")
    sessao = cliente.beta.sessions.create(
        agent=os.environ["AGENT_CORE_DESPACHANTE_AGENTE"],
        environment_id=os.environ["AGENT_CORE_DESPACHANTE_AMBIENTE"],
        async_tools={"type": "enabled"},
        budget={"type": "limit", "max_list_cost": {"amount": teto, "currency": "USD"}},
        title=f"{contexto['repo']} {gatilho['gatilho']} #{gatilho['numero']}",
        metadata={"repositorio": contexto["repo"], "gatilho": gatilho["gatilho"], "alvo": str(gatilho["numero"])},
    )
    print(f"Sessão: https://platform.claude.com/workspaces/default/agents/sessions/{sessao.id}")
    respondidos, inicio = set(), time.monotonic()
    with cliente.beta.sessions.events.stream(sessao.id) as fluxo:
        cliente.beta.sessions.events.send(sessao.id, events=[{
            "type": "user.message", "content": [{"type": "text", "text": mensagem_inicial(gatilho, contexto, nome_evento)}]}])
        for evento in fluxo:
            if time.monotonic() - inicio > PRAZO_SEGUNDOS:
                print("Prazo esgotado: interrompendo a sessão.")
                cliente.beta.sessions.events.send(sessao.id, events=[{"type": "user.interrupt"}])
                return 1
            if evento.type == "agent.custom_tool_use" and evento.id not in respondidos:
                respondidos.add(evento.id)
                if getattr(evento, "evaluated_permission", "allow") != "allow":
                    continue
                try:
                    if evento.name == "ler_github":
                        texto, erro = ler_github(gh, dict(evento.input)), False
                    elif evento.name == "acionar_agente":
                        texto, erro = acionar(gh, dict(evento.input), gatilho, contexto)
                    else:
                        texto, erro = f"Ferramenta desconhecida: {evento.name}", True
                except Exception as e:  # o erro volta ao agente; o processo segue
                    texto, erro = f"Erro: {type(e).__name__}: {e}", True
                print(f"{evento.name} {json.dumps(dict(evento.input), ensure_ascii=False)} -> {texto[:200]}")
                cliente.beta.sessions.events.send(sessao.id, events=[{
                    "type": "user.custom_tool_result", "custom_tool_use_id": evento.id,
                    "content": [{"type": "text", "text": texto}], "is_error": erro}])
            elif evento.type == "session.status_idle":
                motivo = getattr(evento.stop_reason, "type", "")
                if motivo == "requires_action":
                    continue
                if motivo == "budget_reached":
                    print("Teto de gasto da sessão atingido.")
                    return 1
                return 0
            elif evento.type == "session.status_terminated":
                return 0
    return 0


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    nome_evento = os.environ["GITHUB_EVENT_NAME"]
    if nome_evento == "pull_request_target":  # o mesmo evento, rodado a partir da branch base
        nome_evento = "pull_request"
    payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    gh = GitHub(repo, os.environ["AGENT_CORE_BOT_TOKEN"])
    principal = (payload.get("repository") or {}).get("default_branch") or "main"
    conta = os.environ["AGENT_CORE_CONTA_AGENTES"]
    gatilho, mae = preparar(gh, nome_evento, payload, principal, conta)
    if gatilho is None:
        print(f"Nada a despachar: {mae}.")
        return 0
    contexto = {"repo": repo, "principal": principal, "mae": mae,
                "workflow": os.environ.get("AGENT_CORE_WORKFLOW_AGENTE", "agent-core-agente.yml")}
    print(f"Gatilho {gatilho['gatilho']} #{gatilho['numero']} (issue mãe #{mae}); candidatos: {gatilho['candidatos']}")
    return rodar_sessao(gatilho, contexto, gh, nome_evento)


if __name__ == "__main__":
    sys.exit(main())
