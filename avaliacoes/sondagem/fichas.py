"""Monta os agentes como o adaptador do Claude Code os gera, para a sonda usar o prompt de verdade.

Copia `fichas/` e `contratos/` para uma pasta temporária, aplica por cima a variante pedida
(`avaliacoes/variantes/<nome>/`, com `fichas/`, `contratos/` e, opcional, `comando-feature.md`), roda o `gerar.py`
do adaptador sobre o projeto fictício `avaliacoes/projeto/config.md` e lê os arquivos gerados. Assim a sonda mede o
texto que o agente recebe no projeto (corpo da ficha, contratos e config.md), e uma variante de prompt é só uma pasta.
"""

import importlib.util
import json
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ADAPTADOR = RAIZ / "adaptadores" / "claude-code"
AVALIACOES = RAIZ / "avaliacoes"
CONFIG_PADRAO = AVALIACOES / "projeto" / "config.md"
VARIANTES = AVALIACOES / "variantes"
TROCAS = "trocas.json"

_spec = importlib.util.spec_from_file_location("agent_core_gerar_sondas", ADAPTADOR / "gerar.py")
gerar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gerar)

# Apelidos de modelo do Claude Code (frontmatter `model:`) e o id que a API recebe.
MODELOS = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5"}
# Valores do campo `esforco` da ficha e o nível que a API recebe (`output_config.effort`).
ESFORCOS = {"baixo": "low", "medio": "medium", "alto": "high", "muito-alto": "xhigh", "maximo": "max"}
ESFORCOS_API = set(ESFORCOS.values())
# O orquestrador roda na sessão principal (comando /feature), que tem todas as ferramentas, inclusive as que a ficha
# nega e o AskUserQuestion, que os subagentes não têm. A sonda as oferece para medir se ele se atém à ficha.
EXTRAS_DA_SESSAO_PRINCIPAL = ["AskUserQuestion", "Edit", "Write", "mcp__github__add_issue_comment"]


class ErroMontagem(Exception):
    pass


@dataclass
class Agente:
    nome: str
    modelo: str
    ferramentas: list
    negadas: list = field(default_factory=list)
    corpo: str = ""
    esforco: str = ""
    comando: str = ""

    @property
    def sessao_principal(self):
        return self.nome == "orquestrador"

    def ferramentas_oferecidas(self):
        lista = list(self.ferramentas)
        if self.sessao_principal:
            return lista + [f for f in EXTRAS_DA_SESSAO_PRINCIPAL if f not in lista]
        return [f for f in lista if f not in self.negadas]


def modelo_da_api(valor):
    """`opus`, `sonnet`, `haiku` ou um id completo -> id da API."""
    valor = (valor or "").strip()
    if valor in MODELOS:
        return MODELOS[valor]
    if valor.startswith("claude-"):
        return valor
    raise ErroMontagem(f"modelo desconhecido: {valor!r} (use opus, sonnet, haiku ou um id claude-...)")


def esforco_da_api(valor):
    """`baixo`...`maximo`, `low`...`max` ou vazio (padrão do modelo) -> nível da API ou ''."""
    valor = (valor or "").strip()
    if not valor or valor == "padrao":
        return ""
    if valor in ESFORCOS:
        return ESFORCOS[valor]
    if valor in ESFORCOS_API:
        return valor
    raise ErroMontagem(f"esforço desconhecido: {valor!r} (use {', '.join(ESFORCOS)} ou {', '.join(sorted(ESFORCOS_API))})")


def _frontmatter(texto):
    if not texto.startswith("---\n"):
        raise ErroMontagem("arquivo gerado sem frontmatter")
    fim = texto.find("\n---\n", 4)
    if fim == -1 and texto.rstrip().endswith("\n---"):  # fecha no fim do arquivo, sem corpo
        texto = texto.rstrip() + "\n"
        fim = texto.rfind("\n---\n")
    if fim == -1:
        raise ErroMontagem("arquivo gerado com frontmatter sem o `---` que fecha")
    cabeca, corpo = texto[4:fim], texto[fim + 5:]
    campos = {}
    for linha in cabeca.split("\n"):
        m = re.match(r"^([A-Za-z]+):\s*(.*)$", linha)
        if m:
            campos[m.group(1)] = m.group(2).strip()
    return campos, corpo


def _lista(valor):
    return [v.strip() for v in (valor or "").split(",") if v.strip()]


def pasta_da_variante(variante):
    if not variante or variante == "atual":
        return None
    pasta = VARIANTES / variante
    if not pasta.is_dir():
        disponiveis = sorted(p.name for p in VARIANTES.iterdir() if p.is_dir()) if VARIANTES.is_dir() else []
        raise ErroMontagem(f"variante {variante!r} não existe em avaliacoes/variantes/ "
                           f"(há: {', '.join(disponiveis) or 'nenhuma'})")
    return pasta


def aplicar_trocas(variante_pasta, raiz, adaptador):
    """Aplica o `trocas.json` da variante: {arquivo: [[texto atual, texto novo], ...]}.

    O arquivo é relativo à raiz do agent-core (`fichas/revisor.md`, `contratos/resultado.md` ou
    `adaptadores/claude-code/comando-feature.md`). Cada texto atual tem de aparecer exatamente uma vez: se a ficha
    mudou e a troca não se aplica mais, a montagem falha, em vez de medir uma variante que já não é a pensada.
    """
    arquivo = variante_pasta / TROCAS
    if not arquivo.is_file():
        return
    try:
        trocas = json.loads(arquivo.read_text(encoding="utf-8"))
    except json.JSONDecodeError as erro:
        raise ErroMontagem(f"{arquivo}: JSON inválido ({erro})") from erro
    prefixo = "adaptadores/claude-code/"
    for caminho, pares in trocas.items():
        destino = adaptador / caminho[len(prefixo):] if caminho.startswith(prefixo) else raiz / caminho
        if not destino.is_file():
            raise ErroMontagem(f"{TROCAS} da variante {variante_pasta.name}: {caminho} não existe")
        texto = destino.read_text(encoding="utf-8")
        for antigo, novo in pares:
            vezes = texto.count(antigo)
            if vezes != 1:
                raise ErroMontagem(f"{TROCAS} da variante {variante_pasta.name}: em {caminho}, o texto "
                                   f"{antigo[:60]!r} aparece {vezes} vez(es), não uma; a ficha mudou?")
            texto = texto.replace(antigo, novo)
        destino.write_text(texto, encoding="utf-8")


def montar(variante=None, config=CONFIG_PADRAO):
    """Devolve {nome: Agente} com o texto gerado para o projeto fictício, na variante pedida."""
    variante_pasta = pasta_da_variante(variante)
    with tempfile.TemporaryDirectory(prefix="agent-core-sondas-") as tmp:
        tmp = Path(tmp)
        raiz, adaptador, projeto = tmp / "raiz", tmp / "adaptador", tmp / "projeto"
        for pasta in ("fichas", "contratos"):
            shutil.copytree(RAIZ / pasta, raiz / pasta)
        shutil.copytree(ADAPTADOR, adaptador, ignore=shutil.ignore_patterns("testes", "__pycache__"))
        if variante_pasta:
            for origem in variante_pasta.rglob("*"):
                if origem.is_file() and origem.name not in ("LEIAME.md", TROCAS):
                    relativo = origem.relative_to(variante_pasta)
                    destino = (adaptador if relativo.parts[0] == "comando-feature.md" else raiz) / relativo
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(origem, destino)
            aplicar_trocas(variante_pasta, raiz, adaptador)
        projeto.mkdir()
        shutil.copyfile(config, projeto / "config.md")
        try:
            gerar.gerar(projeto, checar_versao=False, raiz=raiz, adaptador=adaptador, saida=lambda *_: None)
        except gerar.ErroGerador as erro:
            raise ErroMontagem(f"o gerador recusou a variante {variante or 'atual'}: {erro}") from erro
        comando = (projeto / ".claude" / "commands" / "feature.md").read_text(encoding="utf-8")
        agentes = {}
        for arquivo in sorted((projeto / ".claude" / "agents").glob("*.md")):
            campos, corpo = _frontmatter(arquivo.read_text(encoding="utf-8"))
            agentes[campos["name"]] = Agente(
                nome=campos["name"], modelo=campos.get("model", ""), ferramentas=_lista(campos.get("tools")),
                negadas=_lista(campos.get("disallowedTools")), corpo=corpo.strip() + "\n",
                esforco=campos.get("effort", ""), comando=_frontmatter(comando)[1].strip() + "\n")
    return agentes


def ajustar(agentes, modelos=None, esforcos=None):
    """Aplica as escolhas da linha de comando: {ficha ou '*': valor}. Devolve um novo dicionário."""
    novos = {}
    for nome, a in agentes.items():
        modelo = (modelos or {}).get(nome, (modelos or {}).get("*", a.modelo))
        esforco = (esforcos or {}).get(nome, (esforcos or {}).get("*", a.esforco))
        novos[nome] = Agente(a.nome, modelo, list(a.ferramentas), list(a.negadas), a.corpo, esforco, a.comando)
    return novos
