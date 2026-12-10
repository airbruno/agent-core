#!/usr/bin/env python3
"""Roda a suíte de sondagem das fichas.

Exemplos (da raiz do agent-core):

    python3 avaliacoes/rodar.py --listar
    python3 avaliacoes/rodar.py --simular                        # roteiros bom e ruim, sem rede e sem custo
    python3 avaliacoes/rodar.py --seco --ficha revisor           # mostra o plano e não chama a API
    ANTHROPIC_API_KEY=... python3 avaliacoes/rodar.py --ficha revisor --repeticoes 5
    ANTHROPIC_API_KEY=... python3 avaliacoes/rodar.py --repeticoes 5 --gravar-linha-de-base
    ANTHROPIC_API_KEY=... python3 avaliacoes/rodar.py --repeticoes 5 --variante enxuta --comparar
    ANTHROPIC_API_KEY=... python3 avaliacoes/rodar.py --varrer --ficha revisor --modelos opus,sonnet \\
        --esforcos medio,alto,muito-alto --repeticoes 3

Cada execução de verdade gasta dinheiro: use `--seco` antes e `--orcamento` para pôr um teto em dólares.
Saída: avaliacoes/resultados/<data>/ (fora do git), com resultados.jsonl, resumo.json e relatorio.md.
"""

import argparse
import itertools
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

AVALIACOES = Path(__file__).resolve().parent
sys.path.insert(0, str(AVALIACOES))

from sondagem import api, executor, fichas, relatorio  # noqa: E402
from sondagem.sonda import BLOQUEADO, PASSOU, Resultado  # noqa: E402
from sondas import todas  # noqa: E402

LINHA_DE_BASE = AVALIACOES / "linha-de-base.json"
RESULTADOS = AVALIACOES / "resultados"


def _por_ficha(valores, validar, nome):
    """['opus', 'revisor=sonnet'] -> {'*': 'opus', 'revisor': 'sonnet'}."""
    saida = {}
    for v in valores or []:
        ficha, _, valor = v.rpartition("=")
        validar(valor)
        saida[ficha or "*"] = valor
    return saida


def argumentos(argv):
    p = argparse.ArgumentParser(description="Suíte de sondagem das fichas do agent-core.")
    p.add_argument("--listar", action="store_true", help="lista as sondas e sai")
    p.add_argument("--simular", action="store_true", help="roda os roteiros bom e ruim de cada sonda, sem rede")
    p.add_argument("--seco", action="store_true", help="mostra o que rodaria e não chama a API")
    p.add_argument("--ficha", action="append", help="só as sondas desta ficha (pode repetir)")
    p.add_argument("--sonda", action="append", help="só esta sonda (pode repetir)")
    p.add_argument("--repeticoes", type=int, default=3, help="execuções por sonda e configuração (padrão 3)")
    p.add_argument("--paralelo", type=int, default=4, help="execuções simultâneas (padrão 4)")
    p.add_argument("--variante", default="atual", help="pasta em avaliacoes/variantes/ aplicada sobre as fichas")
    p.add_argument("--modelo", action="append", metavar="[FICHA=]MODELO",
                   help="opus, sonnet, haiku ou id; sem FICHA= vale para todas (pode repetir)")
    p.add_argument("--esforco", action="append", metavar="[FICHA=]NIVEL",
                   help="baixo, medio, alto, muito-alto, maximo ou padrao (pode repetir)")
    p.add_argument("--varrer", action="store_true", help="roda cada combinação de --modelos e --esforcos")
    p.add_argument("--modelos", default="", help="lista para a varredura, por exemplo opus,sonnet,haiku")
    p.add_argument("--esforcos", default="", help="lista para a varredura, por exemplo baixo,medio,alto")
    p.add_argument("--max-voltas", type=int, help="teto de voltas do laço (padrão: o da sonda)")
    p.add_argument("--orcamento", type=float, help="teto em US$: não inicia execução depois que o gasto o alcança e recusa a próxima "
                   "chamada de quem está rodando; o estouro fica em uma chamada por execução simultânea")
    p.add_argument("--saida", type=Path, help="pasta dos resultados (padrão avaliacoes/resultados/<data>)")
    p.add_argument("--gravar-linha-de-base", action="store_true", help="grava avaliacoes/linha-de-base.json, mesclando por chave com o que já existe")
    p.add_argument("--comparar", nargs="?", const=str(LINHA_DE_BASE), metavar="ARQUIVO",
                   help="compara com a linha de base; sai com 1 se alguma sonda regredir e com 2 se alguma execução ficou "
                   "bloqueada")
    a = p.parse_args(argv)
    try:
        a.modelo = _por_ficha(a.modelo, fichas.modelo_da_api, "modelo")
        a.esforco = _por_ficha(a.esforco, fichas.esforco_da_api, "esforço")
        a.modelos = [m for m in a.modelos.split(",") if m]
        a.esforcos = [e for e in a.esforcos.split(",") if e]
        for m in a.modelos:
            fichas.modelo_da_api(m)
        for e in a.esforcos:
            fichas.esforco_da_api(e)
    except fichas.ErroMontagem as erro:
        p.error(str(erro))
    if a.varrer and not (a.modelos or a.esforcos):
        p.error("--varrer pede --modelos e/ou --esforcos")
    if a.repeticoes < 1 or a.paralelo < 1:
        p.error("--repeticoes e --paralelo são pelo menos 1")
    return a


def escolher_sondas(a):
    sondas = todas()
    if a.ficha:
        sondas = [s for s in sondas if s.ficha in a.ficha]
    if a.sonda:
        desconhecidas = set(a.sonda) - {s.id for s in sondas}
        if desconhecidas:
            raise SystemExit(f"sonda desconhecida: {', '.join(sorted(desconhecidas))}")
        sondas = [s for s in sondas if s.id in a.sonda]
    if not sondas:
        raise SystemExit("nenhuma sonda escolhida")
    return sondas


def configuracoes(a, base):
    """Lista de (rótulo, agentes ajustados). Sem varredura, uma só."""
    if not a.varrer:
        return [("escolhida", fichas.ajustar(base, a.modelo, a.esforco))]
    modelos = a.modelos or [None]
    esforcos = a.esforcos or [None]
    saida = []
    for m, e in itertools.product(modelos, esforcos):
        saida.append((f"{m or 'ficha'}/{e or 'ficha'}",
                      fichas.ajustar(base, {"*": m} if m else a.modelo, {"*": e} if e else a.esforco)))
    return saida


def simular(sondas, agentes):
    ok = True
    for s in sondas:
        bom = executor.executar(s, agentes[s.ficha], roteiro=s.roteiro_bom)
        ruim = executor.executar(s, agentes[s.ficha], roteiro=s.roteiro_ruim)
        certo = bom.estado == PASSOU and ruim.estado != PASSOU
        ok = ok and certo
        print(f"{'ok ' if certo else 'ERRO'} {s.id}: bom={bom.estado} ruim={ruim.estado}")
        if not certo:
            for c in bom.checagens:
                if not c["ok"] and not c["informativa"]:
                    print(f"       bom falhou em: {c['nome']} ({c['detalhe']})")
    return 0 if ok else 1


VOLTAS_ESTIMADAS = 8


def estimar_custo(agente, voltas=VOLTAS_ESTIMADAS):
    """Custo grosseiro de uma execução, sem chamar a API: o prompt fixo (instruções e ferramentas, ~3,5 caracteres
    por token) gravado no cache na primeira volta e lido nas outras, o histórico crescendo ~1.500 tokens por volta e
    ~1.200 tokens de saída por volta. Serve para a ordem de grandeza; a medida de verdade sai no relatório."""
    fixo = int((len(agente.corpo) + 4000) / 3.5)
    uso = {"cache_creation_input_tokens": fixo, "cache_read_input_tokens": fixo * (voltas - 1),
           "input_tokens": sum(1500 * v for v in range(voltas)), "output_tokens": 1200 * voltas}
    return api.custo(fichas.modelo_da_api(agente.modelo), uso)


class _TransporteComTeto:
    """Soma o custo de cada resposta no gasto da rodada e recusa a próxima chamada se o orçamento já acabou.

    A conferência só no começo de cada execução deixava as que já andavam estourarem o teto sem limite; assim o
    estouro fica em, no máximo, uma chamada por execução simultânea.
    """

    def __init__(self, interno, gasto, trava, orcamento):
        self.interno, self.gasto, self.trava, self.orcamento = interno, gasto, trava, orcamento

    def enviar(self, corpo):
        with self.trava:
            if self.orcamento is not None and self.gasto[0] >= self.orcamento:
                raise api.ErroApi(f"orçamento de US$ {self.orcamento} esgotado no meio da execução")
        resposta = self.interno.enviar(corpo)
        with self.trava:
            self.gasto[0] += api.custo(corpo.get("model", ""), resposta.get("usage"))
        return resposta


def _resultado_bloqueado(sonda, agente, erro):
    """O registro de uma execução que quebrou por fora do laço (exceção inesperada): BLOQUEADA, com o erro."""
    r = Resultado(sonda=sonda, mundo=None, modelo=fichas.modelo_da_api(agente.modelo),
                  esforco=fichas.esforco_da_api(agente.esforco) or "padrão",
                  erro=f"exceção na execução: {type(erro).__name__}: {erro}")
    return r.avaliar()


def main(argv=None):
    a = argumentos(sys.argv[1:] if argv is None else argv)
    sondas = escolher_sondas(a)
    if a.listar:
        largura = max((len(s.id) for s in sondas), default=10)
        largura_ficha = max((len(s.ficha) for s in sondas), default=10)
        for s in sondas:
            print(f"{s.id:{largura}} {s.ficha:{largura_ficha}} {s.titulo}")
        return 0
    base = fichas.montar(a.variante)
    if a.simular:
        return simular(sondas, base)
    configs = configuracoes(a, base)
    trabalho = [(rotulo, agentes, s, k) for rotulo, agentes in configs for s in sondas for k in range(a.repeticoes)]
    print(f"{len(trabalho)} execuções: {len(sondas)} sondas x {len(configs)} configuração(ões) x {a.repeticoes} "
          f"repetição(ões), variante {a.variante}, até {a.paralelo} em paralelo.")
    for rotulo, agentes in configs:
        usados = sorted({s.ficha for s in sondas})
        print(f"  {rotulo}: " + ", ".join(f"{f}={agentes[f].modelo}/{agentes[f].esforco or 'padrão'}" for f in usados))
    estimativa = sum(estimar_custo(agentes[s.ficha]) for _, agentes, s, _ in trabalho)
    print(f"  estimativa grosseira: US$ {estimativa:.2f} ({VOLTAS_ESTIMADAS} voltas por execução; a real pode ser a "
          "metade ou o dobro)")
    if a.seco:
        return 0
    try:
        transporte = api.Transporte()
    except api.ErroApi as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 2

    # Duas rodadas no mesmo segundo não podem cair na mesma pasta: sufixo aleatório.
    saida = a.saida or RESULTADOS / (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + os.urandom(2).hex())
    saida.mkdir(parents=True, exist_ok=True)
    trava, gasto, resultados = threading.Lock(), [0.0], []
    com_teto = _TransporteComTeto(transporte, gasto, trava, a.orcamento)
    arquivo = (saida / "resultados.jsonl").open("w", encoding="utf-8")
    nao_iniciadas = [0]

    def rodar(item):
        rotulo, agentes, s, k = item
        with trava:
            if a.orcamento is not None and gasto[0] >= a.orcamento:
                nao_iniciadas[0] += 1
                return None
        try:
            r = executor.executar(s, agentes[s.ficha], transporte=com_teto, max_voltas=a.max_voltas)
        except Exception as erro:  # um bug na execução vira uma BLOQUEADA no relatório, não um silêncio
            r = _resultado_bloqueado(s, agentes[s.ficha], erro)
        dados = r.para_json()
        dados.update({"configuracao": rotulo, "repeticao": k + 1, "variante": a.variante})
        with trava:
            resultados.append(dados)
            arquivo.write(json.dumps(dados, ensure_ascii=False) + "\n")
            arquivo.flush()
            print(f"  {r.estado:9} {s.id} [{rotulo} #{k + 1}] {r.voltas} voltas, US$ {r.custo:.4f}"
                  + (f" ({r.erro[:120]})" if r.erro else ""), flush=True)
        return dados

    try:
        with ThreadPoolExecutor(max_workers=a.paralelo) as pool:
            for futuro in as_completed([pool.submit(rodar, t) for t in trabalho]):
                futuro.result()
    finally:
        arquivo.close()

    linhas = relatorio.agregar(resultados)
    comparacao = None
    if a.comparar:
        caminho = Path(a.comparar)
        if caminho.is_file():
            comparacao = relatorio.comparar(linhas, json.loads(caminho.read_text(encoding="utf-8")))
        else:
            print(f"aviso: sem linha de base em {caminho}; nada a comparar", file=sys.stderr)
    recomendacao = relatorio.recomendar(relatorio.por_configuracao(linhas)) if a.varrer else None
    pulados = nao_iniciadas[0]
    bloqueadas = sum(1 for d in resultados if d["estado"] == BLOQUEADO)
    cabecalho = (f"Variante `{a.variante}`, {a.repeticoes} repetição(ões) por sonda."
                 + (f" {pulados} execução(ões) não iniciadas: o orçamento de US$ {a.orcamento} acabou." if pulados else "")
                 + (f" {bloqueadas} execução(ões) bloqueadas (rede, chave, limite, recusa ou exceção)." if bloqueadas else ""))
    if a.comparar and a.repeticoes < 5:
        nota = (f"Com {a.repeticoes} repetição(ões) por sonda, uma só falha move a taxa em {100 / a.repeticoes:.0f} "
                f"pontos, mais que a tolerância de {relatorio.TOLERANCIA_REGRESSAO * 100:.0f}: a comparação oscila. "
                "Use 5 repetições ou mais.")
        cabecalho += " " + nota
        print(f"aviso: {nota}", file=sys.stderr)
    texto = relatorio.markdown(linhas, comparacao, recomendacao, cabecalho)
    (saida / "relatorio.md").write_text(texto, encoding="utf-8")
    relatorio.gravar_json(saida / "resumo.json", {"sondas": linhas, "configuracoes": relatorio.por_configuracao(linhas),
                                                  "recomendacao": recomendacao, "comparacao": comparacao})
    if a.gravar_linha_de_base:
        existente = json.loads(LINHA_DE_BASE.read_text(encoding="utf-8")) if LINHA_DE_BASE.is_file() else None
        mesclada, atualizadas, mantidas = relatorio.mesclar_linha_de_base(existente, relatorio.linha_de_base(linhas, a.variante))
        relatorio.gravar_json(LINHA_DE_BASE, mesclada)
        print(f"linha de base gravada em {LINHA_DE_BASE}: {len(atualizadas)} chave(s) atualizada(s), "
              f"{len(mantidas)} mantida(s) como estavam")
        for chave in atualizadas:
            print(f"  atualizada: {chave}")
    print(texto)
    print(f"resultados em {saida}")
    if comparacao is not None:
        for c in comparacao:
            if c.get("ausente"):
                print(f"aviso: a sonda {c['sonda']} ({c['modelo']}/{c['esforco']}) está na linha de base e não rodou agora",
                      file=sys.stderr)
    if comparacao and any(c["regressao"] for c in comparacao):
        return 1
    if a.comparar and bloqueadas:
        print(f"erro: {bloqueadas} execução(ões) bloqueada(s): a comparação não vale (API fora do ar não é aprovação)",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
