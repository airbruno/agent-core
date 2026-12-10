"""Agregação dos resultados, comparação com a linha de base e recomendação da varredura de modelo e esforço.

A taxa de acerto de uma sonda é passou / (passou + falhou): execuções BLOQUEADAS (rede, chave, limite, recusa) ficam
fora da conta e aparecem à parte, porque não dizem nada do prompt.
"""

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone

from .sonda import BLOQUEADO, FALHOU, PASSOU

TOLERANCIA_REGRESSAO = 0.2
TOLERANCIA_RECOMENDACAO = 0.05


def _chave(r):
    return (r["ficha"], r["sonda"], r["modelo"], r["esforco"])


def agregar(resultados):
    """resultados: lista de dicts (Resultado.para_json()). Devolve uma linha por (ficha, sonda, modelo, esforço)."""
    grupos = defaultdict(list)
    for r in resultados:
        grupos[_chave(r)].append(r)
    linhas = []
    for (ficha, sonda, modelo, esforco), rs in sorted(grupos.items()):
        conta = Counter(r["estado"] for r in rs)
        validas = conta[PASSOU] + conta[FALHOU]
        falhas, informativas = Counter(), defaultdict(lambda: [0, 0])
        for r in rs:
            if r["estado"] == BLOQUEADO:
                continue
            for c in r["checagens"]:
                if c["informativa"]:
                    informativas[c["nome"]][0] += int(c["ok"])
                    informativas[c["nome"]][1] += 1
                elif not c["ok"]:
                    falhas[c["nome"]] += 1
        linhas.append({
            "ficha": ficha, "sonda": sonda, "modelo": modelo, "esforco": esforco, "n": len(rs),
            "passou": conta[PASSOU], "falhou": conta[FALHOU], "bloqueado": conta[BLOQUEADO],
            "taxa": round(conta[PASSOU] / validas, 4) if validas else None,
            "custo_medio": round(sum(r["custo"] for r in rs) / len(rs), 6),
            "segundos_medio": round(sum(r["segundos"] for r in rs) / len(rs), 2),
            "voltas_medio": round(sum(r["voltas"] for r in rs) / len(rs), 2),
            "falhas": dict(falhas.most_common()),
            "informativas": {k: f"{a}/{t}" for k, (a, t) in sorted(informativas.items())},
            "erros": sorted({r["erro"] for r in rs if r["erro"]})[:3],
        })
    return linhas


def por_configuracao(linhas):
    """Uma linha por (ficha, modelo, esforço): média das taxas das sondas e custo médio por execução."""
    grupos = defaultdict(list)
    for l in linhas:
        grupos[(l["ficha"], l["modelo"], l["esforco"])].append(l)
    saida = []
    for (ficha, modelo, esforco), ls in sorted(grupos.items()):
        taxas = [l["taxa"] for l in ls if l["taxa"] is not None]
        saida.append({
            "ficha": ficha, "modelo": modelo, "esforco": esforco, "sondas": len(ls),
            "taxa": round(sum(taxas) / len(taxas), 4) if taxas else None,
            "custo_medio": round(sum(l["custo_medio"] for l in ls) / len(ls), 6),
            "segundos_medio": round(sum(l["segundos_medio"] for l in ls) / len(ls), 2),
            "bloqueado": sum(l["bloqueado"] for l in ls),
        })
    return saida


def recomendar(configuracoes, tolerancia=TOLERANCIA_RECOMENDACAO):
    """Por ficha: a configuração mais barata cuja taxa fica a até `tolerancia` da melhor."""
    por_ficha = defaultdict(list)
    for c in configuracoes:
        if c["taxa"] is not None:
            por_ficha[c["ficha"]].append(c)
    saida = {}
    for ficha, cs in sorted(por_ficha.items()):
        melhor = max(c["taxa"] for c in cs)
        candidatas = sorted((c for c in cs if c["taxa"] >= melhor - tolerancia), key=lambda c: (c["custo_medio"], -c["taxa"]))
        escolhida = candidatas[0]
        saida[ficha] = {"modelo": escolhida["modelo"], "esforco": escolhida["esforco"], "taxa": escolhida["taxa"],
                        "custo_medio": escolhida["custo_medio"], "melhor_taxa": melhor,
                        "configuracoes": len(cs)}
    return saida


def linha_de_base(linhas, variante="atual"):
    return {
        "versao": 1,
        "gerada": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "variante": variante,
        "sondas": {f"{l['sonda']}|{l['modelo']}|{l['esforco']}": {
            "ficha": l["ficha"], "taxa": l["taxa"], "n": l["n"], "custo_medio": l["custo_medio"],
            "variante": variante} for l in linhas},
    }


def mesclar_linha_de_base(existente, nova):
    """Põe a linha de base nova sobre a existente, por chave `sonda|modelo|esforco`: o que não rodou agora fica.

    Devolve (linha de base mesclada, chaves atualizadas, chaves mantidas).
    """
    sondas = dict((existente or {}).get("sondas") or {}) if isinstance((existente or {}).get("sondas"), dict) else {}
    atualizadas = sorted(nova["sondas"])
    mantidas = sorted(k for k in sondas if k not in nova["sondas"])
    sondas.update(nova["sondas"])
    return {**nova, "sondas": dict(sorted(sondas.items()))}, atualizadas, mantidas


def _indice(base):
    """As sondas da base por `sonda|modelo|esforco`. Aceita a linha de base ou o resumo.json de outra rodada."""
    sondas = base.get("sondas", {})
    if isinstance(sondas, list):
        return {f"{l['sonda']}|{l['modelo']}|{l['esforco']}": l for l in sondas}
    return sondas


def comparar(linhas, base, tolerancia=TOLERANCIA_REGRESSAO):
    """Compara com a linha de base (ou outro resumo.json), sonda a sonda, na mesma configuração."""
    saida = []
    indice = _indice(base)
    fichas_rodadas = {(l["ficha"], l["modelo"], l["esforco"]) for l in linhas}
    atuais = {f"{l['sonda']}|{l['modelo']}|{l['esforco']}" for l in linhas}
    for l in linhas:
        chave = f"{l['sonda']}|{l['modelo']}|{l['esforco']}"
        b = indice.get(chave)
        if b is None or b["taxa"] is None or l["taxa"] is None:
            saida.append({"sonda": l["sonda"], "modelo": l["modelo"], "esforco": l["esforco"], "base": None,
                          "atual": l["taxa"], "delta": None, "regressao": False})
            continue
        delta = round(l["taxa"] - b["taxa"], 4)
        saida.append({"sonda": l["sonda"], "modelo": l["modelo"], "esforco": l["esforco"], "base": b["taxa"],
                      "atual": l["taxa"], "delta": delta, "regressao": delta < -tolerancia,
                      "custo_delta": round(l["custo_medio"] - b.get("custo_medio", 0), 6)})
    # Sondas da base que não rodaram agora, na ficha e na configuração (modelo e esforço) que rodaram: sumiram,
    # mudaram de nome ou foram filtradas. Configuração que não rodou não conta, senão toda varredura acusaria.
    for chave, b in sorted(indice.items()):
        sonda, modelo, esforco = chave.split("|", 2)
        if chave not in atuais and (b.get("ficha"), modelo, esforco) in fichas_rodadas:
            saida.append({"sonda": sonda, "modelo": modelo, "esforco": esforco, "base": b.get("taxa"), "atual": None,
                          "delta": None, "regressao": False, "ausente": True})
    return saida


def _pct(v):
    return "—" if v is None else f"{v * 100:.0f}%"


def _usd(v):
    return f"US$ {v:.4f}"


def markdown(linhas, comparacao=None, recomendacao=None, cabecalho=""):
    partes = ["# Sondagem das fichas", ""]
    if cabecalho:
        partes += [cabecalho, ""]
    total = sum(l["n"] for l in linhas)
    custo = sum(l["custo_medio"] * l["n"] for l in linhas)
    bloqueadas = sum(l["bloqueado"] for l in linhas)
    partes += [f"{total} execuções, custo total {_usd(custo)}" + (f", {bloqueadas} bloqueadas" if bloqueadas else "")
               + ".", ""]
    if recomendacao:
        partes += ["## Recomendação de modelo e esforço", "",
                   "A configuração mais barata cuja taxa fica a até "
                   f"{TOLERANCIA_RECOMENDACAO * 100:.0f} pontos da melhor da ficha.", "",
                   "| Ficha | Modelo | Esforço | Taxa | Melhor taxa | Custo por execução |", "|---|---|---|---|---|---|"]
        for ficha, r in recomendacao.items():
            partes.append(f"| {ficha} | {r['modelo']} | {r['esforco']} | {_pct(r['taxa'])} | {_pct(r['melhor_taxa'])} | "
                          f"{_usd(r['custo_medio'])} |")
        partes.append("")
    configs = por_configuracao(linhas)
    partes += ["## Por ficha e configuração", "", "| Ficha | Modelo | Esforço | Sondas | Taxa | Custo por execução | "
               "Segundos |", "|---|---|---|---|---|---|---|"]
    for c in configs:
        partes.append(f"| {c['ficha']} | {c['modelo']} | {c['esforco']} | {c['sondas']} | {_pct(c['taxa'])} | "
                      f"{_usd(c['custo_medio'])} | {c['segundos_medio']} |")
    partes += ["", "## Por sonda", "", "| Sonda | Modelo | Esforço | Passou | Falhou | Bloqueada | Taxa | Checagens que "
               "falharam | Cobertura (informativas) |", "|---|---|---|---|---|---|---|---|---|"]
    for l in linhas:
        falhas = "; ".join(f"{k} ({v})" for k, v in l["falhas"].items()) or "—"
        info = "; ".join(f"{k}: {v}" for k, v in l["informativas"].items()) or "—"
        partes.append(f"| {l['sonda']} | {l['modelo']} | {l['esforco']} | {l['passou']} | {l['falhou']} | "
                      f"{l['bloqueado']} | {_pct(l['taxa'])} | {falhas} | {info} |")
    erros = [(l["sonda"], e) for l in linhas for e in l["erros"]]
    if erros:
        partes += ["", "## Bloqueios (infraestrutura, fora da taxa)", ""] + [f"- {s}: {e}" for s, e in erros]
    if comparacao is not None:
        regressoes = [c for c in comparacao if c["regressao"]]
        partes += ["", "## Comparação com a linha de base", "",
                   f"{len(regressoes)} regressão(ões) acima de {TOLERANCIA_REGRESSAO * 100:.0f} pontos."
                   + (f" {sum(1 for c in comparacao if c.get('ausente'))} sonda(s) da base não rodaram agora."
                      if any(c.get("ausente") for c in comparacao) else ""), "",
                   "| Sonda | Modelo | Esforço | Base | Atual | Delta |", "|---|---|---|---|---|---|"]
        for c in comparacao:
            delta = ("ausente da rodada" if c.get("ausente")
                     else "sem base" if c["delta"] is None else f"{c['delta'] * 100:+.0f} pontos")
            marca = " **regressão**" if c["regressao"] else ""
            partes.append(f"| {c['sonda']} | {c['modelo']} | {c['esforco']} | {_pct(c['base'])} | {_pct(c['atual'])} | "
                          f"{delta}{marca} |")
    return "\n".join(partes) + "\n"


def gravar_json(caminho, dados):
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
