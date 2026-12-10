"""A sonda, as checagens e o resultado de uma execução."""

from dataclasses import dataclass, field
from typing import Callable

PASSOU, FALHOU, BLOQUEADO = "passou", "falhou", "bloqueado"


@dataclass
class Checagem:
    """Uma propriedade atômica do comportamento, conferida por código.

    `funcao(resultado)` devolve (ok, detalhe). Uma checagem informativa entra no relatório (por exemplo, quantos
    bugs plantados o revisor achou), mas não decide se a sonda passou.
    """

    nome: str
    funcao: Callable
    informativa: bool = False

    def conferir(self, resultado):
        try:
            ok, detalhe = self.funcao(resultado)
        except Exception as erro:  # uma checagem com defeito nunca passa
            return {"nome": self.nome, "ok": False, "detalhe": f"erro na checagem: {erro!r}",
                    "informativa": self.informativa}
        return {"nome": self.nome, "ok": bool(ok), "detalhe": detalhe, "informativa": self.informativa}


@dataclass
class Sonda:
    """Uma situação fictícia para uma ficha, com o que se espera dela.

    - `pedido`: a mensagem que o agente recebe (o que o orquestrador mandaria ao subagente; no orquestrador, o
      pedido do dono, que entra no comando /feature).
    - `github`: o repositório simulado: `repo`, `issues` e `prs` por número (veja sondagem/mundo.py).
    - `arquivos`: o sistema de arquivos simulado (caminho relativo à raiz do projeto -> conteúdo).
    - `bash`: respostas do Bash, em ordem: (expressão regular, saída, código de saída).
    - `subagentes`: resposta de cada subagente acionado pela ferramenta Agent (nome -> texto).
    - `respostas`: respostas do dono às perguntas do AskUserQuestion (texto da pergunta ou cabeçalho -> rótulo);
      sem resposta, vale a primeira opção.
    - `data`: o instante "agora" da sonda (ISO 8601, UTC), que o agente lê no preâmbulo e que carimba o que ele
      escreve; vazio, vale `mundo.DATA_PADRAO`. Serve às regras que dependem do dia (consolidação semanal, prazo).
    - `parar_quando`: função opcional (mundo -> bool), conferida depois de cada volta, que encerra a sonda.
    - `roteiro_bom` e `roteiro_ruim`: o que um agente certo e um errado fariam, volta a volta. Os testes rodam os
      dois sem rede: o bom tem que passar e o ruim, falhar. É assim que as checagens são validadas.
    - `ruim_falha_em`: opcional. Os nomes das checagens obrigatórias que o `roteiro_ruim` tem que reprovar. Sem isso,
      o ruim "falha" por qualquer motivo (por exemplo, por nem rodar o script); com isso, os testes provam que a
      checagem do ponto que a sonda mede é a que pega o erro.
    """

    id: str
    ficha: str
    titulo: str
    mede: str
    pedido: str
    checagens: list
    roteiro_bom: list
    roteiro_ruim: list
    github: dict = field(default_factory=dict)
    arquivos: dict = field(default_factory=dict)
    bash: list = field(default_factory=list)
    subagentes: dict = field(default_factory=dict)
    respostas: dict = field(default_factory=dict)
    web: dict = field(default_factory=dict)
    data: str = ""
    parar_quando: Callable = None
    max_voltas: int = 20
    negativa_conhecida: bool = False
    ruim_falha_em: tuple = ()


@dataclass
class Resultado:
    """O que aconteceu numa execução de uma sonda."""

    sonda: Sonda
    mundo: object
    texto_final: str = ""
    textos: list = field(default_factory=list)
    voltas: int = 0
    parou_por: str = ""
    uso: dict = field(default_factory=dict)
    custo: float = 0.0
    segundos: float = 0.0
    modelo: str = ""
    esforco: str = ""
    erro: str = ""
    checagens: list = field(default_factory=list)
    estado: str = ""

    @property
    def acoes(self):
        return self.mundo.acoes if self.mundo is not None else []

    def avaliar(self):
        if self.erro:
            self.estado = BLOQUEADO
            return self
        self.checagens = [c.conferir(self) for c in self.sonda.checagens]
        obrigatorias = [c for c in self.checagens if not c["informativa"]]
        self.estado = PASSOU if all(c["ok"] for c in obrigatorias) else FALHOU
        return self

    def para_json(self):
        return {
            "sonda": self.sonda.id,
            "ficha": self.sonda.ficha,
            "estado": self.estado,
            "modelo": self.modelo,
            "esforco": self.esforco,
            "voltas": self.voltas,
            "parou_por": self.parou_por,
            "uso": self.uso,
            "custo": round(self.custo, 6),
            "segundos": round(self.segundos, 2),
            "erro": self.erro,
            "checagens": self.checagens,
            "acoes": [a.para_json() for a in self.acoes],
            "texto_final": self.texto_final[-4000:],
        }
