#!/usr/bin/env python3
"""Aviso ao dono do projeto (docs/CONTRATO.md, seção "Aviso ao dono"), rodado pelo GitHub Actions.

A cada evento do GitHub feito pela conta dos agentes, decide em código, sem modelo, se o trabalho passou a
depender do dono do projeto. Quando passou:
1. marca o dono como responsável pela issue ou pelo PR (o app do GitHub avisa no celular), com o token
   automático do Actions, que não dispara outros workflows;
2. manda uma mensagem no Telegram, se os segredos do bot existirem. Sem eles, só marca.

Os momentos cobertos (função `classificar`):
- `marcado`: a conta dos agentes marcou o dono como responsável (o orquestrador, a vigia de features paradas,
  um gate do merge automático que falhou). Só avisa: a marcação já existe.
- `bloqueada`: uma issue recebeu `agente:bloqueada` (motivos 1 a 6, inclusive rodada 3 sem aprovação).
- `dono-decide`: comentário do jurídico com DONO DECIDE, num PR de tarefa ou no PR final.
- `merge-do-dono`: a conta dos agentes abriu um PR para a branch principal que só o dono mescla (qualquer PR
  para a principal, salvo o PR final com algum switch do merge automático ligado, que segue pelo gate).
- `segredo-existente`: veredito do de segurança com a linha `Segredo existente:`. Só avisa, não trava o PR.

Repetição: o mesmo estado não avisa duas vezes. Os eventos do GitHub já chegam uma vez por mudança; o que
falta cobrir é o orquestrador marcar o dono logo depois de um aviso nosso (ou o contrário). Por isso, nos
momentos que marcam, o aviso não sai quando o dono já é responsável e foi marcado há menos de 15 minutos.

Variáveis: GITHUB_TOKEN (token automático do Actions), GITHUB_EVENT_NAME, GITHUB_EVENT_PATH, GITHUB_REPOSITORY,
AGENT_CORE_CONTA_AGENTES. Opcionais: TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID (segredos do Actions).
Só a biblioteca padrão. Erro no Telegram vira aviso no log, sem falhar o job (job vermelho contaria como falha
de CI nas métricas).
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "https://api.github.com"
TELEGRAM = "https://api.telegram.org"
JANELA_REPETICAO = timedelta(minutes=15)
LIMITE_MENSAGEM = 1500
ETIQUETA_BLOQUEADA = "agente:bloqueada"

# Lista fechada de motivos de bloqueio (docs/CONTRATO.md, "Métricas do workflow").
MOTIVOS = {
    1: "teste ou lint falhando sem solução",
    2: "tarefa maior do que o previsto",
    3: "requisito ambíguo",
    4: "conflito que afeta outra tarefa",
    5: "limite de rodadas do revisor",
    6: "limite de tentativas de correção",
}

O_QUE_FALTA = {
    "marcado": "você foi marcado como responsável.",
    "bloqueada": "destravar a tarefa bloqueada.",
    "dono-decide": "decidir o ponto do jurídico (DONO DECIDE).",
    "merge-do-dono": "revisar e fazer o merge deste PR.",
    "segredo-existente": "o de segurança achou um segredo que já estava no código (não trava o PR).",
}
MARCAM = {"bloqueada", "dono-decide", "merge-do-dono"}

RE_MAE = re.compile(r"^\W*Issue mãe:\s*#(\d+)", re.M)
RE_FECHA = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
RE_MOTIVO = re.compile(r"^\W*Motivo:\s*(\d+)", re.M)
RE_SEGREDO = re.compile(r"^\W*Segredo existente:", re.M)


# ---------------------------------------------------------------------------------------------------------
# Funções puras (testadas sem rede)

def issue_mae(texto):
    m = RE_MAE.search(texto or "")
    return int(m.group(1)) if m else None


def issues_fechadas(texto):
    return [int(n) for n in RE_FECHA.findall(texto or "")]


def primeira_linha(texto):
    for linha in (texto or "").splitlines():
        if linha.strip():
            return linha.strip().lstrip("#* ").strip()
    return ""


def auto_merge_ligado(config_texto):
    """Merge automático ligado no cabeçalho do config.md (`auto-merge: texto` ou `sim`, como no despachante)."""
    cabecalho = (config_texto or "").split("\n\n", 1)[0]
    return any(re.match(r"^auto-merge:\s*(?:texto|sim)\s*$", l) for l in cabecalho.splitlines())


def _login(obj):
    return ((obj or {}).get("login") or "").lower()


def classificar(nome_evento, payload, dono, conta_agentes, principal, config_principal=""):
    """Transforma um evento do GitHub num aviso, ou None quando nada passou a depender do dono.

    Só conta o que a conta dos agentes fez: um comentário, etiqueta ou PR de outra pessoa nunca avisa.
    Devolve {"tipo", "numero", "eh_pr", "titulo", "url", "corpo"}.
    """
    dono, conta = (dono or "").lower(), (conta_agentes or "").lower()
    if not dono or not conta or _login(payload.get("sender")) != conta:
        return None
    acao = payload.get("action")

    if nome_evento in ("issues", "pull_request"):
        eh_pr = nome_evento == "pull_request"
        item = payload.get("pull_request" if eh_pr else "issue") or {}
        if acao == "assigned":
            if _login(payload.get("assignee")) != dono:
                return None
            return _aviso("marcado", item, eh_pr)
        if acao == "labeled" and not eh_pr:
            if (payload.get("label") or {}).get("name") != ETIQUETA_BLOQUEADA or "pull_request" in item:
                return None
            return _aviso("bloqueada", item, False)
        if eh_pr and acao in ("opened", "reopened", "ready_for_review"):
            if item.get("draft") or (item.get("base") or {}).get("ref") != principal:
                return None
            if _login(item.get("user")) != conta:
                return None
            if issue_mae(item.get("body")) is not None and auto_merge_ligado(config_principal):
                return None  # PR final com merge automático: o gate decide e marca o dono se falhar
            return _aviso("merge-do-dono", item, True)
        return None

    if nome_evento == "issue_comment" and acao == "created":
        comentario = payload.get("comment") or {}
        item = payload.get("issue") or {}
        if _login(comentario.get("user")) != conta:
            return None
        corpo = comentario.get("body") or ""
        cabecalho = primeira_linha(corpo)
        eh_pr = "pull_request" in item
        if cabecalho.startswith("Jurídico") and "DONO DECIDE" in corpo:
            return _aviso("dono-decide", item, eh_pr, url=comentario.get("html_url"))
        if cabecalho.startswith("Segurança") and RE_SEGREDO.search(corpo):
            return _aviso("segredo-existente", item, eh_pr, url=comentario.get("html_url"))
    return None


def _aviso(tipo, item, eh_pr, url=None):
    return {"tipo": tipo, "numero": int(item["number"]), "eh_pr": eh_pr, "titulo": item.get("title") or "",
            "url": url or item.get("html_url") or "", "corpo": item.get("body") or "", "autor": _login(item.get("user"))}


def de_confianca(autor, dono, conta_agentes):
    """Texto escrito pela conta dos agentes ou pelo dono: só esse vai ao Telegram (título e "Sua vez").
    O de terceiros não sai do GitHub: não leva dado pessoal de fora nem um link plantado ao canal do dono."""
    return bool(autor) and autor.lower() in {(dono or "").lower(), (conta_agentes or "").lower()}


def _data(texto):
    return datetime.fromisoformat(str(texto).replace("Z", "+00:00"))


def ja_avisado(dono, responsaveis, eventos, agora):
    """True quando o dono já é responsável e foi marcado há menos de JANELA_REPETICAO."""
    dono = dono.lower()
    if dono not in {_login(r) for r in responsaveis or []}:
        return False
    marcacoes = [_data(e["created_at"]) for e in eventos or []
                 if e.get("event") == "assigned" and _login(e.get("assignee")) == dono and e.get("created_at")]
    return bool(marcacoes) and agora - max(marcacoes) < JANELA_REPETICAO


def motivo_do_bloqueio(comentarios, conta_agentes):
    """O texto do último `Motivo:` publicado pela conta dos agentes, ou None."""
    conta = (conta_agentes or "").lower()
    for c in reversed(comentarios or []):
        if _login(c.get("user")) != conta:
            continue
        m = RE_MOTIVO.search(c.get("body") or "")
        if m and int(m.group(1)) in MOTIVOS:
            return f"Motivo {m.group(1)}: {MOTIVOS[int(m.group(1))]}."
    return None


def secao(texto, titulo):
    """O corpo da seção Markdown `titulo` (qualquer nível de título, ou `**titulo:**`), sem o título."""
    linhas = (texto or "").splitlines()
    dentro, corpo = False, []
    for linha in linhas:
        m = re.match(r"^\s*(?:#{1,6}\s+(.*?)|\*\*(.*?)\*\*)\s*$", linha)
        if m:
            nome = (m.group(1) or m.group(2) or "").strip().strip("*").rstrip(":").strip()
            if dentro:
                break
            dentro = nome == titulo
            continue
        if dentro:
            corpo.append(linha)
    return "\n".join(corpo).strip() if dentro else None


def linhas_sua_vez(corpo_mae, maximo=5):
    """Os itens do bloco "Sua vez" da issue mãe, sem comentários HTML, até `maximo` linhas."""
    s = secao(corpo_mae, "Sua vez")
    if not s:
        return []
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    itens = [l.strip() for l in s.splitlines() if l.strip()]
    return [i[:160] for i in itens[:maximo]]


def mensagem(repo, aviso, extras=(), titulo_confiavel=True):
    """A mensagem em texto puro: projeto, o que falta do dono e o link. Sem `titulo_confiavel`, sem o título."""
    projeto = repo.split("/")[-1]
    tipo_item = "PR" if aviso["eh_pr"] else "Issue"
    titulo = aviso["titulo"].strip() if titulo_confiavel else ""
    linhas = [f"agent-core · {projeto}",
              f"Sua vez: {O_QUE_FALTA[aviso['tipo']]}",
              f"{tipo_item} #{aviso['numero']}" + (f": {titulo[:120]}" if titulo else "")]
    linhas += [e for e in extras if e]
    linhas.append(aviso["url"])
    texto = "\n".join(linhas)
    return texto if len(texto) <= LIMITE_MENSAGEM else texto[:LIMITE_MENSAGEM - 2] + " …"


def enviar_telegram(token, chat_id, texto, abrir=urllib.request.urlopen):
    """Manda `texto` ao chat. Devolve (ok, motivo). Nunca põe o token no motivo."""
    if not token or not chat_id:
        return False, "Telegram não configurado (sem TELEGRAM_BOT_TOKEN ou TELEGRAM_CHAT_ID)"
    dados = json.dumps({"chat_id": chat_id, "text": texto, "disable_web_page_preview": True}).encode("utf-8")
    req = urllib.request.Request(f"{TELEGRAM}/bot{token}/sendMessage", data=dados, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with abrir(req, timeout=20) as r:
            resposta = json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        return False, f"Telegram respondeu HTTP {e.code}"
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, f"falha ao falar com o Telegram ({type(e).__name__})"
    if not resposta.get("ok"):
        return False, "Telegram recusou a mensagem"
    return True, ""


# ---------------------------------------------------------------------------------------------------------
# Executor (rede)

class GitHub:
    def __init__(self, repo, token):
        self.repo, self.token = repo, token

    def _pedido(self, metodo, caminho, dados=None, aceitar="application/vnd.github+json"):
        url = f"{API}/repos/{self.repo}{caminho}"
        corpo = json.dumps(dados).encode("utf-8") if dados is not None else None
        req = urllib.request.Request(url, data=corpo, method=metodo, headers={
            "Authorization": f"Bearer {self.token}", "Accept": aceitar,
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "agent-core-aviso"})
        for tentativa in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    bruto = r.read().decode("utf-8")
                    # Só a resposta JSON da API é decodificada; o conteúdo cru (raw+json) volta como texto.
                    return json.loads(bruto) if bruto and aceitar == "application/vnd.github+json" else bruto
            except urllib.error.HTTPError as e:
                if e.code < 500 or tentativa == 2:
                    raise
            except urllib.error.URLError:
                if tentativa == 2:
                    raise
            time.sleep(2 ** tentativa)

    def get(self, caminho, **kw):
        return self._pedido("GET", caminho, **kw)

    def post(self, caminho, dados):
        return self._pedido("POST", caminho, dados)

    def lista(self, caminho, paginas=10):
        todos = []
        for pagina in range(1, paginas + 1):
            lote = self.get(f"{caminho}{'&' if '?' in caminho else '?'}per_page=100&page={pagina}")
            todos += lote
            if len(lote) < 100:
                break
        return todos

    def arquivo(self, caminho, ref):
        try:
            return self.get(f"/contents/{urllib.parse.quote(caminho)}?ref={urllib.parse.quote(ref)}",
                            aceitar="application/vnd.github.raw+json")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return ""
            raise


def encontrar_mae(gh, aviso):
    """O número da issue mãe do item: a linha `Issue mãe:` dele, ou da sub-issue que o PR fecha."""
    mae = issue_mae(aviso["corpo"])
    if mae is not None or not aviso["eh_pr"]:
        return mae
    for sub in issues_fechadas(aviso["corpo"]):
        mae = issue_mae((gh.get(f"/issues/{sub}") or {}).get("body"))
        if mae is not None:
            return mae
    return None


def detalhes(gh, aviso, conta, dono):
    """Linhas extras da mensagem: o motivo do bloqueio e o bloco "Sua vez" da issue mãe."""
    extras = []
    n = aviso["numero"]
    if aviso["tipo"] == "bloqueada":
        extras.append(motivo_do_bloqueio(gh.lista(f"/issues/{n}/comments"), conta))
    if aviso["tipo"] in ("marcado", "bloqueada", "dono-decide"):
        mae = encontrar_mae(gh, aviso)
        if mae is None:
            corpo_mae, autor_mae = aviso["corpo"], aviso.get("autor")
        else:
            issue = gh.get(f"/issues/{mae}") or {}
            corpo_mae, autor_mae = issue.get("body"), _login(issue.get("user"))
        itens = linhas_sua_vez(corpo_mae) if de_confianca(autor_mae, dono, conta) else []
        if itens:
            extras.append("Sua vez" + (f" (issue mãe #{mae})" if mae else "") + ":")
            extras += itens
    return extras


def processar(gh, nome_evento, payload, conta, agora, telegram=None, enviar=enviar_telegram, log=print):
    """Faz o que o evento pede. Devolve o tipo do aviso, ou None."""
    repo = gh.repo
    dono = ((payload.get("repository") or {}).get("owner") or {}).get("login") or repo.split("/")[0]
    dono_e_usuario = ((payload.get("repository") or {}).get("owner") or {}).get("type", "User") == "User"
    principal = (payload.get("repository") or {}).get("default_branch") or "main"
    config = ""
    if nome_evento == "pull_request" and ((payload.get("pull_request") or {}).get("base") or {}).get("ref") == principal:
        config = gh.arquivo("config.md", principal)
    aviso = classificar(nome_evento, payload, dono, conta, principal, config)
    if aviso is None:
        log("Nada depende do dono neste evento.")
        return None
    n = aviso["numero"]
    if aviso["tipo"] in MARCAM:
        item = gh.get(f"/issues/{n}") or {}
        if ja_avisado(dono, item.get("assignees"), gh.lista(f"/issues/{n}/events"), agora):
            log(f"{aviso['tipo']} #{n}: o dono já foi marcado há pouco; aviso não repetido.")
            return None
        if dono_e_usuario and dono.lower() not in {_login(r) for r in item.get("assignees") or []}:
            gh.post(f"/issues/{n}/assignees", {"assignees": [dono]})
            log(f"{aviso['tipo']} #{n}: dono marcado como responsável.")
    texto = mensagem(repo, aviso, detalhes(gh, aviso, conta, dono), de_confianca(aviso.get("autor"), dono, conta))
    token, chat = (telegram or {}).get("token"), (telegram or {}).get("chat")
    ok, motivo = enviar(token, chat, texto)
    if ok:
        log(f"{aviso['tipo']} #{n}: aviso enviado ao Telegram.")
    elif token and chat:
        log(f"::warning::{aviso['tipo']} #{n}: aviso ao Telegram não saiu: {motivo}.")
    else:
        log(f"{aviso['tipo']} #{n}: {motivo}; só a marcação no GitHub.")
    return aviso["tipo"]


def main():
    nome_evento = os.environ["GITHUB_EVENT_NAME"]
    if nome_evento == "pull_request_target":  # o mesmo evento, rodado a partir da branch base
        nome_evento = "pull_request"
    conta = os.environ.get("AGENT_CORE_CONTA_AGENTES", "").strip()
    if not conta:
        print("Sem a variável AGENT_CORE_CONTA_AGENTES: o aviso só reage à conta dos agentes. Nada feito.")
        return 0
    payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    gh = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
    telegram = {"token": os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(),
                "chat": os.environ.get("TELEGRAM_CHAT_ID", "").strip()}
    processar(gh, nome_evento, payload, conta, datetime.now(timezone.utc), telegram)
    return 0


if __name__ == "__main__":
    sys.exit(main())
