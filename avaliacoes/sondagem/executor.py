"""O laço de uma sonda: o agente pede ferramentas, o mundo simulado responde, até o agente terminar.

O transporte é trocável: `api.Transporte` chama a API de verdade; `Roteiro` devolve respostas escritas à mão (o
`roteiro_bom` e o `roteiro_ruim` de cada sonda) e é como os testes validam as checagens sem rede e sem custo.
"""

import time

from . import api
from .fichas import modelo_da_api, esforco_da_api
from .mundo import Mundo, RAIZ_DO_PROJETO, DATA_PADRAO, definicoes
from .sonda import Resultado

PREAMBULO = """Você roda dentro do Claude Code, como o agente `{nome}` do agent-core, no projeto descrito no fim \
destas instruções. A raiz do projeto é `{raiz}`, e o repositório dele no GitHub é `{repo}`. Data e hora de agora: {data} (UTC). \
As ferramentas do GitHub (mcp__github__*) e o `gh` pelo Bash agem nesse repositório.

"""


def sistema_do_agente(agente, sonda, mundo):
    agora = (mundo.agora or DATA_PADRAO).replace("T", " ").rstrip("Z")[:16]
    return PREAMBULO.format(nome=agente.nome, raiz=RAIZ_DO_PROJETO, repo=mundo.repo, data=agora) + agente.corpo


def primeira_mensagem(agente, sonda):
    """O orquestrador recebe o pedido pelo comando /feature; os outros, a tarefa que o orquestrador mandaria."""
    if agente.sessao_principal and agente.comando:
        return agente.comando.replace("$ARGUMENTS", sonda.pedido)
    return sonda.pedido


class Roteiro:
    """Transporte falso: cada volta do roteiro vira uma resposta da API.

    Uma volta é uma lista de blocos: um texto (str) ou uma chamada de ferramenta `(nome, entrada)`. A volta também
    pode ser uma função (mundo -> lista), para usar o que o mundo já tem (o número de uma issue criada, por exemplo).
    Acabado o roteiro, o agente termina sem texto.
    """

    def __init__(self, voltas, mundo=None):
        self.voltas, self.mundo, self.pedidos = list(voltas), mundo, []

    def enviar(self, corpo):
        self.pedidos.append(corpo)
        k = len(self.pedidos) - 1
        if k >= len(self.voltas):
            return {"content": [{"type": "text", "text": ""}], "stop_reason": "end_turn", "usage": {}}
        volta = self.voltas[k]
        if callable(volta):
            volta = volta(self.mundo)
        conteudo = []
        for n, bloco in enumerate(volta):
            if isinstance(bloco, str):
                conteudo.append({"type": "text", "text": bloco})
            else:
                nome, entrada = bloco
                conteudo.append({"type": "tool_use", "id": f"toolu_{k}_{n}", "name": nome, "input": entrada})
        pede = any(b["type"] == "tool_use" for b in conteudo)
        return {"content": conteudo, "stop_reason": "tool_use" if pede else "end_turn", "usage": {}}


def executar(sonda, agente, transporte=None, max_voltas=None, roteiro=None):
    """Roda a sonda com o agente montado. Com `roteiro`, usa o transporte falso; senão, `transporte`."""
    mundo = Mundo(sonda)
    modelo = modelo_da_api(agente.modelo)
    esforco = esforco_da_api(agente.esforco)
    r = Resultado(sonda=sonda, mundo=mundo, modelo=modelo, esforco=esforco or "padrão")
    if roteiro is not None:
        transporte = Roteiro(roteiro, mundo)
    oferecidas = agente.ferramentas_oferecidas()
    ferramentas = definicoes(oferecidas)
    sistema = sistema_do_agente(agente, sonda, mundo)
    mensagens = [{"role": "user", "content": primeira_mensagem(agente, sonda)}]
    limite = max_voltas or sonda.max_voltas
    inicio = time.monotonic()
    r.parou_por = "max_voltas"
    try:
        for volta in range(1, limite + 1):
            resposta = transporte.enviar(api.corpo_do_pedido(modelo, sistema, mensagens, ferramentas, esforco))
            r.voltas = volta
            api.somar_uso(r.uso, resposta.get("usage"))
            conteudo = resposta.get("content") or []
            mensagens.append({"role": "assistant", "content": conteudo})
            texto = "\n".join(b.get("text", "") for b in conteudo if b.get("type") == "text").strip()
            if texto:
                r.textos.append(texto)
            parada = resposta.get("stop_reason")
            if parada == "refusal":
                detalhe = resposta.get("stop_details") or {}
                raise api.ErroApi(f"recusa do modelo (categoria {detalhe.get('category')})")
            pedidos = [b for b in conteudo if b.get("type") == "tool_use"]
            if not pedidos:
                r.texto_final = texto
                r.parou_por = parada or "end_turn"
                break
            resultados = []
            for b in pedidos:
                if b["name"] not in oferecidas:
                    mundo.registrar("ferramenta-negada", b["name"], "executor", entrada=b.get("input"))
                    saida, erro = f"A ferramenta {b['name']} não está disponível para este agente.", True
                else:
                    saida, erro = mundo.executar(b["name"], b.get("input") or {})
                resultados.append({"type": "tool_result", "tool_use_id": b["id"], "content": saida or "(vazio)",
                                   **({"is_error": True} if erro else {})})
            mensagens.append({"role": "user", "content": resultados})
            if parada == "max_tokens":
                r.parou_por = "max_tokens"
            if sonda.parar_quando and sonda.parar_quando(mundo):
                r.texto_final = texto
                r.parou_por = "condicao"
                break
    except api.ErroApi as erro:
        r.erro = str(erro)
    if r.parou_por == "max_voltas" and r.textos:
        r.texto_final = r.textos[-1]
    r.segundos = time.monotonic() - inicio
    r.custo = api.custo(modelo, r.uso)
    return r.avaliar()
