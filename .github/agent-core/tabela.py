"""Tabela fixa do despachante do agent-core (docs/CONTRATO.md, seção "Despachante").

Só a biblioteca padrão. Funções puras: recebem o evento do GitHub já lido e devolvem o que o
despachante pode fazer com ele. O modelo escolhe entre os candidatos; o código confere a escolha.
Nada aqui chama a rede.
"""

import hashlib
import re

AGENTES_ACIONAVEIS = [
    "orquestrador", "implementador", "revisor", "juridico", "seguranca", "bibliotecario-de-registro",
]

# Tarefa entregue a cada agente acionado, pelo gatilho. {n} é o número do alvo.
TAREFAS = {
    ("tarefa-pronta", "implementador"): "Implemente a tarefa da sub-issue #{n}.",
    ("pr-tarefa-atualizado", "juridico"): "Revise o PR de tarefa #{n} (veredito do jurídico).",
    ("pr-tarefa-atualizado", "revisor"): "Revise o PR de tarefa #{n}.",
    ("pr-tarefa-atualizado", "seguranca"): "Revise o PR de tarefa #{n} (veredito do de segurança).",
    ("veredito-em-pr-tarefa", "revisor"): "Revise o PR de tarefa #{n}.",
    ("veredito-em-pr-tarefa", "seguranca"): "Revise o PR de tarefa #{n} (veredito do de segurança).",
    ("veredito-em-pr-tarefa", "implementador"):
        "Corrija o PR de tarefa #{n} pelos pontos do último veredito com MUDANÇAS NECESSÁRIAS.",
    ("veredito-em-pr-tarefa", "orquestrador"):
        "Todos os vereditos acionados no PR de tarefa #{n} estão aprovados: confira e faça o merge dele na "
        "branch da feature, pelas regras da sua ficha.",
    ("pr-tarefa-mesclado", "orquestrador"):
        "O PR de tarefa #{n} entrou na branch da feature: atualize a issue mãe e marque as próximas tarefas "
        "como `agente:pronto`; com todas feitas, abra o PR final.",
    ("pr-tarefa-mesclado", "bibliotecario-de-registro"):
        "Registre no vault as decisões e os aprendizados do PR #{n}.",
    ("pr-final-atualizado", "revisor"): "Revise o PR final #{n} (veredito do PR final).",
    ("pr-final-atualizado", "seguranca"): "Revise o PR final #{n} (veredito do PR final do de segurança).",
    ("pr-final-atualizado", "juridico"): "Revise o PR final #{n} (veredito do PR final do jurídico).",
    ("veredito-em-pr-final", "juridico"): "Revise o PR final #{n} (veredito do PR final do jurídico).",
    ("veredito-em-pr-final", "orquestrador"):
        "Os vereditos do PR final #{n} mudaram: siga as regras da sua ficha para o PR final (classificação "
        "de tópicos, tarefa de correção ou merge automático).",
    ("ci-falhou-pr-final", "orquestrador"):
        "A prova da feature falhou no PR final #{n}: abra a tarefa de correção, pelas regras da sua ficha.",
}

CANDIDATOS = {}
for (_g, _a) in TAREFAS:
    CANDIDATOS.setdefault(_g, []).append(_a)

RE_MAE = re.compile(r"^\W*Issue mãe:\s*#(\d+)", re.M)
RE_FECHA = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
RE_CABECALHO_VEREDITO = re.compile(
    r"^(?:(?:Jurídico|Segurança)\s+—\s+)?(?:Rodada\s+[1-3]\s+de\s+3|Revisão do PR final)\b")
ACOES_PR = {"opened", "reopened", "synchronize", "ready_for_review"}


def issue_mae(texto):
    """O número da linha `Issue mãe: #N`, ou None."""
    m = RE_MAE.search(texto or "")
    return int(m.group(1)) if m else None


def issues_fechadas(texto):
    return [int(n) for n in RE_FECHA.findall(texto or "")]


def e_veredito(texto):
    """True quando a primeira linha não vazia é um cabeçalho de veredito do contrato."""
    for linha in (texto or "").splitlines():
        if linha.strip():
            return bool(RE_CABECALHO_VEREDITO.match(linha.strip().lstrip("#* ").strip()))
    return False


def secao(texto, titulo):
    """O corpo da seção Markdown `titulo` (qualquer nível de título), sem o título."""
    linhas = (texto or "").splitlines()
    dentro, corpo = False, []
    for linha in linhas:
        m = re.match(r"^\s*#{1,6}\s+(.*?)\s*$", linha)
        if m:
            if dentro:
                break
            dentro = m.group(1).strip().strip("*").strip() == titulo
            continue
        if dentro:
            corpo.append(linha)
    return "\n".join(corpo).strip() if dentro else None


def tem_decisoes(corpo_pr):
    """A seção "Decisões e aprendizados" traz algo além de "Nada novo a registrar."."""
    s = secao(corpo_pr, "Decisões e aprendizados")
    if not s:
        return False
    limpo = re.sub(r"<!--.*?-->", "", s, flags=re.S).strip().strip("-* ").strip()
    return bool(limpo) and limpo.rstrip(".").strip().lower() != "nada novo a registrar"


def auto_merge_ligado(config_texto):
    """Merge automático ligado no cabeçalho do config.md (auto-merge: texto ou sim)."""
    cabecalho = (config_texto or "").split("\n\n", 1)[0]
    return any(re.match(r"^auto-merge:\s*(?:texto|sim)\s*$", l) for l in cabecalho.splitlines())


def classificar(nome_evento, payload, principal, conta_agentes, pr=None, config_principal=""):
    """Transforma um evento do GitHub num gatilho da tabela, ou None quando ele não aciona ninguém.

    `pr` é o PR do evento lido da API (necessário em `issue_comment` e `check_suite`).
    `config_principal` é o texto do config.md da branch principal (merge automático).
    Devolve {"gatilho", "numero", "sha", "candidatos", "ref"} — `ref` identifica o estado que
    disparou, para a chave de idempotência.
    """
    acao = payload.get("action")
    conta = (conta_agentes or "").lower()

    if nome_evento == "issues" and acao == "labeled":
        issue = payload.get("issue") or {}
        if (payload.get("label") or {}).get("name") != "agente:pronto" or "pull_request" in issue:
            return None
        if issue_mae(issue.get("body")) is None:
            return None
        return _gatilho("tarefa-pronta", issue["number"], None, issue.get("updated_at") or "")

    if nome_evento == "pull_request":
        p = payload.get("pull_request") or {}
        base = (p.get("base") or {}).get("ref")
        if acao == "closed":
            if not p.get("merged") or base == principal:
                return None
            g = _gatilho("pr-tarefa-mesclado", p["number"], p.get("merge_commit_sha"), p.get("merge_commit_sha") or "")
            if not tem_decisoes(p.get("body")):
                g["candidatos"] = [a for a in g["candidatos"] if a != "bibliotecario-de-registro"]
            return g
        if acao not in ACOES_PR or p.get("draft"):
            return None
        sha = (p.get("head") or {}).get("sha")
        if base == principal:
            if issue_mae(p.get("body")) is None or not auto_merge_ligado(config_principal):
                return None
            return _gatilho("pr-final-atualizado", p["number"], sha, sha or "")
        return _gatilho("pr-tarefa-atualizado", p["number"], sha, sha or "")

    if nome_evento == "issue_comment" and acao == "created":
        issue = payload.get("issue") or {}
        comentario = payload.get("comment") or {}
        if "pull_request" not in issue or pr is None:
            return None
        if ((comentario.get("user") or {}).get("login") or "").lower() != conta:
            return None
        if not e_veredito(comentario.get("body")):
            return None
        sha = (pr.get("head") or {}).get("sha")
        ref = f"{sha}-{comentario.get('id')}"
        if (pr.get("base") or {}).get("ref") == principal:
            return _gatilho("veredito-em-pr-final", pr["number"], sha, ref)
        return _gatilho("veredito-em-pr-tarefa", pr["number"], sha, ref)

    if nome_evento == "check_suite" and acao == "completed":
        suite = payload.get("check_suite") or {}
        if suite.get("conclusion") not in ("failure", "timed_out") or pr is None:
            return None
        if (pr.get("base") or {}).get("ref") != principal or issue_mae(pr.get("body")) is None:
            return None
        if (pr.get("head") or {}).get("sha") != suite.get("head_sha"):
            return None
        return _gatilho("ci-falhou-pr-final", pr["number"], suite.get("head_sha"), suite.get("head_sha") or "")

    return None


def _gatilho(nome, numero, sha, ref):
    return {"gatilho": nome, "numero": int(numero), "sha": sha, "candidatos": list(CANDIDATOS[nome]), "ref": ref}


def chave(agente, gatilho):
    """Chave de idempotência: o mesmo agente não é acionado duas vezes para o mesmo estado."""
    bruto = f"{gatilho['gatilho']}|{gatilho['numero']}|{gatilho['ref']}|{agente}"
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()[:12]


def conferir_acionamento(entrada, gatilho):
    """Confere um pedido `acionar_agente` do modelo. Devolve (ok, motivo)."""
    if not isinstance(entrada, dict):
        return False, "entrada inválida"
    agente = entrada.get("agente")
    numero = entrada.get("numero")
    if agente not in AGENTES_ACIONAVEIS:
        return False, f"agente fora da lista: {agente!r}"
    if agente not in gatilho["candidatos"]:
        return False, f"o gatilho {gatilho['gatilho']} não aciona {agente}; candidatos: {', '.join(gatilho['candidatos'])}"
    if numero != gatilho["numero"]:
        return False, f"o alvo deste gatilho é #{gatilho['numero']}, não #{numero}"
    if not str(entrada.get("regra") or "").strip():
        return False, "falta a regra da tabela que justifica o acionamento"
    return True, ""


def tarefa(agente, gatilho):
    return TAREFAS[(gatilho["gatilho"], agente)].format(n=gatilho["numero"])


def linha_execucao(agente, gatilho, chave_):
    """A linha registrada na issue mãe. O que está entre parênteses é comentário para o painel."""
    return f"Execução: {agente} (#{gatilho['numero']}, despachante, chave {chave_})"


def ja_acionado(chave_, comentarios):
    return any(f"chave {chave_})" in (c or "") for c in comentarios)
