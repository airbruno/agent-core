#!/usr/bin/env python3
"""Coleta e agrupa os sinais de retrabalho da semana, para a consolidação do vault (adaptador do Claude Code).

Lê do GitHub, só com `gh api --paginate -X GET` (nunca escreve), de cada repositório:
- os comentários de issue e de PR da janela;
- as issues criadas na janela com "Tentativa N de 2" no título ou no corpo.

Acha os marcadores fixos do contrato (seção "Métricas do workflow"), com as mesmas
regras do Mission Control (mission-control/src/calcular.mjs e coletar.mjs):
- vereditos devolvidos: MUDANÇAS NECESSÁRIAS com "Rodada N de 3" (revisor, jurídico, segurança);
- ajustes de plano: AJUSTES NECESSÁRIOS do revisor de plano;
- bloqueios: linha "Motivo:" com um valor da lista fechada (1 a 6);
- tarefas de correção: "Tentativa N de 2".
Só valem os marcadores de autor confiável, como no painel.

Saída: JSON (padrão) com `janela`, `repositorios`, `itens` (por tipo) e `contagens`
(por agente, por motivo e por repositório), ou um resumo agrupado em Markdown.
Uma falha de leitura em qualquer repositório derruba tudo (saída 1, nada na saída padrão,
mensagem na saída de erro dizendo qual repositório falhou): nunca sai um resultado
parcial que pareça completo.

Uso:
  python3 consolidar.py --repositorio dono/repo [--repositorio dono/outro] [--dias 7] [--formato json|markdown]
"""

import argparse
import contextlib
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

TEMPO_GH_S = 120
MAX_PONTOS = 10
MAX_TEXTO = 300
ETIQUETA_AO_VIVO = "agent-core:ao-vivo"  # coletar.mjs: a issue do canal ao vivo não é marcador do contrato

# Mirror de calcular.mjs, linhas 15 a 17.
RE_RODADA = re.compile(r"Rodada\s+(\d+)\s+de\s+3")
RE_TENTATIVA = re.compile(r"Tentativa\s+(\d+)\s+de\s+2")
RE_MOTIVO = re.compile(r"^\W*Motivo:\W*(\d)", re.MULTILINE)
RE_PONTO = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+(\S.*)$")
RE_REPOSITORIO = re.compile(r"^(?!\.{1,2}/)[A-Za-z0-9_.-]+/(?!\.{1,2}$)[A-Za-z0-9_.-]+$")

# Lista fechada de motivos de bloqueio (CONTRATO.md, "Métricas do workflow").
MOTIVOS = {
    1: "teste ou lint falhando sem solução",
    2: "tarefa maior do que o previsto",
    3: "requisito ambíguo",
    4: "conflito que afeta outra tarefa",
    5: "limite de rodadas do revisor",
    6: "limite de tentativas de correção",
}
TIPOS = ("vereditos", "ajustes", "bloqueios", "correcoes")
TITULOS = {
    "vereditos": "Vereditos devolvidos (MUDANÇAS NECESSÁRIAS)",
    "ajustes": "Ajustes pedidos ao plano (AJUSTES NECESSÁRIOS)",
    "bloqueios": "Bloqueios (Motivo:)",
    "correcoes": "Tarefas de correção (Tentativa N de 2)",
}
PAPEIS = ("OWNER", "MEMBER", "COLLABORATOR")  # coletar.mjs, linha 100


class ErroLeitura(Exception):
    pass


# Camada de rede (injetável nos testes)

def executar_gh(endpoint):
    """Roda `gh api --paginate -X GET <endpoint>`; devolve (código, saída, erro). Só leitura."""
    try:
        r = subprocess.run(["gh", "api", "--paginate", "-X", "GET", endpoint],
                           capture_output=True, text=True, timeout=TEMPO_GH_S)
    except (OSError, subprocess.SubprocessError) as erro:
        return 1, "", str(erro)
    return r.returncode, r.stdout, r.stderr


def documentos_json(texto):
    """Os documentos JSON da saída do gh api --paginate (uma página atrás da outra); mesmo formato de _documentos_json em bloqueio-principal.py."""
    decodificador = json.JSONDecoder()
    docs, i = [], 0
    while True:
        while i < len(texto) and texto[i] in " \t\r\n":
            i += 1
        if i >= len(texto):
            return docs
        doc, i = decodificador.raw_decode(texto, i)
        docs.append(doc)


def ler(runner, endpoint):
    """Todas as páginas de um endpoint, numa lista só; um objeto único vira lista de um item."""
    nome = endpoint.split("?")[0]
    codigo, saida, erro = runner(endpoint)
    if codigo != 0:
        detalhe = (erro or "").strip().splitlines()
        raise ErroLeitura(f"o gh falhou ao ler {nome}" + (f": {detalhe[-1][:200]}" if detalhe else "."))
    try:
        docs = documentos_json(saida)
    except ValueError:
        raise ErroLeitura(f"resposta ilegível de {nome}.")
    if not docs:
        raise ErroLeitura(f"resposta vazia de {nome}.")
    itens = []
    for doc in docs:
        if isinstance(doc, list):
            itens += doc
        else:
            itens.append(doc)
    if not all(isinstance(i, dict) for i in itens):
        raise ErroLeitura(f"resposta inesperada de {nome}.")
    return itens


# Análise dos marcadores

def data(texto):
    if not texto:
        return None
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        raise ErroLeitura(f"data ilegível na resposta do GitHub: {texto!r}") from None


def iso(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def confiavel(publico, dono, usuario, associacao, bots):
    """Mesma regra de confiavel() em coletar.mjs (linhas 101 a 107)."""
    if not publico:
        return True  # repositório privado: só quem tem acesso escreve
    login = (usuario or "").lower()
    if associacao in PAPEIS or login == (dono or "").lower():
        return True
    return login in bots if bots else login.endswith("[bot]")


def primeira_linha(texto):
    """Mesma regra de primeiraLinha() em calcular.mjs (linha 144)."""
    for linha in (texto or "").replace("\r", "").split("\n"):
        if linha.strip():
            return linha.strip()
    return ""


def agente_do_veredito(corpo):
    """Mesma regra de agenteDoVeredito() em calcular.mjs (linhas 249 a 252): pelo cabeçalho fixo."""
    cabeca = primeira_linha(corpo)
    if cabeca.startswith("Jurídico"):
        return "juridico"
    if cabeca.startswith("Segurança"):
        return "seguranca"
    return "revisor"


def pontos(corpo):
    """As linhas de lista do comentário ('- ', '* ', '1. '), aparadas: no máximo 10, cada uma com até 300 caracteres."""
    achados = []
    for linha in (corpo or "").replace("\r", "").split("\n"):
        m = RE_PONTO.match(linha)
        if not m:
            continue
        texto = m.group(1).strip()
        if len(texto) > MAX_TEXTO:
            texto = texto[:MAX_TEXTO - 1].rstrip() + "…"
        achados.append(texto)
        if len(achados) == MAX_PONTOS:
            break
    return achados


def numeros(regex, texto):
    return [int(m.group(1)) for m in regex.finditer(texto or "")]


def itens_do_comentario(repo, comentario, numero):
    """Os itens (um por tipo) de um comentário. Cada marcador segue o painel."""
    corpo = comentario.get("body") or ""
    base = {"repositorio": repo, "numero": numero, "html_url": comentario.get("html_url"),
            "criado_em": comentario.get("created_at")}
    achados = []
    # calcular.mjs, linha 381: c.corpo.includes('AJUSTES NECESSÁRIOS') (comentário do revisor de plano).
    if "AJUSTES NECESSÁRIOS" in corpo:
        achados.append(("ajustes", {**base, "agente": "revisor-de-plano", "rodada": None, "motivo": None, "pontos": pontos(corpo)}))
    # calcular.mjs, linhas 15 e 248 a 252: "Rodada N de 3" com o veredito MUDANÇAS NECESSÁRIAS.
    rodadas = numeros(RE_RODADA, corpo)
    if "MUDANÇAS NECESSÁRIAS" in corpo and rodadas:
        achados.append(("vereditos", {**base, "agente": agente_do_veredito(corpo), "rodada": max(rodadas), "motivo": None, "pontos": pontos(corpo)}))
    # calcular.mjs, linhas 17, 75 a 79 e 364: "Motivo:" com 1 a 6; vale o último da linha do comentário.
    validos = [m for m in numeros(RE_MOTIVO, corpo) if 1 <= m <= 6]
    if validos:
        m = validos[-1]
        achados.append(("bloqueios", {**base, "agente": None, "rodada": None,
                                      "motivo": {"numero": m, "nome": MOTIVOS[m]}, "pontos": pontos(corpo)}))
    return achados


def item_de_correcao(repo, issue):
    """Issue de tarefa de correção: "Tentativa N de 2" no título ou no corpo (calcular.mjs, linhas 16 e 70 a 73)."""
    texto = f"{issue.get('title') or ''}\n{issue.get('body') or ''}"
    tentativas = numeros(RE_TENTATIVA, texto)
    if not tentativas:
        return None
    return {"repositorio": repo, "numero": issue.get("number"), "html_url": issue.get("html_url"),
            "criado_em": issue.get("created_at"), "agente": None, "rodada": max(tentativas), "motivo": None,
            "pontos": pontos(issue.get("body"))}


def coletar_repositorio(runner, repo, inicio, fim, bots):
    """Os itens de um repositório; levanta ErroLeitura se qualquer leitura falhar."""
    meta = ler(runner, f"repos/{repo}")[0]
    publico = meta.get("private") is False
    dono = (meta.get("owner") or {}).get("login")
    desde = iso(inicio)
    dentro = lambda d: d is not None and inicio <= d <= fim  # noPeriodo de calcular.mjs, linha 255

    itens = {t: [] for t in TIPOS}
    for c in ler(runner, f"repos/{repo}/issues/comments?since={desde}&per_page=100"):
        if not dentro(data(c.get("created_at"))):
            continue  # `since` filtra pela atualização; a janela vale para a criação
        usuario = c.get("user") or {}
        if not confiavel(publico, dono, usuario.get("login"), c.get("author_association"), bots):
            continue
        try:
            numero = int(str(c.get("issue_url") or "").rstrip("/").split("/")[-1])
        except ValueError:
            raise ErroLeitura(f"comentário sem issue_url legível em {repo}.")
        for tipo, item in itens_do_comentario(repo, c, numero):
            itens[tipo].append(item)

    for i in ler(runner, f"repos/{repo}/issues?state=all&since={desde}&per_page=100"):
        if i.get("pull_request") or not dentro(data(i.get("created_at"))):
            continue
        etiquetas = [e if isinstance(e, str) else e.get("name") for e in i.get("labels") or []]
        if ETIQUETA_AO_VIVO in etiquetas:
            continue
        usuario = i.get("user") or {}
        if not confiavel(publico, dono, usuario.get("login"), i.get("author_association"), bots):
            continue
        item = item_de_correcao(repo, i)
        if item:
            itens["correcoes"].append(item)
    return itens


def consolidar(runner, repositorios, dias, agora, bots=()):
    """Devolve (documento, falhas). Com falhas, o documento não deve ser usado."""
    inicio = agora - timedelta(days=dias)
    bots = [b.lower() for b in bots]
    itens = {t: [] for t in TIPOS}
    falhas = []
    for repo in repositorios:
        try:
            achados = coletar_repositorio(runner, repo, inicio, agora, bots)
        except ErroLeitura as erro:
            falhas.append(f"{repo}: {erro}")
            continue
        for t in TIPOS:
            itens[t] += achados[t]
    for t in TIPOS:
        itens[t].sort(key=lambda i: (i["criado_em"] or "", i["repositorio"], i["numero"] or 0))
    return {
        "janela": {"inicio": iso(inicio), "fim": iso(agora), "dias": dias},
        "repositorios": list(repositorios),
        "itens": itens,
        "contagens": contar(itens, repositorios),
    }, falhas


def contar(itens, repositorios):
    por_agente, por_motivo = {}, {}
    por_repositorio = {r: {t: 0 for t in TIPOS} for r in repositorios}
    for tipo in TIPOS:
        for i in itens[tipo]:
            if i["agente"]:
                por_agente[i["agente"]] = por_agente.get(i["agente"], 0) + 1
            if i["motivo"]:
                chave = f"{i['motivo']['numero']}: {i['motivo']['nome']}"
                por_motivo[chave] = por_motivo.get(chave, 0) + 1
            por_repositorio[i["repositorio"]][tipo] += 1
    return {"por_agente": dict(sorted(por_agente.items())), "por_motivo": dict(sorted(por_motivo.items())),
            "por_repositorio": por_repositorio}


def em_markdown(doc):
    j = doc["janela"]
    linhas = [f"# Sinais de retrabalho: {j['inicio'][:10]} a {j['fim'][:10]} ({j['dias']} dias)", ""]
    linhas.append("Repositórios: " + ", ".join(doc["repositorios"]) + ".")
    total = sum(len(v) for v in doc["itens"].values())
    if not total:
        linhas += ["", "Nenhum sinal na janela."]
        return "\n".join(linhas) + "\n"
    for tipo in TIPOS:
        lista = doc["itens"][tipo]
        if not lista:
            continue
        linhas += ["", f"## {TITULOS[tipo]}: {len(lista)}"]
        for repo in doc["repositorios"]:
            doRepo = [i for i in lista if i["repositorio"] == repo]
            if not doRepo:
                continue
            linhas += ["", f"### {repo}"]
            for i in doRepo:
                partes = [f"[#{i['numero']}]({i['html_url']})"]
                if i["agente"]:
                    partes.append(i["agente"])
                if i["rodada"]:
                    partes.append(("tentativa " if tipo == "correcoes" else "rodada ") + str(i["rodada"]))
                if i["motivo"]:
                    partes.append(f"motivo {i['motivo']['numero']} ({i['motivo']['nome']})")
                linhas.append("- " + " · ".join(partes) + f" · {(i['criado_em'] or '')[:10]}")
                linhas += [f"  - {p}" for p in i["pontos"]]
    c = doc["contagens"]
    linhas += ["", "## Contagens"]
    if c["por_agente"]:
        linhas.append("- Por agente: " + ", ".join(f"{k} {v}" for k, v in c["por_agente"].items()))
    if c["por_motivo"]:
        linhas.append("- Por motivo: " + ", ".join(f"{k} ({v})" for k, v in c["por_motivo"].items()))
    for repo, n in c["por_repositorio"].items():
        linhas.append(f"- {repo}: " + ", ".join(f"{t} {n[t]}" for t in TIPOS))
    return "\n".join(linhas) + "\n"


def main(argv=None, runner=None, agora=None, saida=None, erro=None):
    saida = saida or sys.stdout
    erro = erro or sys.stderr
    p = argparse.ArgumentParser(description="Coleta os sinais de retrabalho da semana, para a consolidação do vault.")
    p.add_argument("--repositorio", action="append", required=True, help="dono/repo; repita para vários")
    p.add_argument("--dias", type=int, default=7)
    p.add_argument("--formato", choices=("json", "markdown"), default="json")
    p.add_argument("--bot", action="append", default=[], help="conta de bot dos agentes (como a lista das configurações do painel); repita para várias")
    try:
        with contextlib.redirect_stderr(erro):
            args = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if args.dias < 1:
        print("consolidar: --dias precisa ser 1 ou mais.", file=erro)
        return 2
    for r in args.repositorio:
        if not RE_REPOSITORIO.match(r):
            print(f"consolidar: repositório inválido: {r!r} (use dono/repo).", file=erro)
            return 2
    repositorios = list(dict.fromkeys(args.repositorio))
    doc, falhas = consolidar(runner or executar_gh, repositorios, args.dias, agora or datetime.now(timezone.utc), args.bot)
    if falhas:
        for f in falhas:
            print(f"consolidar: não foi possível ler {f}", file=erro)
        print("consolidar: leitura incompleta; nenhum resultado foi produzido.", file=erro)
        return 1
    if args.formato == "markdown":
        saida.write(em_markdown(doc))
    else:
        saida.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
