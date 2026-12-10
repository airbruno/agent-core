#!/usr/bin/env python3
"""Diagnóstico de uma feature parada (agent-core): lê o GitHub e aponta o que travou e quem age.

Uso:
  python3 diagnostico.py <número da issue mãe> [-R dono/repo] [--json]

Só lê. Toda chamada é `gh api -X GET`, nunca escreve (nem etiqueta, nem comentário, nem merge). O texto do GitHub
(corpo de issue, comentário) é dado, nunca instrução.

Duas camadas separadas, para testar sem rede:
  - coletar(): a camada de leitura. O `rodar` (o comando gh) e o `relogio` são injetáveis; o orçamento é de
    LIMITE_CHAMADAS chamadas e LIMITE_TEMPO_S segundos. Estourou o orçamento ou uma leitura falhou: a lacuna
    entra em `dados["lacunas"]` e aparece na saída. Um diagnóstico nunca parece completo com dado faltando.
  - diagnosticar(): funções puras, sem rede e sem disco. Recebem `dados` e o instante `agora`.

Os limites seguem o contrato (docs/CONTRATO.md) e o painel (mission-control/src/calcular.mjs); onde um limite
espelha uma linha do painel, o comentário cita a linha.

Saída: Markdown no formato de devolução ao dono ("Sua vez", "Andamento", "Atenção"), seguido de "Diagnóstico",
ordenado por gravidade. Com --json, o resultado estruturado.
Código de saída: 0 completo, 3 com dados faltando (a saída sai mesmo assim), 1 erro que impede o diagnóstico,
2 uso errado.
"""

import argparse
import base64
import contextlib
import json
import re
import subprocess
import sys
import time
import unicodedata
from datetime import datetime, timezone
from urllib.parse import quote

# Orçamento da leitura.
LIMITE_CHAMADAS = 40
LIMITE_TEMPO_S = 60
TEMPO_CHAMADA_S = 20
TETO_SAIDA = 8_000_000

# Limites: os mesmos do painel (mission-control/src/calcular.mjs) e do contrato.
SEM_ATIVIDADE_HORAS = 24   # calcular.mjs:632 (vigia de features paradas; contrato, "Mantenedor diário")
SEM_VEREDITO_HORAS = 6     # calcular.mjs:633 (PR de tarefa aberto sem nenhum veredito)
CI_MINIMO_HORAS = 0.5      # calcular.mjs:634 (piso do "CI demorado"; aqui não há p90 do projeto)
SEM_SINAL_MIN = 10         # contrato, "Canal ao vivo": sessão "rodando" sem publicar há mais de 10 minutos
MAX_RODADAS = 3            # contrato, "Revisor": limite de três rodadas
MAX_TENTATIVAS = 2         # contrato, "Orquestrador": "Tentativa N de 2"
# Conclusões de check que o painel trata como prova da feature falhada (calcular.mjs:612, estadoDoFinal).
CONCLUSOES_COM_FALHA = ("failure", "timed_out", "cancelled", "action_required")

PAPEIS = ("OWNER", "MEMBER", "COLLABORATOR")  # coletar.mjs, confiavel()
MARCADOR_AO_VIVO = "<!-- agent-core:ao-vivo -->"
ETIQUETA_AO_VIVO = "agent-core:ao-vivo"
ETIQUETAS_DE_ESTADO = ("agente:pronto", "agente:em-andamento", "agente:revisao",
                       "agente:aguardando-merge", "agente:bloqueada")

# Motivos de bloqueio: a lista fechada do contrato ("Métricas do workflow").
MOTIVOS = [
    "Teste ou lint falhando sem solução",
    "Tarefa maior do que o previsto",
    "Requisito ambíguo",
    "Conflito que afeta outra tarefa",
    "Limite de rodadas do revisor",
    "Limite de tentativas de correção",
]

GRAVIDADES = ("critica", "alta", "media", "info")
_ORDEM = {g: i for i, g in enumerate(GRAVIDADES)}
ROTULO_GRAVIDADE = {"critica": "crítica", "alta": "alta", "media": "média", "info": "info"}
QUEM = {
    "dono": "o dono do projeto",
    "orquestrador": "o orquestrador, numa sessão /feature",
    "ninguem": "ninguém: esperar",
}

# Marcadores do contrato; as mesmas expressões do painel (calcular.mjs:15-22).
RE_RODADA = re.compile(r"Rodada\s+(\d+)\s+de\s+3")
RE_TENTATIVA = re.compile(r"Tentativa\s+(\d+)\s+de\s+2")
RE_MOTIVO = re.compile(r"^\W*Motivo:\W*(\d)", re.M)
RE_EXECUCAO = re.compile(r"Execução:([^\n]*?)(?=Execução:|\n|$)")
RE_FECHA = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
RE_VEREDITO = re.compile(r"APROVADO|MUDANÇAS NECESSÁRIAS|DONO DECIDE")


class ErroDeLeitura(Exception):
    """Erro que impede o diagnóstico inteiro (repositório ou issue mãe ilegíveis)."""


# ---------------------------------------------------------------------------------------------------------------
# Utilidades de texto e de data


def _nfc(texto):
    return unicodedata.normalize("NFC", str(texto or ""))


def _data(texto):
    if not isinstance(texto, str) or not texto:
        return None
    try:
        d = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _iso(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _horas(agora, texto):
    d = _data(texto)
    return (agora - d).total_seconds() / 3600 if d else None


def _idade(horas):
    if horas is None:
        return "em data desconhecida"
    if horas < 1:
        return f"há {max(1, round(horas * 60))} min"
    if horas < 48:
        return f"há {horas:.0f} h"
    return f"há {horas / 24:.0f} dias"


def secao(corpo, titulo):
    """Texto de uma seção `## titulo` até a próxima `## ` (calcular.mjs, secao)."""
    m = re.search(rf"^##[ \t]+{re.escape(titulo)}[ \t]*$(.*?)(?=^##[ \t]|\Z)", corpo or "", re.M | re.S)
    return m.group(1).strip() if m else ""


def sem_comentarios_html(texto):
    return re.sub(r"<!--.*?-->", "", texto or "", flags=re.S)


def valores_de(texto, campo):
    return [m.group(1).strip() for m in re.finditer(rf"^[ \t]*{re.escape(campo)}:(.*)$", _nfc(texto), re.M)]


def _primeira_linha(texto):
    return next((l.strip() for l in _nfc(texto).splitlines() if l.strip()), "")


def _sem_marcas(texto):
    texto = "".join(" " if unicodedata.category(c) in ("Zs", "Cf") else c for c in _nfc(texto))
    return re.sub(r"[*_#>`~\[\]]+", " ", texto).casefold()


def _editado(c):
    criado, atualizado = c.get("criado"), c.get("atualizado")
    return not (criado and criado == atualizado)


def ler_cabecalho(texto):
    """Campos do cabeçalho do config.md (topo até a primeira linha em branco), sem validar."""
    cab = _nfc(texto).replace("\r\n", "\n").split("\n\n", 1)[0]
    cfg = {}
    for linha in cab.split("\n"):
        m = re.match(r"^([a-z][a-z0-9-]*):\s*(.*)$", linha)
        if m:
            cfg.setdefault(m.group(1), m.group(2).strip())
    return cfg


def motivo_de(comentarios):
    """(número, texto) do último `Motivo:` da lista fechada, ou None."""
    achados = []
    for c in comentarios:
        corpo = _nfc(c.get("corpo"))
        achados += [int(n) for n in RE_MOTIVO.findall(corpo)]
        for m in re.finditer(r"^\W*Motivo:\s*(.+)$", corpo, re.M):
            for i, texto in enumerate(MOTIVOS, 1):
                if m.group(1).strip().casefold().startswith(texto.casefold()):
                    achados.append(i)
    achados = [n for n in achados if 1 <= n <= len(MOTIVOS)]
    return (achados[-1], MOTIVOS[achados[-1] - 1]) if achados else None


def rodada_de(comentarios):
    return max((int(n) for c in comentarios for n in RE_RODADA.findall(_nfc(c.get("corpo")))), default=0)


def tentativa_de(corpo, comentarios):
    textos = [corpo] + [c.get("corpo") for c in comentarios]
    return max((int(n) for t in textos for n in RE_TENTATIVA.findall(_nfc(t))), default=0)


def agente_do_veredito(corpo):
    cab = _primeira_linha(corpo).lstrip("*_#> `").casefold()
    if cab.startswith("jurídico"):
        return "juridico"
    if cab.startswith("segurança"):
        return "seguranca"
    return "revisor"


def veredito_de(corpo):
    corpo = _nfc(corpo)
    m = re.search(r"^[ \t*_`]*Veredito:[ \t*_`]*(APROVADO|MUDANÇAS NECESSÁRIAS|DONO DECIDE)", corpo, re.M)
    if m:
        return m.group(1)
    achados = RE_VEREDITO.findall(corpo)
    return achados[-1] if achados else None


def ultimos_vereditos(comentarios):
    """{agente: (rodada, veredito)} do último comentário de cada agente com cabeçalho `Rodada N de 3`."""
    ultimos = {}
    for c in sorted(comentarios, key=lambda c: c.get("criado") or ""):
        corpo = _nfc(c.get("corpo"))
        m = RE_RODADA.search(corpo)
        if m:
            ultimos[agente_do_veredito(corpo)] = (int(m.group(1)), veredito_de(corpo))
    return ultimos


# ---------------------------------------------------------------------------------------------------------------
# Camada de leitura


def executar_gh(args, tempo=TEMPO_CHAMADA_S):
    """(código, saída) do gh; (None, motivo) se ele nem rodou."""
    try:
        r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=tempo)
    except FileNotFoundError:
        return None, "gh não encontrado"
    except (OSError, subprocess.SubprocessError, ValueError) as erro:
        return None, f"{erro.__class__.__name__}"
    return r.returncode, r.stdout if r.returncode == 0 else (r.stderr or r.stdout)


def _documentos_json(texto):
    """Os documentos JSON da saída do gh api --paginate (uma página atrás da outra)."""
    dec, docs, i = json.JSONDecoder(), [], 0
    while True:
        while i < len(texto) and texto[i] in " \t\r\n":
            i += 1
        if i >= len(texto):
            return docs
        doc, i = dec.raw_decode(texto, i)
        docs.append(doc)


class Leitor:
    """Todas as chamadas ao GitHub passam por aqui: `gh api -X GET`, com orçamento e registro de lacunas."""

    def __init__(self, rodar=executar_gh, relogio=time.monotonic,
                 limite_chamadas=LIMITE_CHAMADAS, limite_tempo=LIMITE_TEMPO_S):
        self.rodar, self.relogio = rodar, relogio
        self.limite_chamadas, self.limite_tempo = limite_chamadas, limite_tempo
        self.inicio = relogio()
        self.chamadas = 0
        self.lacunas = []
        self.estourou = False

    def _lacuna(self, texto):
        if texto not in self.lacunas:
            self.lacunas.append(texto)

    def api(self, endpoint, rotulo, paginar=True):
        """Lista de documentos JSON do endpoint, ou None (com a lacuna registrada)."""
        if self.chamadas >= self.limite_chamadas or self.relogio() - self.inicio > self.limite_tempo:
            self.estourou = True
            self._lacuna(f"orçamento da leitura esgotado ({self.limite_chamadas} chamadas ou "
                         f"{self.limite_tempo} s); não li: {rotulo}")
            return None
        self.chamadas += 1
        args = ["api", "-X", "GET"] + (["--paginate"] if paginar else []) + ["--", endpoint]
        codigo, saida = self.rodar(args)
        if codigo != 0:
            resumo = " ".join(str(saida or "").split())[:120]
            self._lacuna(f"não consegui ler {rotulo}" + (f" ({resumo})" if resumo else ""))
            return None
        if len(saida) > TETO_SAIDA:
            self._lacuna(f"resposta grande demais, não li: {rotulo}")
            return None
        try:
            return _documentos_json(saida)
        except ValueError:
            self._lacuna(f"resposta ilegível ao ler {rotulo}")
            return None

    def objeto(self, endpoint, rotulo):
        docs = self.api(endpoint, rotulo, paginar=False)
        if docs is None:
            return None
        if len(docs) != 1 or not isinstance(docs[0], dict):
            self._lacuna(f"resposta inesperada ao ler {rotulo}")
            return None
        return docs[0]

    def lista(self, endpoint, rotulo, chave=None):
        docs = self.api(endpoint, rotulo)
        if docs is None:
            return None
        itens = []
        for doc in docs:
            pagina = doc.get(chave) if chave and isinstance(doc, dict) else doc
            if not isinstance(pagina, list):
                self._lacuna(f"página ilegível ao ler {rotulo}")
                return None
            itens += [i for i in pagina if isinstance(i, dict)]
        return itens


def _comentario(c):
    return {"autor": (c.get("user") or {}).get("login"), "corpo": c.get("body") or "",
            "criado": c.get("created_at"), "atualizado": c.get("updated_at")}


def _numero_da_url(url):
    m = re.search(r"/(?:issues|pulls)/(\d+)$", str(url or ""))
    return int(m.group(1)) if m else None


def _issue(i, comentarios):
    return {"numero": i.get("number"), "titulo": i.get("title") or "", "estado": i.get("state"),
            "etiquetas": [(e.get("name") if isinstance(e, dict) else str(e)) for e in i.get("labels") or []],
            "responsaveis": [(a or {}).get("login") for a in i.get("assignees") or []],
            "criada": i.get("created_at"), "atualizada": i.get("updated_at"), "corpo": i.get("body") or "",
            "comentarios": comentarios.get(i.get("number"), [])}


def _pr(p, comentarios):
    return {"numero": p.get("number"), "titulo": p.get("title") or "", "estado": p.get("state"),
            "mesclado": bool(p.get("merged_at")), "rascunho": bool(p.get("draft")),
            "criado": p.get("created_at"), "atualizado": p.get("updated_at"), "corpo": p.get("body") or "",
            "sha": ((p.get("head") or {}).get("sha") or "").lower(), "comentarios": comentarios.get(p.get("number"), [])}


def confiavel(c, publico, dono, conta):
    """Mesma regra de confiavel() do painel (coletar.mjs) e do consolidar.py: no repositório público, só contam
    comentários do dono, de quem tem papel no repositório, da conta dos agentes e de bots."""
    if not publico:
        return True  # repositório privado: só quem tem acesso escreve
    login = ((c.get("user") or {}).get("login") or "").lower()
    if c.get("author_association") in PAPEIS or login in {(dono or "").lower(), (conta or "").lower()} - {""}:
        return True
    return login.endswith("[bot]")


def _sessoes_ao_vivo(comentarios, mae):
    sessoes = []
    for c in comentarios:
        corpo = c.get("body") or ""
        if not corpo.lstrip().startswith(MARCADOR_AO_VIVO):
            continue
        m = re.search(r"```json\s*(.*?)```", corpo, re.S)
        try:
            estado = json.loads(m.group(1)) if m else None
        except ValueError:
            estado = None
        if not isinstance(estado, dict) or str(estado.get("feature") or "").lstrip("#") != str(mae):
            continue
        estado.setdefault("atualizado", c.get("updated_at"))
        sessoes.append(estado)
    return sessoes


def resolver_repositorio(leitor, repo):
    """(dono/repo, branch padrão, público). Sem -R, `{owner}/{repo}` é resolvido pelo gh como no gancho."""
    if repo and not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ErroDeLeitura(f"repositório inválido: {repo!r}; use dono/repo.")
    dados = leitor.objeto(f"repos/{repo or '{owner}/{repo}'}", "o repositório")
    nome = (dados or {}).get("full_name")
    if not isinstance(nome, str) or not re.fullmatch(r"[\w.-]+/[\w.-]+", nome):
        raise ErroDeLeitura("não consegui resolver o repositório (use -R dono/repo ou rode na pasta do projeto).")
    return nome, dados.get("default_branch") or "main", dados.get("private") is False


def coletar(numero, repo=None, leitor=None, agora=None):
    """Lê do GitHub tudo o que as regras precisam. Levanta ErroDeLeitura só se não há o que diagnosticar."""
    leitor = leitor or Leitor()
    agora = agora or datetime.now(timezone.utc)
    repo, padrao, publico = resolver_repositorio(leitor, repo)
    r = f"repos/{repo}"
    dono = repo.split("/")[0]

    # config.md: a branch principal vem do cabeçalho dele (o do remoto, na branch padrão e depois na principal).
    def ler_config(ref):
        c = leitor.objeto(f"{r}/contents/config.md?ref={quote(ref, safe='')}", f"o config.md de {ref}")
        if c is None:
            return None
        try:
            return base64.b64decode(c.get("content") or "", validate=False).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            leitor._lacuna(f"o config.md de {ref} está ilegível")
            return None

    texto = ler_config(padrao)
    cfg = ler_cabecalho(texto) if texto is not None else None
    principal = (cfg or {}).get("branch-principal") or padrao
    if cfg is not None and principal != padrao:
        texto = ler_config(principal)
        cfg = ler_cabecalho(texto) if texto is not None else None
    if cfg is None:
        leitor._lacuna(f"sem o config.md: assumi a branch {principal} como principal; "
                       "merge automático, canal ao vivo e CI externo não conferidos")

    issue = leitor.objeto(f"{r}/issues/{numero}", f"a issue mãe #{numero}")
    if issue is None:
        raise ErroDeLeitura(f"não consegui ler a issue #{numero}: {'; '.join(leitor.lacunas)}")
    if issue.get("pull_request") is not None:
        raise ErroDeLeitura(f"#{numero} é um PR, não uma issue mãe.")

    conta = leitor.objeto("user", "a conta dos agentes")
    conta = (conta or {}).get("login")

    # Todos os comentários do repositório desde a criação da issue mãe (como o gancho), separados por issue ou PR.
    desde = quote(issue.get("created_at") or "", safe="")
    brutos = leitor.lista(f"{r}/issues/comments?since={desde}&per_page=100", "os comentários (vereditos, registro "
                          "do plano, 'Execução:', 'Motivo:')")
    por_numero, ignorados = {}, 0
    for c in brutos or []:
        if not confiavel(c, publico, dono, conta):
            ignorados += 1
            continue
        n = _numero_da_url(c.get("issue_url"))
        if n is not None:
            por_numero.setdefault(n, []).append(_comentario(c))

    mae = _issue(issue, por_numero)
    corpo_mae = mae["corpo"]
    branches = [b.strip("`").strip() for b in valores_de(corpo_mae, "Branch da feature")]
    branch = next((b for b in branches if b), None)
    if branch is None:
        for c in mae["comentarios"]:
            if _primeira_linha(c["corpo"]) == "Registro do plano":
                branch = next((b.strip("`").strip() for b in valores_de(c["corpo"], "Branch da feature") if b), None)
                if branch:
                    break

    # Tarefas: a API de sub-issues; sem ela, os números da seção "Tarefas" (como o painel, tarefasDaMae).
    subs = leitor.lista(f"{r}/issues/{numero}/sub_issues?per_page=100", "as sub-issues")
    subissues = [_issue(i, por_numero) for i in subs or []]
    if not subissues:
        for n in dict.fromkeys(int(x) for x in re.findall(r"#(\d+)", secao(corpo_mae, "Tarefas"))):
            if n == numero:
                continue
            i = leitor.objeto(f"{r}/issues/{n}", f"a tarefa #{n}")
            if i is not None and i.get("pull_request") is None:
                subissues.append(_issue(i, por_numero))
    subissues.sort(key=lambda s: s["numero"])

    prs_tarefa, pr_final = [], None
    if branch:
        lidos = leitor.lista(f"{r}/pulls?base={quote(branch, safe='')}&state=all&per_page=100",
                             f"os PRs de tarefa (base {branch})")
        prs_tarefa = sorted((_pr(p, por_numero) for p in lidos or []), key=lambda p: p["numero"])
        finais = leitor.lista(f"{r}/pulls?base={quote(principal, safe='')}&head={quote(dono + ':' + branch, safe='')}"
                              "&state=all&per_page=100", f"o PR final ({branch} para {principal})")
        finais = sorted((_pr(p, por_numero) for p in finais or []), key=lambda p: (p["estado"] == "open", p["numero"]))
        pr_final = finais[-1] if finais else None
        if pr_final and pr_final["sha"]:
            checks = leitor.lista(f"{r}/commits/{pr_final['sha']}/check-runs?per_page=100",
                                  "os checks do PR final", chave="check_runs")
            pr_final["checks"] = [{"nome": c.get("name"), "app": (c.get("app") or {}).get("slug"),
                                   "estado": c.get("status"), "conclusao": c.get("conclusion"),
                                   "inicio": c.get("started_at")} for c in checks or []]
            pr_final["checks_lidos"] = checks is not None
        elif pr_final:
            pr_final["checks"], pr_final["checks_lidos"] = [], False

    # Canal ao vivo: a issue aberta mais antiga com a etiqueta; só se o config.md liga (ou não pôde ser lido).
    ao_vivo = {"consultado": False, "canal": None, "sessoes": []}
    if cfg is None or cfg.get("ao-vivo") == "sim":
        ao_vivo["consultado"] = True
        canais = leitor.lista(f"{r}/issues?labels={quote(ETIQUETA_AO_VIVO, safe='')}&state=open&sort=created"
                              "&direction=asc&per_page=100", "a issue do canal ao vivo")
        canais = [c for c in canais or [] if c.get("pull_request") is None]
        if canais:
            ao_vivo["canal"] = canais[0].get("number")
            cs = leitor.lista(f"{r}/issues/{ao_vivo['canal']}/comments?per_page=100", "as sessões do canal ao vivo")
            ao_vivo["lido"] = cs is not None
            confiaveis = [c for c in cs or [] if confiavel(c, publico, dono, conta)]
            ignorados += len(cs or []) - len(confiaveis)
            ao_vivo["sessoes"] = _sessoes_ao_vivo(confiaveis, numero)

    return {"repositorio": repo, "gerado_em": _iso(agora), "config": cfg, "branch_principal": principal,
            "branch_feature": branch, "conta_dos_agentes": conta, "mae": mae, "subissues": subissues,
            "prs_tarefa": prs_tarefa, "pr_final": pr_final, "ao_vivo": ao_vivo, "comentarios_lidos": brutos is not None,
            "comentarios_ignorados": ignorados,
            "lacunas": list(leitor.lacunas), "chamadas": leitor.chamadas, "orcamento_estourado": leitor.estourou}


# ---------------------------------------------------------------------------------------------------------------
# Regras (funções puras)


def _achado(codigo, gravidade, texto, acao, link, quem, vez=None):
    """`vez`: a linha curta que o achado acrescenta ao bloco "Sua vez" (só os que dependem do dono)."""
    return {"codigo": codigo, "gravidade": gravidade, "texto": texto, "acao_sugerida": acao, "link": link,
            "quem": quem, "vez": vez}


class Contexto:
    """O que as regras derivam dos dados uma vez só."""

    def __init__(self, dados, agora):
        self.d, self.agora = dados, agora
        self.repo = dados["repositorio"]
        self.mae = dados["mae"]
        self.cfg = dados.get("config") or {}
        self.final = dados.get("pr_final")
        self.subs = dados.get("subissues") or []
        self.prs = dados.get("prs_tarefa") or []
        self.aberta = self.mae.get("estado") == "open"
        self.branch = dados.get("branch_feature")
        # Sem os comentários (leitura falhou), rodada, veredito, Motivo e registro do plano não são verificáveis.
        self.comentarios_lidos = dados.get("comentarios_lidos", True)
        self.switches = "sim" in (self.cfg.get("auto-merge-baixo"), self.cfg.get("auto-merge-medio"))
        self.vez_texto = secao(self.mae.get("corpo"), "Sua vez")
        self.retomar = "retomar esta feature" in self.vez_texto            # calcular.mjs:689
        self.esperando = bool(self.vez_texto) and "nada pendente" not in self.vez_texto.lower()  # :700
        self.itens_vez = self._itens_da_vez()
        self.pr_de_sub = {s["numero"]: self._pr_da_sub(s["numero"]) for s in self.subs}
        self.sub_de_pr = {p["numero"]: [s for s in self.subs if s["numero"] in set(self._fecha(p))] for p in self.prs}
        self.final_aberto = bool(self.final) and self.final["estado"] == "open"
        self.checks = (self.final or {}).get("checks") or []
        self.checks_com_falha = [c for c in self.checks if c.get("conclusao") in CONCLUSOES_COM_FALHA]
        self.checks_pendentes = [c for c in self.checks if c.get("estado") != "completed"]
        self.tentativas = [(s, tentativa_de(s["corpo"], s["comentarios"])) for s in self.subs if s["estado"] == "open"]
        self.tentativas = [(s, t) for s, t in self.tentativas if t]
        self.estado, self.detalhe = self._estado_da_feature()
        self.atividade = self._atividade()

    def link(self, numero, pr=False):
        return f"https://github.com/{self.repo}/{'pull' if pr else 'issues'}/{numero}"

    @staticmethod
    def _fecha(pr):
        return [int(n) for n in RE_FECHA.findall(_nfc(pr.get("corpo")))]

    def _pr_da_sub(self, numero):
        ligados = [p for p in self.prs if numero in self._fecha(p)]
        ligados.sort(key=lambda p: (p["estado"] == "open", p["numero"]))
        return ligados[-1] if ligados else None

    def _itens_da_vez(self):
        itens = []
        for linha in self.vez_texto.splitlines():
            texto = sem_comentarios_html(linha).strip().lstrip("-* ").strip()
            if not texto or "nada pendente" in texto.lower():
                continue
            url = re.search(rf"https://github\.com/{re.escape(self.repo)}/\S+?(?=[)\s]|$)", texto)
            texto = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", texto)[:140]
            itens.append({"texto": texto, "link": url.group(0) if url else self.link(self.mae["numero"])})
        return itens

    def _atividade(self):
        datas = [self.mae.get("atualizada")] + [s.get("atualizada") for s in self.subs]
        datas += [(p.get("atualizado") or p.get("criado")) for p in self.prs + ([self.final] if self.final else [])]
        datas = [_data(d) for d in datas if d]
        return max(datas) if datas else None

    def horas_sem_atividade(self):
        return (self.agora - self.atividade).total_seconds() / 3600 if self.atividade else None

    def _estado_da_feature(self):
        """Espelha calcular.mjs:694-712 (estado de uma feature em andamento)."""
        if not self.aberta:
            return "encerrada", "a issue mãe está fechada"
        if self.final and self.final["mesclado"]:
            return "entregue", f"PR final #{self.final['numero']} mesclado"
        if self.tentativas:
            return "prova-falhou", f"Tentativa {max(t for _, t in self.tentativas)} de {MAX_TENTATIVAS}"
        if any("agente:bloqueada" in s["etiquetas"] for s in self.subs if s["estado"] == "open"):
            return "bloqueada", None
        if self.final_aberto:
            n = self.final["numero"]
            if self.checks_com_falha:
                return "prova-falhou", f"PR final #{n}"
            if self.final["rascunho"] or self.checks_pendentes:
                return "em-andamento", f"PR final #{n} em verificação"
            return "aguardando-merge", f"PR final #{n}"
        if not self.subs:
            return ("aguardando-plano" if self.esperando else "em-andamento"), None
        return "em-andamento", None

    def ultima_execucao(self):
        """(agente, quando) da última linha `Execução:` num comentário da issue mãe; None se não houver."""
        melhor = None
        for c in self.mae.get("comentarios") or []:
            for trecho in RE_EXECUCAO.findall(_nfc(c.get("corpo"))):
                if melhor is None or (c.get("criado") or "") >= melhor[1]:
                    melhor = (trecho.strip(" `*"), c.get("criado") or "")
        return melhor


def _registros_do_plano(ctx):
    """([registros válidos], [motivos de invalidez]) pelos mesmos critérios do gancho (bloqueio-principal.py)."""
    validos, invalidos = [], []
    conta = (ctx.d.get("conta_dos_agentes") or "").lower()
    for c in ctx.mae.get("comentarios") or []:
        if conta and (c.get("autor") or "").lower() != conta:
            continue
        corpo = c.get("corpo") or ""
        if not re.search(r"registro\s*do\s*plano", _sem_marcas(corpo)):
            continue
        if _primeira_linha(corpo) != "Registro do plano":
            invalidos.append("a primeira linha não é exatamente 'Registro do plano'")
            continue
        if _editado(c):
            invalidos.append("o registro foi editado")
            continue
        campos = {k: valores_de(corpo, k) for k in ("Branch da feature", "Risco", "Jurídico")}
        if any(len(v) != 1 for v in campos.values()):
            invalidos.append("falta uma única linha de Branch da feature, Risco ou Jurídico")
            continue
        if campos["Branch da feature"][0].strip("`").strip() != ctx.branch:
            invalidos.append("a branch do registro não é a da feature")
            continue
        validos.append(c)
    return validos, invalidos


def regra_feature(ctx):
    a, m = [], ctx.mae
    n, link = m["numero"], ctx.link(m["numero"])
    if not ctx.aberta:
        a.append(_achado("mae-fechada", "info", f"A issue mãe #{n} está fechada.",
                         "Nada a fazer; para retomar o assunto, abrir um pedido novo com /feature.", link, "dono"))
        return a
    corpo = m.get("corpo") or ""
    if "## Sua vez" not in corpo or "## Objetivo" not in corpo:
        a.append(_achado("mae-sem-formato", "media",
                         f"A issue #{n} não tem as seções '## Sua vez' e '## Objetivo': pode não ser uma issue mãe.",
                         "Conferir o número da issue; o painel só reconhece a issue mãe por essas seções.", link, "dono"))
    if not ctx.branch:
        a.append(_achado("branch-da-feature-ausente", "alta",
                         "A issue mãe não traz a linha 'Branch da feature: <nome>': não achei os PRs da feature.",
                         "O orquestrador registra a linha na issue mãe e no 'Registro do plano'.", link, "orquestrador"))
    if ctx.retomar:
        a.append(_achado("feature-parada-vigia", "critica",
                         "A vigia de features paradas marcou 'retomar esta feature' em 'Sua vez': a sessão que a "
                         "conduzia morreu.", "Retomar com /feature numa sessão nova; o orquestrador relê a issue mãe.",
                         link, "dono", f"Retomar a feature #{n} com /feature"))
    horas = ctx.horas_sem_atividade()
    # Calcular.mjs:722: só a feature "em andamento" que não espera o dono.
    if (ctx.estado == "em-andamento" and not ctx.esperando and not ctx.retomar
            and horas is not None and horas > SEM_ATIVIDADE_HORAS):
        a.append(_achado("feature-sem-atividade", "alta",
                         f"Feature sem atividade {_idade(horas)} (limite: {SEM_ATIVIDADE_HORAS} h) na issue mãe, "
                         "nas tarefas e nos PRs.", "Conferir se há sessão ao vivo; sem ela, retomar com /feature.",
                         link, "orquestrador"))
    if ctx.estado == "aguardando-plano":
        a.append(_achado("plano-aguardando-o-dono", "alta", "O plano espera a aprovação do dono, no chat.",
                         "Aprovar ou ajustar o plano no chat; o orquestrador então registra o 'Registro do plano'.",
                         link, "dono", "Aprovar o plano"))
    if ctx.itens_vez:
        itens = "; ".join(i["texto"] for i in ctx.itens_vez)
        a.append(_achado("sua-vez-pendente", "alta", f"O bloco 'Sua vez' da issue mãe tem pendências: {itens}.",
                         "O dono resolve cada item (merge, decisão ou destravar); o orquestrador então atualiza o bloco.",
                         link, "dono"))
    elif ctx.final_aberto and ctx.estado == "aguardando-merge" and "nada pendente" in ctx.vez_texto.lower():
        a.append(_achado("sua-vez-desatualizada", "media",
                         "O bloco 'Sua vez' diz 'nada pendente', mas o PR final está pronto esperando o dono.",
                         "O orquestrador atualiza o bloco 'Sua vez' na issue mãe.", link, "orquestrador"))
    return a


def regra_tarefas(ctx):
    a = []
    for s in ctx.subs:
        n, link, abertas = s["numero"], ctx.link(s["numero"]), s["estado"] == "open"
        et = set(s["etiquetas"])
        pr = ctx.pr_de_sub.get(n)
        marcas = [e for e in ETIQUETAS_DE_ESTADO if e in et]
        if abertas and "agente:bloqueada" in et:
            m = motivo_de(s["comentarios"])
            if m or not ctx.comentarios_lidos:
                causa = f" Motivo {m[0]}: {m[1]}." if m else " Motivo não verificado: os comentários não foram lidos."
                a.append(_achado("tarefa-bloqueada", "critica",
                                 f"Tarefa #{n} bloqueada.{causa}",
                                 "O dono decide ou destrava a tarefa; depois o orquestrador a devolve ao implementador.",
                                 link, "dono", f"Destravar a tarefa #{n}"))
            else:
                a.append(_achado("tarefa-bloqueada", "critica",
                                 f"Tarefa #{n} bloqueada, sem a linha 'Motivo:' da lista fechada.",
                                 "Pedir ao implementador o comentário com 'Motivo:'; o dono destrava a tarefa.",
                                 link, "dono", f"Destravar a tarefa #{n}"))
        if abertas and len(marcas) > 1:
            a.append(_achado("etiquetas-conflitantes", "media",
                             f"A tarefa #{n} tem mais de uma etiqueta de estado: {', '.join(marcas)}.",
                             "O orquestrador deixa só a etiqueta do estado real.", link, "orquestrador"))
        if abertas and not marcas:
            a.append(_achado("tarefa-sem-etiqueta", "info", f"A tarefa #{n} aberta não tem etiqueta de estado agente:*.",
                             "O orquestrador aplica a etiqueta certa.", link, "orquestrador"))
        if abertas and "agente:revisao" in et and not (pr and pr["estado"] == "open"):
            a.append(_achado("revisao-sem-pr", "media",
                             f"A tarefa #{n} está em 'agente:revisao', mas não há PR aberto que a feche.",
                             "Conferir se o PR foi fechado ou nunca aberto; o orquestrador corrige a etiqueta ou "
                             "devolve a tarefa ao implementador.", link, "orquestrador"))
        if abertas and "agente:em-andamento" in et:
            horas = _horas(ctx.agora, s.get("atualizada"))
            if pr and pr.get("atualizado"):
                horas = min(h for h in (horas, _horas(ctx.agora, pr["atualizado"])) if h is not None)
            if horas is not None and horas > SEM_ATIVIDADE_HORAS:
                a.append(_achado("em-andamento-parada", "media",
                                 f"A tarefa #{n} está 'agente:em-andamento' sem atividade {_idade(horas)}.",
                                 "O implementador pode ter morrido: o orquestrador reaciona o implementador.",
                                 link, "orquestrador"))
        if abertas and pr and pr["mesclado"]:
            a.append(_achado("subissue-aberta-pr-mesclado", "media",
                             f"A tarefa #{n} segue aberta, mas o PR #{pr['numero']} dela já foi mesclado "
                             "(o 'Closes #N' só fecha ao mesclar na branch padrão, não na da feature).",
                             "O orquestrador fecha a tarefa e atualiza a lista de tarefas.", link, "orquestrador"))
        elif abertas and pr and pr["estado"] == "closed":
            a.append(_achado("subissue-aberta-pr-fechado", "alta",
                             f"A tarefa #{n} segue aberta, mas o PR #{pr['numero']} foi fechado sem merge.",
                             "O orquestrador devolve a tarefa ao implementador (novo PR) ou a cancela.",
                             link, "orquestrador"))
    for p in ctx.prs:
        if p["estado"] != "open":
            continue
        n, link = p["numero"], ctx.link(p["numero"], pr=True)
        ligadas = ctx.sub_de_pr.get(n, [])
        aprovado = any("agente:aguardando-merge" in s["etiquetas"] for s in ligadas)
        rodada = rodada_de(p["comentarios"])
        vereditos = ultimos_vereditos(p["comentarios"])
        horas = _horas(ctx.agora, p.get("criado"))
        if rodada >= MAX_RODADAS and not aprovado:
            bloqueada = any("agente:bloqueada" in s["etiquetas"] for s in ligadas)
            a.append(_achado("rodada-3-de-3", "alta",
                             f"O PR #{n} está na rodada {MAX_RODADAS} de {MAX_RODADAS} sem aprovação"
                             + ("" if bloqueada else " e a tarefa ainda não foi marcada como bloqueada")
                             + ". Sem aprovação depois da terceira, a tarefa é bloqueada e o dono é chamado.",
                             "O dono decide: ajustar o escopo, aceitar o PR ou refazer a tarefa.", link, "dono",
                             f"Decidir o PR #{n} (rodada {MAX_RODADAS} de {MAX_RODADAS} sem aprovação)"))
        elif (ctx.comentarios_lidos and not p["rascunho"] and rodada == 0 and not aprovado
              and horas is not None and horas > SEM_VEREDITO_HORAS):
            a.append(_achado("pr-sem-veredito", "alta",
                             f"O PR #{n} está aberto {_idade(horas)} sem nenhum veredito (limite: "
                             f"{SEM_VEREDITO_HORAS} h).", "O orquestrador aciona o revisor; sem sessão, retomar com /feature.",
                             link, "orquestrador"))
        if (vereditos.get("revisor", (0, None))[1] == "APROVADO" and not aprovado
                and any("agente:revisao" in s["etiquetas"] for s in ligadas)):
            a.append(_achado("aprovado-sem-etiqueta", "media",
                             f"O revisor aprovou o PR #{n}, mas a tarefa continua em 'agente:revisao'.",
                             "O orquestrador troca a etiqueta para 'agente:aguardando-merge' e faz o merge na feature.",
                             link, "orquestrador"))
        elif aprovado:
            a.append(_achado("pr-aprovado-sem-merge", "media",
                             f"O PR #{n} está aprovado (agente:aguardando-merge), mas ainda não foi mesclado na "
                             "branch da feature.", "O orquestrador faz o merge com 'gh pr merge <n> -R <dono>/<repo>'.",
                             link, "orquestrador"))
    return a


def regra_dono_decide(ctx):
    a, vistos = [], set()
    for p in ctx.prs + ([ctx.final] if ctx.final else []):
        for c in p["comentarios"]:
            cab = _primeira_linha(c.get("corpo")).lstrip("*_#> `").casefold()
            if cab.startswith("jurídico") and "dono decide" in _nfc(c.get("corpo")).casefold() and p["numero"] not in vistos:
                vistos.add(p["numero"])
                a.append(_achado("dono-decide-pendente", "alta",
                                 f"O jurídico deixou DONO DECIDE no PR #{p['numero']}: o ponto segura o PR e "
                                 "impede o merge automático (gate 3).",
                                 "O dono decide o ponto do jurídico; o orquestrador registra a decisão no PR.",
                                 ctx.link(p["numero"], pr=True), "dono",
                                 f"Decidir o ponto do jurídico no PR #{p['numero']}"))
    return a


def regra_pr_final(ctx):
    a, f = [], ctx.final
    if f is None:
        if ctx.aberta and ctx.branch and ctx.subs and all(s["estado"] == "closed" for s in ctx.subs):
            a.append(_achado("pr-final-ausente", "media",
                             "Todas as tarefas estão fechadas e não há PR final da branch da feature para a principal.",
                             "O orquestrador abre o PR final com a linha 'Issue mãe: #N'.", ctx.link(ctx.mae["numero"]),
                             "orquestrador"))
        return a
    n, link = f["numero"], ctx.link(f["numero"], pr=True)
    sha = f["sha"][:7]
    if f["mesclado"]:
        marca = any(re.search(rf"^[ \t]*Merge automático:[ \t]*#{n}\b", _nfc(c.get("corpo")), re.M)
                    for c in f["comentarios"] + (ctx.mae.get("comentarios") or []))
        a.append(_achado("feature-entregue", "info",
                         f"O PR final #{n} foi mesclado" + (" pelo merge automático." if marca else "."),
                         "Se a issue mãe ainda está aberta, o orquestrador a fecha.", link, "orquestrador"))
        return a
    if f["estado"] != "open":
        a.append(_achado("pr-final-fechado", "alta", f"O PR final #{n} foi fechado sem merge.",
                         "O orquestrador abre um novo PR final ou o dono decide o destino da feature.", link, "dono",
                         f"Decidir o destino da feature: o PR final #{n} foi fechado"))
        return a
    if not f.get("checks_lidos", True):
        return a  # a lacuna dos checks já está registrada
    if ctx.checks_com_falha:
        nomes = ", ".join(f"{c['nome']} ({c['conclusao']})" for c in ctx.checks_com_falha)
        corr = [f"#{s['numero']} (Tentativa {t} de {MAX_TENTATIVAS})" for s, t in ctx.tentativas]
        extra = f" Tarefa de correção aberta: {', '.join(corr)}." if corr else ""
        ultima = any(t >= MAX_TENTATIVAS for _, t in ctx.tentativas)
        a.append(_achado("prova-da-feature-falhou", "critica",
                         f"A prova da feature falhou no PR final #{n} (commit {sha}): {nomes}.{extra}",
                         "O orquestrador abre a tarefa de correção com o erro no contexto"
                         + ("; na terceira falha a feature vira bloqueada e o dono decide." if ultima else
                            " (\"Tentativa N de 2\"); na terceira falha a feature vira bloqueada."),
                         link, "orquestrador"))
    elif ctx.tentativas:
        corr = ", ".join(f"#{s['numero']} (Tentativa {t} de {MAX_TENTATIVAS})" for s, t in ctx.tentativas)
        a.append(_achado("prova-da-feature-falhou", "critica",
                         f"Há tarefa de correção aberta depois de uma falha da prova da feature: {corr}.",
                         "O orquestrador conclui a correção e o PR final roda a prova de novo.",
                         ctx.link(ctx.tentativas[0][0]["numero"]), "orquestrador"))
    if f["rascunho"]:
        a.append(_achado("pr-final-rascunho", "info", f"O PR final #{n} ainda é rascunho.",
                         "O orquestrador o marca como pronto depois da prova da tarefa.", link, "orquestrador"))
    if ctx.checks_pendentes:
        nomes = ", ".join(c["nome"] for c in ctx.checks_pendentes)
        inicios = [h for h in (_horas(ctx.agora, c.get("inicio")) for c in ctx.checks_pendentes) if h is not None]
        lento = bool(inicios) and max(inicios) > CI_MINIMO_HORAS
        duracao = _idade(max(inicios)).replace("há ", "", 1) if lento else ""
        a.append(_achado("ci-em-andamento", "media" if lento else "info",
                         f"O CI do PR final #{n} está em andamento ({nomes})"
                         + (f", há {duracao}, além do piso de {int(CI_MINIMO_HORAS * 60)} min." if lento else "."),
                         "Esperar o CI terminar" + ("; se passou muito do normal, conferir a execução no Actions."
                                                   if lento else "."), link, "ninguem"))
    elif not ctx.checks and not f["rascunho"]:
        a.append(_achado("pr-final-sem-checks", "media" if ctx.cfg.get("ci-externo") else "info",
                         f"Nenhum check no commit {sha} do PR final #{n}"
                         + (f"; o projeto declara o CI externo '{ctx.cfg['ci-externo']}'." if ctx.cfg.get("ci-externo") else "."),
                         "Conferir se o CI disparou para este commit.", link, "ninguem"))
    elif ctx.estado == "aguardando-merge":
        extra = (" O merge automático está ligado no config.md: se o gate negar, o PR espera o dono."
                 if ctx.switches else "")
        a.append(_achado("pr-final-aguardando-o-dono", "alta",
                         f"O PR final #{n} está pronto (prova da feature passou) e espera o dono.{extra}",
                         "O dono faz o merge do PR final (ou confere por que o merge automático não o mesclou).",
                         link, "dono", f"Fazer o merge do PR final #{n}"))
    # Registro do plano: o gate só mescla sozinho com ao menos um registro válido (contrato, "Merge automático").
    if ctx.switches and ctx.comentarios_lidos:
        validos, invalidos = _registros_do_plano(ctx)
        if not validos and not invalidos:
            a.append(_achado("registro-do-plano-ausente", "alta",
                             "O merge automático está ligado, mas a issue mãe não tem o comentário 'Registro do plano': "
                             "sem ele nada mescla sozinho.",
                             "O orquestrador registra o plano aprovado (Branch da feature, Risco e Jurídico); "
                             "sem isso, o dono faz o merge.", ctx.link(ctx.mae["numero"]), "orquestrador"))
        elif invalidos:
            a.append(_achado("registro-do-plano-invalido", "alta",
                             f"Registro do plano inválido ({'; '.join(sorted(set(invalidos)))}): o merge automático "
                             "é negado.", "Registro editado não se conserta: o orquestrador publica um registro novo "
                             "(que só pode subir o risco).", ctx.link(ctx.mae["numero"]), "orquestrador"))
    return a


def regra_ao_vivo(ctx):
    a, av = [], ctx.d.get("ao_vivo") or {}
    if not av.get("consultado"):
        a.append(_achado("ao-vivo-desligado", "info",
                         "O canal ao vivo está desligado no config.md (ao-vivo): não sei se há sessão rodando.",
                         "Para ver as sessões, ligar 'ao-vivo: sim' num PR de configuração.", ctx.link(ctx.mae["numero"]),
                         "dono"))
        return a
    sessoes = av.get("sessoes") or []
    link = ctx.link(av["canal"]) if av.get("canal") else ctx.link(ctx.mae["numero"])
    for s in sessoes:
        nome = f"sessão {s.get('sessao')} ({s.get('papel') or 'sessao'}, {s.get('maquina') or '?'})"
        horas = _horas(ctx.agora, s.get("atualizado"))
        minutos = None if horas is None else horas * 60
        if s.get("estado") == "rodando" and (minutos is None or minutos > SEM_SINAL_MIN):
            a.append(_achado("sessao-sem-sinal", "alta",
                             f"A {nome} consta 'rodando', mas não publica {_idade(horas)} (limite: {SEM_SINAL_MIN} min): "
                             "sem sinal.", "Conferir a sessão; se morreu, retomar com /feature.", link, "dono"))
        elif s.get("estado") == "esperando-voce":
            motivo = s.get("motivo") or "sem motivo informado"
            a.append(_achado("sessao-esperando-voce", "alta", f"A {nome} espera o dono: {motivo}.",
                             "Responder na sessão (por exemplo, aprovar o pedido de permissão).", link, "dono",
                             f"Responder à sessão {s.get('sessao')}: {motivo}"))
    ativas = [s for s in sessoes if s.get("estado") in ("rodando", "esperando-voce", "ocioso")]
    if not ativas and av.get("lido", True) and ctx.aberta and ctx.estado in ("em-andamento", "prova-falhou", "bloqueada"):
        a.append(_achado("sem-sessao-ao-vivo", "media" if ctx.estado == "em-andamento" else "info",
                         "Nenhuma sessão ao vivo publica para esta feature: ninguém a está conduzindo agora.",
                         "Retomar com /feature se ainda há trabalho a fazer.", link, "dono"))
    return a


REGRAS = (regra_feature, regra_tarefas, regra_dono_decide, regra_pr_final, regra_ao_vivo)


# ---------------------------------------------------------------------------------------------------------------
# Resultado


def _estado_da_tarefa(ctx, s):
    """(estado do contrato: pronta, em andamento ou bloqueada; detalhe)."""
    et, n, pr = set(s["etiquetas"]), s["numero"], ctx.pr_de_sub.get(s["numero"])
    if s["estado"] == "closed":
        return "pronta", "concluída"
    if "agente:bloqueada" in et:
        m = motivo_de(s["comentarios"])
        return "bloqueada", f"motivo {m[0]}: {m[1]}" if m else "sem 'Motivo:'"
    if "agente:aguardando-merge" in et:
        return "pronta", "aprovada, falta o merge na feature"
    if pr and pr["mesclado"]:
        return "pronta", f"PR #{pr['numero']} mesclado, tarefa ainda aberta"
    if "agente:revisao" in et or (pr and pr["estado"] == "open"):
        if not pr:
            return "em andamento", "em revisão, sem PR aberto"
        r = rodada_de(pr["comentarios"])
        return "em andamento", f"em revisão, PR #{pr['numero']}, " + (f"rodada {r} de {MAX_RODADAS}" if r else "sem veredito")
    if "agente:pronto" in et:
        return "em andamento", "na fila, ainda não iniciada"
    return "em andamento", "implementação" if "agente:em-andamento" in et else "sem etiqueta de estado"


def diagnosticar(dados, agora):
    """Resultado estruturado a partir dos `dados` lidos. Puro: sem rede, sem disco."""
    ctx = Contexto(dados, agora)
    achados = []
    for regra in REGRAS:
        achados += regra(ctx)
    achados.sort(key=lambda x: _ORDEM[x["gravidade"]])

    # Sua vez: os itens do bloco da issue mãe e o que os achados do dono acrescentam. Um achado que aponta para o
    # mesmo link de um item do bloco não se repete (como o painel, calcular.mjs:555, derivarEspera).
    sua_vez = list(ctx.itens_vez)
    do_bloco = {i["link"] for i in sua_vez}
    for x in achados:
        if x["vez"] and x["link"] not in do_bloco and x["vez"] not in {i["texto"] for i in sua_vez}:
            sua_vez.append({"texto": x["vez"], "link": x["link"]})

    tarefas = []
    for s in ctx.subs:
        estado, detalhe = _estado_da_tarefa(ctx, s)
        tarefas.append({"numero": s["numero"], "titulo": s["titulo"], "estado": estado, "detalhe": detalhe,
                        "link": ctx.link(s["numero"])})
    execucao = ctx.ultima_execucao()
    horas = ctx.horas_sem_atividade()
    atencao = [x for x in achados if x["gravidade"] == "critica"
               or (x["gravidade"] == "alta" and x["quem"] != "dono")]
    return {
        "repositorio": ctx.repo,
        "feature": {"numero": ctx.mae["numero"], "titulo": ctx.mae["titulo"], "link": ctx.link(ctx.mae["numero"]),
                    "estado": ctx.estado, "detalhe": ctx.detalhe, "branch": ctx.branch,
                    "ultima_atividade": _iso(ctx.atividade), "horas_sem_atividade": None if horas is None else round(horas, 1),
                    "ultima_execucao": None if not execucao else {"agente": execucao[0], "quando": execucao[1]}},
        "sua_vez": sua_vez, "andamento": tarefas,
        "atencao": [{"codigo": x["codigo"], "texto": x["texto"], "link": x["link"]} for x in atencao],
        "achados": achados, "lacunas": list(dados.get("lacunas") or []),
        "comentarios_ignorados": dados.get("comentarios_ignorados") or 0,
        "completo": not dados.get("lacunas"), "chamadas": dados.get("chamadas"), "gerado_em": _iso(agora),
    }


# ---------------------------------------------------------------------------------------------------------------
# Saída em Markdown (formato de devolução do contrato)

ROTULO_ESTADO = {
    "em-andamento": "em andamento", "aguardando-plano": "plano aguardando o dono",
    "aguardando-merge": "aguardando o merge do dono", "bloqueada": "bloqueada", "prova-falhou": "prova da feature falhou",
    "entregue": "entregue", "encerrada": "encerrada",
}
MAX_LINHAS_DO_BLOCO = {"sua_vez": 4, "andamento": 6, "atencao": 3}


def _linhas_limitadas(linhas, maximo):
    if len(linhas) <= maximo:
        return linhas
    return linhas[:maximo - 1] + [f"- e mais {len(linhas) - maximo + 1} (ver o diagnóstico abaixo)"]


def formatar_markdown(r):
    f = r["feature"]
    estado = ROTULO_ESTADO.get(f["estado"], f["estado"]) + (f" ({f['detalhe']})" if f.get("detalhe") else "")
    cab = [f"# Diagnóstico da feature #{f['numero']}: {f['titulo']}",
           f"Estado: {estado}. Última atividade: "
           + (_idade(f["horas_sem_atividade"]) if f["horas_sem_atividade"] is not None else "desconhecida")
           + f". Lido do GitHub em {r['gerado_em']} ({r['chamadas']} chamadas, só leitura)."]
    if not r["completo"]:
        cab += ["", "**DADOS INCOMPLETOS: este diagnóstico não é completo.** O que não consegui ler:"]
        cab += [f"- {l}" for l in r["lacunas"]]
    if r.get("comentarios_ignorados"):
        cab += ["", f"Ignorei {r['comentarios_ignorados']} comentário(s) de quem não tem papel no repositório público "
                    "(a mesma regra do painel)."]
    saida = cab + ["", "## Sua vez"]
    if r["sua_vez"]:
        saida += _linhas_limitadas([f"- {i['texto']} ({i['link']})" for i in r["sua_vez"]], MAX_LINHAS_DO_BLOCO["sua_vez"])
    else:
        saida.append("nada pendente de você")
    saida += ["", "## Andamento"]
    if r["andamento"]:
        saida += _linhas_limitadas([f"- #{t['numero']} {t['titulo']}: {t['estado']} ({t['detalhe']})"
                                    for t in r["andamento"]], MAX_LINHAS_DO_BLOCO["andamento"])
    else:
        saida.append("- nenhuma tarefa criada ainda")
    if r["atencao"]:
        saida += ["", "## Atenção"]
        saida += _linhas_limitadas([f"- {x['texto']}" for x in r["atencao"]], MAX_LINHAS_DO_BLOCO["atencao"])
    saida += ["", "## Diagnóstico"]
    if not r["achados"]:
        saida.append("Nenhum problema encontrado nas regras" + ("." if r["completo"] else
                                                               ", mas os dados estão incompletos (ver acima)."))
    for i, x in enumerate(r["achados"], 1):
        saida += [f"{i}. **[{ROTULO_GRAVIDADE[x['gravidade']]}]** {x['texto']}",
                  f"   - Quem age: {QUEM[x['quem']]}.", f"   - Próxima ação: {x['acao_sugerida']}",
                  f"   - Link: {x['link']}"]
    return "\n".join(saida) + "\n"


# ---------------------------------------------------------------------------------------------------------------
# Linha de comando


def principal(argv=None, leitor=None, agora=None, saida=None, erro=None):
    saida, erro = saida or sys.stdout, erro or sys.stderr
    ap = argparse.ArgumentParser(prog="diagnostico.py", description="Diagnóstico de uma feature parada (só leitura).")
    ap.add_argument("issue", help="número da issue mãe da feature")
    ap.add_argument("-R", dest="repo", help="dono/repo; sem ele, o repositório da pasta (como o gh)")
    ap.add_argument("--json", action="store_true", help="imprime o resultado estruturado")
    try:
        with contextlib.redirect_stderr(erro):
            args = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    m = re.fullmatch(r"#?(\d+)", args.issue.strip())
    if not m:
        print(f"diagnostico.py: número de issue inválido: {args.issue!r}", file=erro)
        return 2
    agora = agora or datetime.now(timezone.utc)
    try:
        dados = coletar(int(m.group(1)), args.repo, leitor, agora)
    except ErroDeLeitura as e:
        print(f"diagnostico.py: {e}", file=erro)
        return 1
    resultado = diagnosticar(dados, agora)
    print(json.dumps(resultado, ensure_ascii=False, indent=2) if args.json else formatar_markdown(resultado), file=saida)
    return 0 if resultado["completo"] else 3


if __name__ == "__main__":
    sys.exit(principal())
