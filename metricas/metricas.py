#!/usr/bin/env python3
"""Script de métricas do agent-core.

Lê o GitHub dos projetos que seguem o contrato e gera o `metricas.json` que o
Mission Control mostra (formato em `mission-control/ESQUEMA.md`). Calcula sem
modelo: tudo sai de etiquetas, PRs, issues e dos marcadores fixos do contrato
("Rodada N de 3", "Tentativa N de 2", "Motivo:", "Execução: <agente>").

Projetos: os repositórios do dono que têm `config.md` na raiz com
`versao-agent-core`.

Uso:
  python3 metricas/metricas.py --saida metricas.json [--dono airbruno] [--fim AAAA-MM-DD]

Token: GH_TOKEN ou GITHUB_TOKEN; sem eles, `gh auth token`. Só faz leituras.
Só usa a biblioteca padrão.
"""

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, time, timedelta, timezone

ESQUEMA = 1
DIAS_PERIODO = 7
MARGEM_DIAS = 30  # quanto antes do período ainda se lê para achar rodadas, tentativas e criações
REPOSITORIO_VAULT = "knowledge-vault"

AGENTES = ["orquestrador", "revisor-de-plano", "implementador", "revisor", "juridico", "seguranca",
           "bibliotecario-de-consulta", "bibliotecario-de-registro", "mantenedor-diario"]

RE_RODADA = re.compile(r"Rodada\s+(\d+)\s+de\s+3")
RE_TENTATIVA = re.compile(r"Tentativa\s+(\d+)\s+de\s+2")
RE_MOTIVO = re.compile(r"^\W*Motivo:\W*(\d)", re.M)
RE_EXECUCAO = re.compile(r"^\W*Execução:\s*`?([a-z-]+)", re.M)
RE_FECHA = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.I)
RE_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class ErroMetricas(Exception):
    pass


# GitHub -------------------------------------------------------------------------


def token_padrao():
    for var in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(var):
            return os.environ[var]
    try:
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        r = None
    if r is None or r.returncode != 0 or not r.stdout.strip():
        raise ErroMetricas("sem token do GitHub: defina GH_TOKEN ou faça login no gh.")
    return r.stdout.strip()


class GitHub:
    def __init__(self, token, api="https://api.github.com", abrir=urllib.request.urlopen):
        self.token = token
        self.api = api.rstrip("/")
        self.abrir = abrir

    def _pedir(self, url):
        pedido = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "agent-core-metricas",
        })
        try:
            with self.abrir(pedido, timeout=60) as r:
                return json.loads(r.read().decode("utf-8") or "null"), r.headers.get("Link", "")
        except urllib.error.HTTPError as erro:
            if erro.code == 404:
                return None, ""
            raise ErroMetricas(f"GitHub respondeu {erro.code} em {url}")

    def url(self, caminho, params=None):
        q = f"?{urllib.parse.urlencode(params)}" if params else ""
        return f"{self.api}{caminho}{q}"

    def get(self, caminho, params=None):
        return self._pedir(self.url(caminho, params))[0]

    def paginar(self, caminho, params=None, parar=None):
        """Lê todas as páginas; `parar(item)` verdadeiro encerra a leitura."""
        params = {"per_page": 100, **(params or {})}
        url = self.url(caminho, params)
        itens = []
        while url:
            dados, link = self._pedir(url)
            if dados is None:
                break
            for item in dados:
                if parar and parar(item):
                    return itens
                itens.append(item)
            proxima = re.search(r'<([^>]+)>;\s*rel="next"', link or "")
            url = proxima.group(1) if proxima else None
        return itens


# Utilidades ---------------------------------------------------------------------


def data_hora(texto):
    return datetime.fromisoformat(texto.replace("Z", "+00:00")) if texto else None


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def secao(corpo, titulo):
    """Texto de uma seção '## titulo' até a próxima '## '."""
    m = re.search(rf"^##\s+{re.escape(titulo)}\s*$(.*?)(?=^##\s|\Z)", corpo or "", re.M | re.S)
    return m.group(1).strip() if m else ""


def ler_cabecalho_config(texto):
    cfg = {}
    for linha in texto.split("\n\n", 1)[0].splitlines():
        m = re.match(r"^([a-z][a-z0-9-]*):\s*(.*)$", linha)
        if m:
            cfg[m.group(1)] = m.group(2).strip()
    return cfg


def media(valores, casas=1):
    valores = [v for v in valores if v is not None]
    return round(sum(valores) / len(valores), casas) if valores else None


def horas(inicio, fim):
    return (fim - inicio).total_seconds() / 3600


def contar_nao_verificados(corpo):
    m = re.search(r"N[ãa]o verificad[oa][^:\n]*:\**\s*(.*)", corpo or "")
    if not m:
        return None
    texto = re.sub(r"<!--.*?-->", "", m.group(1)).strip(" .*")
    if not texto or re.fullmatch(r"(?i)nada|nenhum|nenhuma|-", texto):
        return 0
    return len([p for p in re.split(r";|,|\s+e\s+", texto) if p.strip()])


# Coleta -------------------------------------------------------------------------


def descobrir_projetos(gh, dono, lista=None):
    """Projetos do dono. Com `lista`, consulta só esses repositórios, um a um: sessões
    na nuvem só aceitam rotas por repositório e recusam /user/repos."""
    if lista:
        repos = [r for r in (gh.get(f"/repos/{dono}/{nome}") for nome in lista) if r]
    else:
        repos = gh.paginar("/user/repos", {"affiliation": "owner,collaborator", "sort": "full_name"})
    projetos = []
    for r in repos:
        if r["owner"]["login"] != dono or r.get("archived") or r.get("is_template"):
            continue
        conteudo = gh.get(f"/repos/{r['full_name']}/contents/config.md")
        if not conteudo or conteudo.get("encoding") != "base64":
            continue
        cfg = ler_cabecalho_config(base64.b64decode(conteudo["content"]).decode("utf-8"))
        if not cfg.get("versao-agent-core") or "<PREENCHER" in cfg.get("projeto", ""):
            continue
        ident = cfg.get("projeto", "")
        if not RE_ID.match(ident):
            ident = r["name"].lower()
        projetos.append({"id": ident, "repo": r["full_name"], "cfg": cfg})
    return sorted(projetos, key=lambda p: p["id"])


def coletar_projeto(gh, projeto, desde):
    repo = projeto["repo"]
    principal = projeto["cfg"].get("branch-principal", "main")
    desde_iso = iso(desde)

    brutas = {i["number"]: i for i in gh.paginar(f"/repos/{repo}/issues", {"state": "open"})}
    for i in gh.paginar(f"/repos/{repo}/issues", {"state": "all", "since": desde_iso}):
        brutas[i["number"]] = i
    issues = [{
        "numero": i["number"], "titulo": i["title"], "corpo": i.get("body") or "",
        "aberta": i["state"] == "open", "criada": data_hora(i["created_at"]),
        "fechada": data_hora(i.get("closed_at")), "atualizada": data_hora(i["updated_at"]),
        "etiquetas": [e["name"] for e in i.get("labels", [])], "link": i["html_url"],
    } for i in brutas.values() if "pull_request" not in i]

    prs = []
    for p in gh.paginar(f"/repos/{repo}/pulls", {"state": "all", "sort": "updated", "direction": "desc"},
                        parar=lambda p: p["state"] != "open" and data_hora(p["updated_at"]) < desde):
        prs.append({
            "numero": p["number"], "titulo": p["title"], "corpo": p.get("body") or "",
            "aberto": p["state"] == "open", "criado": data_hora(p["created_at"]),
            "mesclado": data_hora(p.get("merged_at")), "base": p["base"]["ref"],
            "sha": p["head"]["sha"], "link": p["html_url"],
            "tipo": "final" if p["base"]["ref"] == principal else "tarefa",
        })

    comentarios = {}
    for c in gh.paginar(f"/repos/{repo}/issues/comments", {"since": desde_iso, "sort": "created"}):
        numero = int(c["issue_url"].rstrip("/").rsplit("/", 1)[1])
        comentarios.setdefault(numero, []).append({"corpo": c.get("body") or "", "criado": data_hora(c["created_at"])})

    maes = [i for i in issues if eh_mae(i)]
    # PR para a principal só conta como PR final quando aponta para uma issue mãe;
    # os outros (de antes do agent-core ou fora do fluxo) ficam de fora.
    prs = [p for p in prs if p["tipo"] == "tarefa" or mae_do_final(p, maes)]
    finais = [p for p in prs if p["tipo"] == "final"]
    eventos = {}
    for numero in [p["numero"] for p in finais] + [m["numero"] for m in maes]:
        eventos[numero] = [{"evento": e["event"], "criado": data_hora(e["created_at"]),
                            "atribuido": (e.get("assignee") or {}).get("login")}
                           for e in gh.paginar(f"/repos/{repo}/issues/{numero}/events")]
    checks = {}
    if projeto["cfg"].get("ci-externo"):
        for p in finais:
            dados = gh.get(f"/repos/{repo}/commits/{p['sha']}/check-runs", {"per_page": 100}) or {}
            checks[p["numero"]] = [{"app": (c.get("app") or {}).get("slug", ""), "estado": c["status"],
                                    "conclusao": c.get("conclusion")} for c in dados.get("check_runs", [])]
    return {"id": projeto["id"], "repo": repo, "cfg": projeto["cfg"], "issues": issues, "prs": prs,
            "comentarios": comentarios, "eventos": eventos, "checks": checks}


def coletar_vault(gh, dono, desde):
    """Arquivos .md acrescentados por PRs mesclados no vault."""
    repo = f"{dono}/{REPOSITORIO_VAULT}"
    notas = []
    for p in gh.paginar(f"/repos/{repo}/pulls", {"state": "closed", "sort": "updated", "direction": "desc"},
                        parar=lambda p: data_hora(p["updated_at"]) < desde):
        mesclado = data_hora(p.get("merged_at"))
        if not mesclado:
            continue
        for f in gh.paginar(f"/repos/{repo}/pulls/{p['number']}/files"):
            if f["status"] == "added" and f["filename"].endswith(".md") and not f["filename"].endswith("INDEX.md"):
                notas.append({"arquivo": f["filename"], "mesclado": mesclado})
    return notas


# Classificação ------------------------------------------------------------------


def eh_mae(issue):
    return "## Sua vez" in issue["corpo"] and "## Objetivo" in issue["corpo"]


def eh_tarefa(issue):
    return not eh_mae(issue) and "## Critério de pronto" in issue["corpo"]


def tentativa(issue, comentarios):
    textos = [issue["corpo"]] + [c["corpo"] for c in comentarios.get(issue["numero"], [])]
    achados = [int(n) for t in textos for n in RE_TENTATIVA.findall(t)]
    return max(achados) if achados else None


def motivo(numero, comentarios):
    achados = [int(n) for c in comentarios.get(numero, []) for n in RE_MOTIVO.findall(c["corpo"])]
    return achados[-1] if achados and 1 <= achados[-1] <= 6 else None


def rodadas(pr, comentarios):
    achados = [int(n) for c in comentarios.get(pr["numero"], []) for n in RE_RODADA.findall(c["corpo"])]
    return max(achados) if achados else None


def execucoes(mae, comentarios):
    textos = [mae["corpo"]] + [c["corpo"] for c in comentarios.get(mae["numero"], [])]
    return [a for t in textos for a in RE_EXECUCAO.findall(t) if a in AGENTES]


def tarefas_da_mae(mae):
    return [int(n) for n in re.findall(r"#(\d+)", secao(mae["corpo"], "Tarefas"))]


def fecha(pr):
    return [int(n) for n in RE_FECHA.findall(pr["corpo"])]


def mae_do_final(pr, maes):
    refs = set(fecha(pr)) | {int(n) for n in re.findall(r"#(\d+)", pr["titulo"] + "\n" + pr["corpo"])}
    for m in maes:
        if m["numero"] in refs:
            return m
    return None


# Cálculo ------------------------------------------------------------------------


def metrica(ident, valor, nota=None, detalhe=None):
    m = {"id": ident, "valor": valor}
    if nota:
        m["nota"] = nota
    if detalhe is not None:
        m["detalhe"] = detalhe
    return m


def calcular_metricas(projetos, notas_vault, inicio, fim, dono):
    no_periodo = lambda dt: dt is not None and inicio <= dt <= fim  # noqa: E731
    tarefas_mescladas, finais_mesclados, ciclos_tarefa, ciclos_feature = [], [], [], []
    rodadas_prs, nao_verificados, falhas, tentativas_fechadas = [], [], 0, 0
    sub_ativas, bloqueadas, por_motivo = 0, 0, {}
    ajustes, esperas, chamadas, paradas, ci_ext, exec_feature, exec_projeto = 0, [], [], 0, [], [], []
    tem_ci = False
    for p in projetos:
        issues = {i["numero"]: i for i in p["issues"]}
        maes = [i for i in p["issues"] if eh_mae(i)]
        com = p["comentarios"]
        for pr in p["prs"]:
            if pr["tipo"] == "tarefa" and no_periodo(pr["mesclado"]):
                tarefas_mescladas.append(pr)
                r = rodadas(pr, com)
                if r:
                    rodadas_prs.append(r)
                n = contar_nao_verificados(pr["corpo"])
                if n is not None:
                    nao_verificados.append(n)
                for numero in fecha(pr):
                    if numero in issues:
                        ciclos_tarefa.append(horas(issues[numero]["criada"], pr["mesclado"]))
                        if tentativa(issues[numero], com):
                            tentativas_fechadas += 1
            if pr["tipo"] == "final" and no_periodo(pr["mesclado"]):
                finais_mesclados.append(pr)
                mae = mae_do_final(pr, maes)
                if mae:
                    ciclos_feature.append(horas(mae["criada"], pr["mesclado"]))
                pedidos = [e["criado"] for e in p["eventos"].get(pr["numero"], [])
                           if e["evento"] == "assigned" and e["atribuido"] == dono and e["criado"] <= pr["mesclado"]]
                if pedidos:
                    esperas.append(horas(max(pedidos), pr["mesclado"]))
        for i in p["issues"]:
            if not eh_tarefa(i) or not (i["aberta"] or no_periodo(i["criada"]) or no_periodo(i["fechada"])):
                continue
            sub_ativas += 1
            m = motivo(i["numero"], com)
            if m or "agente:bloqueada" in i["etiquetas"]:
                bloqueadas += 1
                if m:
                    por_motivo[m] = por_motivo.get(m, 0) + 1
            if tentativa(i, com) and no_periodo(i["criada"]):
                falhas += 1
        for mae in maes:
            ativa = mae["aberta"] or no_periodo(mae["fechada"]) or no_periodo(mae["criada"])
            if not ativa:
                continue
            ajustes += sum(1 for c in com.get(mae["numero"], [])
                           if no_periodo(c["criado"]) and "AJUSTES NECESSÁRIOS" in c["corpo"])
            if mae["aberta"] and "retomar esta feature" in secao(mae["corpo"], "Sua vez"):
                paradas += 1
            ex = execucoes(mae, com)
            exec_feature.append(len(ex))
            exec_projeto.append((p["id"], len(ex)))
            finais_da_mae = [pr for pr in p["prs"] if pr["tipo"] == "final" and mae_do_final(pr, [mae])]
            chamadas.append(sum(1 for n in [mae["numero"]] + [f["numero"] for f in finais_da_mae]
                                for e in p["eventos"].get(n, []) if e["evento"] == "assigned" and e["atribuido"] == dono))
        if p["cfg"].get("ci-externo"):
            tem_ci = True
            for pr in p["prs"]:
                if pr["tipo"] == "final" and (pr["aberto"] or no_periodo(pr["mesclado"])):
                    ci_ext.append(sum(1 for c in p["checks"].get(pr["numero"], []) if c["app"] != "github-actions"))

    ids_projetos = {p["id"] for p in projetos}
    notas = [n for n in notas_vault if no_periodo(n["mesclado"])
             and (len(projetos) > 1 or n["arquivo"].split("/", 1)[0] in ids_projetos)]
    por_projeto = {}
    for ident, n in exec_projeto:
        por_projeto[ident] = por_projeto.get(ident, 0) + n

    def fracao(a, b):
        return round(a / b, 2) if b else None

    return {
        "vazao": [
            metrica("prs-tarefa-por-dia", round(len(tarefas_mescladas) / DIAS_PERIODO, 1), "média dos 7 dias"),
            metrica("features-por-semana", len(finais_mesclados), "PRs finais mesclados na semana"),
            metrica("ciclo-tarefa", media(ciclos_tarefa, 2), "da criação da sub-issue ao merge na branch da feature"),
            metrica("ciclo-feature", media(ciclos_feature, 2), "da criação da issue mãe ao merge na principal"),
        ],
        "qualidade": [
            metrica("rodadas-por-pr", media(rodadas_prs), f"{len(rodadas_prs)} PRs de tarefa com veredito"),
            metrica("aprovados-de-primeira", fracao(sum(1 for r in rodadas_prs if r == 1), len(rodadas_prs))),
            metrica("tarefas-bloqueadas", fracao(bloqueadas, sub_ativas), f"{bloqueadas} de {sub_ativas} tarefas",
                    [{"rotulo": str(k), "valor": v} for k, v in sorted(por_motivo.items())]),
            metrica("falhas-prova-feature", falhas, "tarefas de correção abertas na semana"),
            metrica("tentativas-correcao", tentativas_fechadas, "tarefas de correção mescladas na semana"),
            metrica("nao-verificados-por-pr", media(nao_verificados), "itens declarados por PR de tarefa"),
        ],
        "planejamento": [
            metrica("conflitos-por-feature", None, "sem marcador fixo no contrato"),
            metrica("correcoes-depois-do-plano", falhas, "tarefas de correção (Tentativa N de 2)"),
            metrica("ajustes-revisor-de-plano", ajustes, "vereditos AJUSTES NECESSÁRIOS na semana"),
        ],
        "atencao": [
            metrica("espera-pelo-dono", media(esperas, 2), "da marcação como responsável ao merge do PR final"),
            metrica("chamadas-por-feature", media(chamadas), "vezes em que o dono foi marcado como responsável"),
        ],
        "saude": [
            metrica("features-paradas", paradas, "marcadas pela vigia"),
            metrica("ci-externo-por-feature", media(ci_ext) if tem_ci else None,
                    "checks do CI externo no PR final" if tem_ci else "nenhum projeto declara CI externo"),
            metrica("execucoes-por-feature", media(exec_feature), "linhas Execução: na issue mãe"),
            metrica("execucoes-por-projeto", sum(por_projeto.values()), "features ativas na semana",
                    [{"rotulo": k, "valor": v} for k, v in sorted(por_projeto.items())]),
        ],
        "conhecimento": [
            metrica("notas-criadas", len(notas), "notas novas no vault na semana"),
            metrica("skills-criadas", None, "sem fonte ainda"),
            metrica("skills-promovidas", None, "sem fonte ainda"),
        ],
    }


def classificar_acao(linha):
    t = linha.lower()
    if "retomar" in t:
        return "retomar-feature"
    if "merge" in t or "mesclar" in t:
        return "fazer-merge"
    if "plano" in t or "aprovar" in t:
        return "aprovar-plano"
    return "destravar-tarefa"


def listas_do_projeto(p, dono, avisos):
    issues = {i["numero"]: i for i in p["issues"]}
    com = p["comentarios"]
    maes = [i for i in p["issues"] if eh_mae(i) and i["aberta"]]
    abertas = [i for i in p["issues"] if i["aberta"]]
    prs_abertos = [pr for pr in p["prs"] if pr["aberto"]]
    quebrou, features, sua_vez, agentes, prs = [], [], [], [], []

    for i in abertas:
        if eh_tarefa(i) and tentativa(i, com):
            quebrou.append({"tipo": "prova-falhou", "projeto": p["id"], "titulo": f"Prova da feature falhou: {i['titulo']}",
                            "detalhe": f"Tarefa de correção #{i['numero']}", "tentativa": tentativa(i, com), "link": i["link"]})
        if "agente:bloqueada" in i["etiquetas"]:
            m = motivo(i["numero"], com)
            if m is None:
                avisos.append(f"{p['repo']}#{i['numero']}: bloqueada sem linha 'Motivo:'; fora de 'o que quebrou'.")
            else:
                quebrou.append({"tipo": "tarefa-bloqueada", "projeto": p["id"], "titulo": f"Tarefa #{i['numero']} bloqueada",
                                "detalhe": i["titulo"], "motivo": m, "link": i["link"]})

    for mae in maes:
        corpo_vez = secao(mae["corpo"], "Sua vez")
        if "retomar esta feature" in corpo_vez:
            quebrou.append({"tipo": "feature-parada", "projeto": p["id"], "titulo": f"Feature #{mae['numero']} parada",
                            "detalhe": mae["titulo"], "link": mae["link"]})
        refs = tarefas_da_mae(mae)
        feitas = sum(1 for n in refs if n in issues and not issues[n]["aberta"])
        finais = [pr for pr in prs_abertos if pr["tipo"] == "final" and mae_do_final(pr, [mae])]
        tentativas = [tentativa(issues[n], com) for n in refs if n in issues and issues[n]["aberta"] and tentativa(issues[n], com)]
        bloqueada = any(n in issues and "agente:bloqueada" in issues[n]["etiquetas"] for n in refs)
        if tentativas:
            estado, detalhe = "prova-falhou", f"Tentativa {max(tentativas)} de 2"
        elif bloqueada:
            estado, detalhe = "bloqueada", None
        elif finais:
            estado, detalhe = "aguardando-merge", f"PR final #{finais[0]['numero']}"
        elif not refs:
            estado, detalhe = "aguardando-plano", None
        else:
            estado, detalhe = "em-andamento", None
        f = {"projeto": p["id"], "nome": mae["titulo"], "issue": mae["numero"], "link": mae["link"],
             "feitas": feitas, "total": len(refs), "estado": estado}
        if detalhe:
            f["detalhe"] = detalhe
        features.append(f)

        for linha in corpo_vez.splitlines():
            texto = re.sub(r"<!--.*?-->", "", linha).strip().lstrip("-* ").strip()
            if not texto or "nada pendente" in texto.lower():
                continue
            url = re.search(r"https://github\.com/\S+?(?=[)\s]|$)", texto)
            sua_vez.append({"projeto": p["id"], "acao": classificar_acao(texto),
                            "titulo": re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", texto)[:140],
                            "detalhe": f"Feature #{mae['numero']}: {mae['titulo']}"[:140],
                            "link": url.group(0) if url else mae["link"]})

        esperando_voce = bool(corpo_vez) and "nada pendente" not in corpo_vez.lower()
        esperando_ci = any(c["estado"] != "completed" for f_ in finais for c in p["checks"].get(f_["numero"], []))
        agentes.append({"projeto": p["id"], "agente": "orquestrador", "alvo": f"feature #{mae['numero']}",
                        "estado": "esperando-ci" if esperando_ci else "esperando-voce" if esperando_voce else "ativo"})

    for i in abertas:
        if eh_tarefa(i) and "agente:em-andamento" in i["etiquetas"]:
            agentes.append({"projeto": p["id"], "agente": "implementador", "alvo": f"tarefa #{i['numero']}", "estado": "ativo"})
        if eh_tarefa(i) and "agente:bloqueada" in i["etiquetas"]:
            agentes.append({"projeto": p["id"], "agente": "implementador", "alvo": f"tarefa #{i['numero']}", "estado": "parado"})

    for pr in prs_abertos:
        ligadas = [issues[n] for n in fecha(pr) if n in issues]
        etiquetas = {e for i in ligadas for e in i["etiquetas"]}
        if pr["tipo"] == "final":
            chk = p["checks"].get(pr["numero"], [])
            if any(c["conclusao"] in ("failure", "timed_out", "cancelled", "action_required") for c in chk):
                estado = "prova-falhou"
            elif any(c["estado"] != "completed" for c in chk):
                estado = "prova-pendente"
            else:
                estado = "aguardando-merge"
        else:
            estado = "aprovado" if "agente:aguardando-merge" in etiquetas else "em-revisao"
            if estado == "em-revisao":
                agentes.append({"projeto": p["id"], "agente": "revisor", "alvo": f"PR #{pr['numero']}", "estado": "ativo"})
        prova = re.sub(r"<!--.*?-->", "", secao(pr["corpo"], "Prova de verificação"))
        prova = re.sub(r"[*`]", "", " ".join(l.strip("- ").strip() for l in prova.splitlines() if l.strip()))
        item = {"projeto": p["id"], "numero": pr["numero"], "titulo": pr["titulo"], "link": pr["link"],
                "tipo": pr["tipo"], "estado": estado, "prova": (prova or "sem prova de verificação")[:160]}
        r = rodadas(pr, com)
        if pr["tipo"] == "tarefa" and r:
            item["rodada"] = r
        prs.append(item)

    contagem = {"pronto": "agente:pronto", "emAndamento": "agente:em-andamento", "revisao": "agente:revisao",
                "aguardandoMerge": "agente:aguardando-merge", "bloqueada": "agente:bloqueada"}
    linha_issues = {"projeto": p["id"], **{k: sum(1 for i in abertas if v in i["etiquetas"]) for k, v in contagem.items()}}
    return {"quebrou": quebrou, "features": features, "suaVez": sua_vez, "agentes": agentes,
            "prs": prs, "issues": [linha_issues]}


def montar(projetos, notas_vault, fim, gerado_em, dono, avisos):
    inicio_d = fim - timedelta(days=DIAS_PERIODO - 1)
    inicio = datetime.combine(inicio_d, time.min, timezone.utc)
    fim_dt = datetime.combine(fim, time.max, timezone.utc)
    listas = {p["id"]: listas_do_projeto(p, dono, avisos) for p in projetos}
    escopos = {}
    geral = {k: [] for k in ("quebrou", "features", "suaVez", "agentes", "prs", "issues")}
    for p in projetos:
        escopos[p["id"]] = {**listas[p["id"]], "metricas": calcular_metricas([p], notas_vault, inicio, fim_dt, dono)}
        for k in geral:
            geral[k] += listas[p["id"]][k]
    escopos["geral"] = {**geral, "metricas": calcular_metricas(projetos, notas_vault, inicio, fim_dt, dono)}
    return {
        "esquema": ESQUEMA,
        "geradoEm": iso(gerado_em),
        "periodo": {"inicio": inicio_d.isoformat(), "fim": fim.isoformat()},
        "projetos": [{"id": p["id"], "nome": p["id"]} for p in projetos],
        "escopos": escopos,
    }


def main(argv=None):
    a = argparse.ArgumentParser(description="Gera o metricas.json do Mission Control a partir do GitHub.")
    a.add_argument("--saida", required=True, help="caminho do metricas.json")
    a.add_argument("--dono", default="airbruno", help="dono dos repositórios")
    a.add_argument("--repos", help="repositórios a consultar, separados por vírgula (sem o dono); "
                   "sem a opção, lista os repositórios da conta")
    a.add_argument("--fim", help="último dia do período (AAAA-MM-DD); padrão: hoje, em UTC")
    args = a.parse_args(argv)
    agora = datetime.now(timezone.utc)
    fim = date.fromisoformat(args.fim) if args.fim else agora.date()
    desde = datetime.combine(fim - timedelta(days=DIAS_PERIODO - 1 + MARGEM_DIAS), time.min, timezone.utc)
    avisos = []
    try:
        gh = GitHub(token_padrao())
        lista = [r.strip() for r in args.repos.split(",") if r.strip()] if args.repos else None
        projetos = descobrir_projetos(gh, args.dono, lista)
        if not projetos:
            raise ErroMetricas(f"nenhum repositório de {args.dono} com config.md e versao-agent-core.")
        brutos = [coletar_projeto(gh, p, desde) for p in projetos]
        notas = coletar_vault(gh, args.dono, desde)
        doc = montar(brutos, notas, fim, agora, args.dono, avisos)
    except ErroMetricas as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    with open(args.saida, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")
    for aviso in avisos:
        print(f"Aviso: {aviso}", file=sys.stderr)
    print(f"{args.saida}: {len(projetos)} projetos ({', '.join(p['id'] for p in projetos)}), "
          f"período {doc['periodo']['inicio']} a {doc['periodo']['fim']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
