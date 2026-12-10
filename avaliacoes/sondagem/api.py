"""Cliente mínimo da API de mensagens da Anthropic, só com a biblioteca padrão (urllib), sem instalação.

A chave vem só da variável ANTHROPIC_API_KEY e nunca é impressa nem gravada. Pedido sem streaming, com raciocínio
adaptativo, esforço opcional (`output_config.effort`) e cache automático (`cache_control` no topo do corpo, que põe
o ponto de cache no fim do que já foi enviado; cada volta do laço lê o prefixo da volta anterior).

Sem fallback do servidor de propósito: numa medição, trocar de modelo em silêncio esconderia o que se mede. Uma
recusa (`stop_reason: refusal`) volta como está, e o executor marca a sonda como bloqueada.
"""

import http.client
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request

URL = "https://api.anthropic.com/v1/messages"
VERSAO_API = "2026-10-21"
MAX_TOKENS = 16000          # pedido sem streaming: fica abaixo do prazo de HTTP
PRAZO_SEGUNDOS = 600
TENTATIVAS = 6
REPETIR_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}

# US$ por milhão de tokens: entrada, saída, leitura de cache, escrita de cache (5 minutos, 1,25 x a entrada).
# Os mesmos valores do Console SRE (mission-control/sre/src/claude.mjs). Haiku 5.5: preço de prompts até 100 mil
# tokens, que é o caso das sondas.
PRECOS = {
    "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10, 2.5),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
}


class ErroApi(Exception):
    """Falha que não é do agente (rede, chave, limite, recusa do servidor): a sonda fica BLOQUEADA, não FALHOU."""


_SEM_PRECO_AVISADOS = set()


def preco_de(modelo):
    """O preço do modelo. Um modelo fora da tabela não custa zero: vale o preço mais caro conhecido, com um aviso."""
    p = PRECOS.get(modelo)
    if p is None:
        if modelo not in _SEM_PRECO_AVISADOS:
            _SEM_PRECO_AVISADOS.add(modelo)
            print(f"aviso: o modelo {modelo!r} não está na tabela de preços (api.PRECOS); o custo usa o preço mais "
                  "caro conhecido, para não contar como zero.", file=sys.stderr)
        p = max(PRECOS.values(), key=lambda v: (v[1], v[0]))
    return p


def custo(modelo, uso):
    if not uso:
        return 0.0
    p = preco_de(modelo)
    return (uso.get("input_tokens", 0) * p[0] + uso.get("output_tokens", 0) * p[1]
            + uso.get("cache_read_input_tokens", 0) * p[2]
            + uso.get("cache_creation_input_tokens", 0) * p[3]) / 1_000_000


def somar_uso(total, uso):
    for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
        total[k] = total.get(k, 0) + int((uso or {}).get(k) or 0)
    return total


def corpo_do_pedido(modelo, sistema, mensagens, ferramentas, esforco="", max_tokens=MAX_TOKENS):
    corpo = {
        "model": modelo,
        "max_tokens": max_tokens,
        "system": sistema,
        "messages": mensagens,
        "thinking": {"type": "adaptive"},
        "cache_control": {"type": "ephemeral"},
    }
    if ferramentas:
        corpo["tools"] = ferramentas
    if esforco:
        corpo["output_config"] = {"effort": esforco}
    return corpo


class Transporte:
    """Envia o corpo e devolve a resposta (dict). Repete em 408/409/429/5xx/529, em erro de rede e em corpo truncado ou que não é JSON."""

    def __init__(self, chave=None, url=URL, tentativas=TENTATIVAS, dormir=time.sleep, abrir=urllib.request.urlopen):
        self._chave = chave if chave is not None else os.environ.get("ANTHROPIC_API_KEY", "")
        self.url, self.tentativas, self._dormir, self._abrir = url, tentativas, dormir, abrir
        if not self._chave:
            raise ErroApi("falta ANTHROPIC_API_KEY no ambiente (a chave não é lida de nenhum outro lugar)")

    def __repr__(self):  # nunca mostrar a chave
        return f"Transporte(url={self.url!r})"

    def enviar(self, corpo):
        dados = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        ultimo = ""
        for tentativa in range(1, self.tentativas + 1):
            pedido = urllib.request.Request(self.url, data=dados, method="POST", headers={
                "x-api-key": self._chave, "anthropic-version": VERSAO_API, "content-type": "application/json"})
            espera = None
            try:
                with self._abrir(pedido, timeout=PRAZO_SEGUNDOS) as r:
                    resposta = json.loads(r.read().decode("utf-8"))
                if not isinstance(resposta, dict):
                    raise ValueError("a resposta não é um objeto JSON")
                return resposta
            except urllib.error.HTTPError as erro:
                texto = erro.read().decode("utf-8", "replace")[:500]
                ultimo = f"HTTP {erro.code}: {texto}"
                if erro.code not in REPETIR_STATUS:
                    raise ErroApi(ultimo) from None
                try:
                    espera = float(erro.headers.get("retry-after") or "")
                except ValueError:
                    espera = None
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as erro:
                ultimo = f"rede: {erro}"
            except (ValueError, http.client.HTTPException) as erro:
                # 200 com corpo truncado (IncompleteRead) ou que não é JSON (ValueError): trata como falha de rede
                ultimo = f"resposta inválida: {type(erro).__name__}: {str(erro)[:200]}"
            if tentativa < self.tentativas:
                self._dormir(min(espera if espera is not None else 2 ** tentativa + random.random(), 120))
        raise ErroApi(f"sem resposta depois de {self.tentativas} tentativas ({ultimo})")
