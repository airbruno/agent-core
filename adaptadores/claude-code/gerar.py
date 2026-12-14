#!/usr/bin/env python3
"""Gerador do adaptador do Claude Code (agent-core).

Lê as fichas neutras deste repositório e o config.md de um projeto e grava,
no projeto:
- .claude/agents/<agente>.md: um arquivo de agente por ficha;
- .claude/commands/feature.md: o comando para iniciar a feature;
- .claude/hooks/agent-core-bloqueio-principal.py: o gancho de bloqueio, com agent-core-topicos.py e
  agent-core-gerar.py, que ele usa para conferir o merge automático do PR final;
- .claude/hooks/agent-core-vault.py: o gancho que clona o vault, se declarado;
- .claude/hooks/agent-core-ao-vivo.py: o gancho que publica o estado da sessão para o Mission Control,
  com `ao-vivo: sim`;
- .claude/settings.json: os ganchos e as regras de bloqueio, mesclados no que já existe;
- .github/workflows/agent-core-despachante.yml, .github/workflows/agent-core-agente.yml e .github/agent-core/:
  o despachante no GitHub Actions (adaptadores/managed-agents), com `despachante: sim`;
- .github/workflows/agent-core-aviso.yml e .github/agent-core/aviso.py: o aviso ao dono do projeto
  (adaptadores/avisos), com `aviso-dono: sim`;
- .claude/agent-core.json: a tabela de modelos aplicada e o que foi gerado;
- .gitignore: as pastas locais do agent-core, quando faltam.

Uso:
  python3 adaptadores/claude-code/gerar.py <pasta-do-projeto> [--sem-checar-versao] [--substituir]

Só usa a biblioteca padrão. As fichas são lidas com um leitor de YAML restrito
ao subconjunto definido em fichas/ESQUEMA.md; qualquer coisa fora dele é erro.
"""

import argparse
import fnmatch
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

ADAPTADOR = Path(__file__).resolve().parent
RAIZ = ADAPTADOR.parent.parent
MARCADOR = "<!-- Gerado pelo agent-core"
NOME_GANCHO = "agent-core-bloqueio-principal.py"
NOME_GANCHO_VAULT = "agent-core-vault.py"
NOME_GANCHO_AO_VIVO = "agent-core-ao-vivo.py"
# Despachante (docs/CONTRATO.md, "Despachante"): os arquivos que vão para o projeto, de adaptadores/managed-agents.
WORKFLOWS_DESPACHANTE = ["agent-core-despachante.yml", "agent-core-agente.yml"]
SCRIPTS_DESPACHANTE = ["despachante.py", "tabela.py"]
# Aviso ao dono (docs/CONTRATO.md, "Aviso ao dono"): os arquivos que vão para o projeto, de adaptadores/avisos.
WORKFLOWS_AVISO = ["agent-core-aviso.yml"]
SCRIPTS_AVISO = ["aviso.py"]
AVISO_DESPACHANTE = """
- Despachante ligado (`despachante: sim` no `config.md`): aprovado o plano, crie as sub-issues, marque como `agente:pronto` as que não dependem de outra e termine a sessão com a devolução. Daí em diante o despachante, no GitHub Actions, aciona cada agente pelo que for publicado no GitHub; não acione o implementador nem os revisores nesta sessão.
"""
# Canal ao vivo (docs/CONTRATO.md, "Canal ao vivo"): os eventos em que o gancho roda e o matcher de cada um.
# None = sem matcher (o evento não tem ferramenta). O PreToolUse só vê o início de um subagente; o
# PostToolUse vê toda ferramenta, para o batimento e a ferramenta atual.
EVENTOS_AO_VIVO = {
    "SessionStart": "startup|resume|clear|compact",
    "UserPromptSubmit": None,
    "PreToolUse": "Agent|Task",
    "PostToolUse": "*",
    "Notification": None,
    "Stop": None,
    "SubagentStop": None,
    "SessionEnd": None,
}
TIMEOUT_AO_VIVO = 10
# Módulos que o gancho carrega no caminho que libera o merge automático (classificação por tópicos sensíveis e
# leitura do config.md). Ficam em .claude/hooks/, protegidos pelo próprio gancho como ele.
NOME_TOPICOS = "agent-core-topicos.py"
NOME_GERAR = "agent-core-gerar.py"
NOME_VEREDITO = "agent-core-veredito.py"
NOME_DIAGNOSTICO = "agent-core-diagnostico.py"
NOME_CONSOLIDAR = "agent-core-consolidar.py"
# O gancho de bloqueio vê o Bash, as ferramentas de edição (para proteger o próprio gancho, o settings.json
# e o .git do projeto) e toda ferramenta MCP, com qualquer nome de servidor: merge, escrita de arquivo, troca
# de base e etiquetas também passam por ferramentas MCP (update_pull_request, push_files...).
MATCHER_GANCHO = "Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*"
# Teto de tempo do gancho, em segundos. Em geral o gancho responde em menos de 1 s (prazo próprio de 15 s); o
# caminho que libera o merge automático lê a API com prazo próprio de 60 s, que fica sempre abaixo deste teto.
TIMEOUT_GANCHO = 90
PASTA_VAULT = ".vault"
PASTA_LOCAL = ".agent-core"
IGNORADOS = [f"{PASTA_LOCAL}/", f"{PASTA_VAULT}/"]

CAMPOS_FICHA = ["agente", "papel", "recebe", "devolve", "nivel-de-modelo", "esforco", "permissoes"]
CAMPOS_FICHA_OPCIONAIS = {"esforco"}
NIVEIS = ["rapido", "equilibrado", "forte"]
ESFORCOS = ["baixo", "medio", "alto", "muito-alto", "maximo"]

# Tópicos sensíveis (docs/CONTRATO.md, "Tópicos sensíveis"): lista fixa, que nenhum config.md desliga. Um PR final
# que toca algum deles fica para o dono. O projeto traduz cada tópico em caminhos no campo caminhos-<tópico>.
TOPICOS = [
    "financeiro", "dados-pessoais", "integridade-de-dados", "acesso-e-segredos", "dependencias",
    "producao-e-ci", "efeito-externo", "juridico-e-regulado", "governanca-dos-agentes",
]
CAMPOS_CAMINHOS_DE_TOPICO = [f"caminhos-{t}" for t in TOPICOS]
CAMPOS_CONFIG = [
    "projeto", "plataforma", "versao-agent-core",
    "modelo-rapido", "modelo-equilibrado", "modelo-forte",
    "repositorio-de-conhecimento", "repositorio-de-skills", "ci-externo",
    "comando-formatar", "comando-lint", "comando-testar",
    "branch-principal", "arquivos-de-risco", "pastas-sem-build",
    "auto-merge", "caminhos-texto", *CAMPOS_CAMINHOS_DE_TOPICO, "auto-merge-horario",
    "ao-vivo", "despachante", "aviso-dono",
]
CONFIG_OBRIGATORIOS = ["projeto", "plataforma", "versao-agent-core", "branch-principal"]
CONFIG_LISTAS = ["arquivos-de-risco", "pastas-sem-build", "caminhos-texto", *CAMPOS_CAMINHOS_DE_TOPICO]
# Merge automático (docs/CONTRATO.md, seção "Merge automático"). O gerador só valida; quem decide é o gate.
VALORES_AUTO_MERGE = ("nao", "texto", "sim")
# Campos da regra por nível de risco, que a regra por tópicos substituiu: o gerador recusa e diz para onde migrar.
CAMPOS_ANTIGOS = {
    "auto-merge-baixo": "auto-merge: texto",
    "auto-merge-medio": "auto-merge: sim",
    "risco-alto-caminhos": "caminhos-<tópico> (um campo por tópico sensível, como caminhos-financeiro)",
    "risco-baixo-caminhos": "caminhos-texto",
}
_HORA = r"(?:[01]\d|2[0-3]):[0-5]\d"
_HORARIO = re.compile(rf"^({_HORA})-({_HORA}) UTC([+-](?:[1-9]|1[0-4]))?$")
# Lista fixa do tópico governanca-dos-agentes, comparada sem diferenciar maiúsculas (depois de NFC). O gerador a
# usa só para recusar caminhos de texto que caiam nela; a classificação é do gate.
FIXA_PASTAS = [".claude", ".agent-core", ".github", ".githooks", ".husky", ".vscode", ".devcontainer", "ci_scripts"]
FIXA_ARQUIVOS_EM_QUALQUER_PASTA = ["CLAUDE.md", "AGENTS.md", ".mcp.json", ".gitattributes", ".gitmodules", ".npmrc"]
FIXA_ARQUIVOS_NA_RAIZ = ["config.md"]
MANIFESTOS_TXT = ["requirements*.txt", "constraints*.txt", "CMakeLists.txt"]
# Manifestos, lockfiles e imagens de contêiner, em qualquer pasta e sem diferenciar maiúsculas: tocam sempre o
# tópico dependencias, sem precisar de caminhos-dependencias (docs/CONTRATO.md, "Tópicos sensíveis").
MANIFESTOS = [
    'package.json', 'package-lock.json', 'npm-shrinkwrap.json', 'yarn.lock', 'pnpm-lock.yaml', 'pnpm-workspace.yaml',
    'bun.lock', 'bun.lockb', 'deno.json', 'deno.jsonc', 'deno.lock', 'requirements*.txt',
    'constraints*.txt', 'Pipfile', 'Pipfile.lock', 'pyproject.toml', 'poetry.lock', 'uv.lock',
    'setup.py', 'setup.cfg', 'go.mod', 'go.sum', 'go.work', 'Cargo.toml',
    'Cargo.lock', 'Gemfile', 'Gemfile.lock', '*.gemspec', 'Podfile', 'Podfile.lock',
    'Package.swift', 'Package.resolved', 'Cartfile', 'Cartfile.resolved', 'build.gradle', 'build.gradle.kts',
    'settings.gradle', 'settings.gradle.kts', 'libs.versions.toml', 'pom.xml', 'composer.json', 'composer.lock',
    'pubspec.yaml', 'pubspec.lock', 'mix.exs', 'mix.lock', '*.csproj', 'packages.config',
    'Directory.Packages.props', 'CMakeLists.txt', 'vcpkg.json', 'conanfile.txt', 'conanfile.py', 'Dockerfile',
    'Dockerfile.*', '*.dockerfile', 'Containerfile',
]


class ErroGerador(Exception):
    pass


# Leitor de YAML restrito -------------------------------------------------------

_CHAVE = re.compile(r"^([a-z][a-z0-9-]*):(?:\s+(.*))?$")


def ler_yaml_restrito(texto, origem):
    """Lê mapas, listas, '[]' e textos (simples ou entre aspas duplas)."""
    linhas = []
    for n, bruta in enumerate(texto.split("\n"), 1):
        if "\t" in bruta:
            raise ErroGerador(f"{origem}:{n}: tabulação não é aceita.")
        conteudo = bruta.strip()
        if not conteudo or conteudo.startswith("#"):
            continue
        linhas.append([n, len(bruta) - len(bruta.lstrip(" ")), conteudo])
    pos = 0

    def erro(n, msg):
        return ErroGerador(f"{origem}:{n}: {msg}")

    def escalar(valor, n):
        if valor == "[]":
            return []
        if valor.startswith('"'):
            if len(valor) < 2 or not valor.endswith('"'):
                raise erro(n, "texto entre aspas sem fechar.")
            try:
                return json.loads(valor)
            except json.JSONDecodeError:
                raise erro(n, "texto entre aspas inválido.")
        if valor[0] in "[]{}&*!|>'%@`" or ": " in valor or " #" in valor:
            raise erro(n, f"valor fora do formato aceito: {valor!r}. Use aspas duplas.")
        return valor

    def bloco(ind):
        return lista(ind) if linhas[pos][2].startswith("- ") else mapa(ind)

    def mapa(ind):
        nonlocal pos
        res = {}
        while pos < len(linhas):
            n, i, c = linhas[pos]
            if i < ind:
                break
            if i > ind:
                raise erro(n, "indentação inesperada.")
            if c.startswith("- "):
                break
            m = _CHAVE.match(c)
            if not m:
                raise erro(n, f"linha fora do formato 'campo: valor': {c!r}.")
            chave, valor = m.group(1), (m.group(2) or "").strip()
            if chave in res:
                raise erro(n, f"campo repetido: {chave}.")
            pos += 1
            if valor:
                res[chave] = escalar(valor, n)
            elif pos < len(linhas) and linhas[pos][1] > ind:
                res[chave] = bloco(linhas[pos][1])
            elif pos < len(linhas) and linhas[pos][1] == ind and linhas[pos][2].startswith("- "):
                res[chave] = lista(ind)
            else:
                raise erro(n, f"campo sem valor: {chave}.")
        return res

    def lista(ind):
        nonlocal pos
        res = []
        while pos < len(linhas):
            n, i, c = linhas[pos]
            if i < ind or (i == ind and not c.startswith("- ")):
                break
            if i > ind:
                raise erro(n, "indentação inesperada.")
            item = c[2:].strip()
            if _CHAVE.match(item):
                linhas[pos] = [n, ind + 2, item]
                res.append(mapa(ind + 2))
            else:
                res.append(escalar(item, n))
                pos += 1
        return res

    if not linhas:
        return {}
    resultado = mapa(0)
    if pos < len(linhas):
        raise erro(linhas[pos][0], "conteúdo fora da estrutura.")
    return resultado


# Esquema e fichas ---------------------------------------------------------------


def ler_esquema(raiz=RAIZ):
    texto = (raiz / "fichas" / "ESQUEMA.md").read_text(encoding="utf-8")

    def tabela(titulo):
        m = re.search(rf"^### {titulo}.*?(?=^#)", texto + "\n#", re.S | re.M)
        if not m:
            raise ErroGerador(f"fichas/ESQUEMA.md: seção '### {titulo}' não encontrada.")
        return re.findall(r"^\| `([^`]+)` \|", m.group(0), re.M)

    return set(tabela("Verbos")), set(tabela("Alvos"))


def separar_frontmatter(texto, origem):
    if not texto.startswith("---\n"):
        raise ErroGerador(f"{origem}: a ficha deve começar com '---'.")
    fim = texto.find("\n---\n", 4)
    if fim < 0:
        raise ErroGerador(f"{origem}: cabeçalho sem a linha '---' de fechamento.")
    return texto[4:fim], texto[fim + 5:].lstrip("\n")


def _permissao(item, origem, verbos, alvos):
    if not isinstance(item, dict):
        raise ErroGerador(f"{origem}: permissão deve ser 'verbo: alvo'.")
    via = item.get("via")
    resto = {k: v for k, v in item.items() if k != "via"}
    if len(resto) != 1:
        raise ErroGerador(f"{origem}: cada permissão tem exatamente um par verbo: alvo ({item}).")
    (verbo, alvo), = resto.items()
    if verbo not in verbos:
        raise ErroGerador(f"{origem}: verbo fora da lista fechada: {verbo}.")
    if alvo not in alvos:
        raise ErroGerador(f"{origem}: alvo fora da lista fechada: {alvo}.")
    if via not in (None, "pr"):
        raise ErroGerador(f"{origem}: 'via' só aceita 'pr'.")
    return f"{verbo}:{alvo}" + (":via-pr" if via else "")


def ler_ficha(caminho, verbos, alvos, raiz=RAIZ):
    origem = f"fichas/{caminho.name}"
    cabecalho, corpo = separar_frontmatter(caminho.read_text(encoding="utf-8"), origem)
    f = ler_yaml_restrito(cabecalho, origem)
    esperados = [c for c in CAMPOS_FICHA if c in f or c not in CAMPOS_FICHA_OPCIONAIS]
    if list(f.keys()) != esperados:
        raise ErroGerador(f"{origem}: campos devem ser, nesta ordem: {', '.join(CAMPOS_FICHA)} "
                          f"(opcional: {', '.join(sorted(CAMPOS_FICHA_OPCIONAIS))}).")
    if f["agente"] != caminho.stem:
        raise ErroGerador(f"{origem}: 'agente' deve ser '{caminho.stem}'.")
    if not isinstance(f["papel"], str):
        raise ErroGerador(f"{origem}: 'papel' deve ser texto.")
    for lado in ("recebe", "devolve"):
        v = f[lado]
        if not isinstance(v, dict) or not isinstance(v.get("descricao"), str) or set(v) - {"descricao", "contratos"}:
            raise ErroGerador(f"{origem}: '{lado}' tem 'descricao' e, opcional, 'contratos'.")
        for c in v.get("contratos", []):
            if not isinstance(c, str) or not c.startswith("contratos/") or not (raiz / c).is_file():
                raise ErroGerador(f"{origem}: contrato inexistente em '{lado}': {c}.")
    if f["nivel-de-modelo"] not in NIVEIS:
        raise ErroGerador(f"{origem}: 'nivel-de-modelo' deve ser {', '.join(NIVEIS)}.")
    if "esforco" in f and f["esforco"] not in ESFORCOS:
        raise ErroGerador(f"{origem}: 'esforco' deve ser {', '.join(ESFORCOS)}.")
    p = f["permissoes"]
    if not isinstance(p, dict) or list(p.keys()) != ["permitido", "negado"]:
        raise ErroGerador(f"{origem}: 'permissoes' tem 'permitido' e 'negado'.")
    f["permitido"] = [_permissao(i, origem, verbos, alvos) for i in p["permitido"]]
    f["negado"] = [_permissao(i, origem, verbos, alvos) for i in p["negado"]]
    f["corpo"] = corpo
    return f


def ler_fichas(raiz=RAIZ):
    verbos, alvos = ler_esquema(raiz)
    caminhos = sorted(p for p in (raiz / "fichas").glob("*.md") if p.name != "ESQUEMA.md")
    if not caminhos:
        raise ErroGerador("nenhuma ficha em fichas/.")
    return [ler_ficha(c, verbos, alvos, raiz) for c in caminhos]


# config.md ---------------------------------------------------------------------


def ler_config(caminho):
    if not caminho.is_file():
        raise ErroGerador(f"config.md não encontrado em {caminho.parent}.")
    texto = caminho.read_text(encoding="utf-8")
    return ler_config_texto(texto), texto


def ler_config_texto(texto):
    """Lê e valida o cabeçalho do config.md, do topo até a primeira linha em branco."""
    cabecalho = texto.split("\n\n", 1)[0].rstrip("\n")
    cfg = {}
    for n, linha in enumerate(cabecalho.split("\n"), 1):
        m = re.match(r"^([a-z][a-z0-9-]*):\s*(.*)$", linha)
        if not m:
            raise ErroGerador(f"config.md:{n}: linha fora do formato 'campo: valor': {linha!r}.")
        campo, valor = m.group(1), m.group(2).strip()
        if campo in CAMPOS_ANTIGOS:
            raise ErroGerador(
                f"config.md:{n}: {campo} é da regra antiga, por nível de risco; o merge automático agora é por "
                f"tópicos sensíveis. Use {CAMPOS_ANTIGOS[campo]} (docs/CONTRATO.md, \"Merge automático\").")
        if campo not in CAMPOS_CONFIG:
            raise ErroGerador(f"config.md:{n}: campo desconhecido: {campo}.")
        if campo in cfg:
            raise ErroGerador(f"config.md:{n}: campo repetido: {campo}.")
        if campo in CONFIG_LISTAS:
            valor = [v.strip() for v in valor.split(",") if v.strip()]
        cfg[campo] = valor
    faltando = [c for c in CONFIG_OBRIGATORIOS if not cfg.get(c)]
    if faltando:
        raise ErroGerador(f"config.md: faltam campos obrigatórios: {', '.join(faltando)}.")
    if cfg["plataforma"] != "claude-code":
        raise ErroGerador(f"config.md: plataforma '{cfg['plataforma']}' não é a deste adaptador (claude-code).")
    validar_merge_automatico(cfg)
    for campo in ("ao-vivo", "despachante", "aviso-dono"):
        if campo in cfg and cfg[campo] not in ("sim", "nao"):
            raise ErroGerador(f"config.md: {campo} deve ser 'sim' ou 'nao', sem acento (veio {cfg[campo]!r}).")
    return cfg


def _segmentos_do_caminho(campo, caminho):
    """Confere a sintaxe de um caminho do config.md e devolve as pastas dele."""
    segmentos = caminho[:-1].split("/") if caminho.endswith("/") else caminho.split("/")
    if (caminho.startswith("/") or "\\" in caminho or re.search(r"[?\[\]{}!]", caminho)
            or any(s in ("", ".", "..") for s in segmentos)
            or any("**" in s and s != "**" for s in segmentos)):
        raise ErroGerador(
            f"config.md: {campo}: caminho fora do formato: {caminho!r}. Use caminho relativo à raiz, "
            "com '/', e só os curingas '*' (dentro de uma pasta) e '**' (pasta inteira).")
    return segmentos


def _sem_caixa(texto):
    return unicodedata.normalize("NFC", texto).casefold()


def _conferir_caminho_texto(caminho, segmentos):
    if "*" in segmentos[0]:
        raise ErroGerador(
            f"config.md: caminhos-texto: caminho amplo demais: {caminho!r}. "
            "A primeira pasta não pode ter curinga.")
    if na_lista_fixa(segmentos):
        raise ErroGerador(
            f"config.md: caminhos-texto: {caminho!r} cai na lista fixa do tópico governanca-dos-agentes.")
    if e_manifesto_txt(segmentos[-1]):
        raise ErroGerador(f"config.md: caminhos-texto: {caminho!r} é um manifesto, que nunca é só texto.")


def na_lista_fixa(segmentos):
    """Diz se o caminho (em pastas) cai na lista fixa do tópico governanca-dos-agentes, sem diferenciar
    maiúsculas, depois de NFC."""
    segs = [_sem_caixa(s) for s in segmentos]
    pastas = {_sem_caixa(p) for p in FIXA_PASTAS}
    arquivos = {_sem_caixa(a) for a in FIXA_ARQUIVOS_EM_QUALQUER_PASTA}
    return (any(s in pastas for s in segs) or segs[-1] in arquivos
            or (len(segs) == 1 and segs[0] in {_sem_caixa(a) for a in FIXA_ARQUIVOS_NA_RAIZ}))


def e_manifesto_txt(nome):
    """Diz se o nome do arquivo é um manifesto .txt (requirements*.txt e afins), que nunca é só texto."""
    return any(fnmatch.fnmatchcase(_sem_caixa(nome), _sem_caixa(m)) for m in MANIFESTOS_TXT)


def e_manifesto(nome):
    """Diz se o nome do arquivo é manifesto, lockfile ou imagem de contêiner (MANIFESTOS): toca dependencias."""
    return any(fnmatch.fnmatchcase(_sem_caixa(nome), _sem_caixa(m)) for m in MANIFESTOS)


def avisos_merge_automatico(cfg):
    """Avisos que não recusam o config.md: com auto-merge: sim, os tópicos do jurídico sem caminhos
    ficam só com o julgamento dos revisores (docs/CONTRATO.md, "Switch e horário")."""
    if cfg.get("auto-merge") != "sim":
        return []
    return [f"auto-merge: sim sem {c}: esse tópico fica só com o julgamento dos revisores. "
            "Ponha nele os caminhos que tratam do assunto, inclusive os arquivos de texto de tela."
            for c in ("caminhos-dados-pessoais", "caminhos-juridico-e-regulado") if not cfg.get(c)]


def validar_merge_automatico(cfg):
    """Valida os campos do merge automático. Sem os campos, nada muda (vale 'auto-merge: nao')."""
    if cfg.get("ci-externo", "").strip().casefold() == "github-actions":
        raise ErroGerador(
            "config.md: ci-externo não pode ser github-actions: a prova da feature é um CI fora do GitHub Actions, "
            "e o check agregador 'CI ok' já é do GitHub Actions.")
    if "auto-merge" in cfg and cfg["auto-merge"] not in VALORES_AUTO_MERGE:
        raise ErroGerador(
            f"config.md: auto-merge deve ser 'nao', 'texto' ou 'sim', sem acento (veio {cfg['auto-merge']!r}).")
    for campo in ("caminhos-texto", *CAMPOS_CAMINHOS_DE_TOPICO):
        for caminho in cfg.get(campo, []):
            segmentos = _segmentos_do_caminho(campo, caminho)
            if campo == "caminhos-texto":
                _conferir_caminho_texto(caminho, segmentos)
    horario = cfg.get("auto-merge-horario")
    if horario:
        m = _HORARIO.match(horario)
        if not m:
            raise ErroGerador(
                f"config.md: auto-merge-horario fora do formato 'HH:MM-HH:MM UTC±H' (veio {horario!r}), "
                "por exemplo '08:00-20:00 UTC-3'.")
        if m.group(1) == m.group(2):
            raise ErroGerador("config.md: auto-merge-horario com início e fim iguais.")
    if cfg.get("auto-merge") == "sim" and not any(cfg.get(c) for c in CAMPOS_CAMINHOS_DE_TOPICO):
        raise ErroGerador(
            "config.md: auto-merge: sim (código também) exige ao menos um campo caminhos-<tópico> não vazio: "
            "traduza em caminhos os tópicos sensíveis que o projeto tem (como caminhos-financeiro).")


def versao_do_agent_core(raiz=RAIZ):
    try:
        r = subprocess.run(["git", "-C", str(raiz), "describe", "--tags", "--exact-match", "HEAD"],
                           capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


# Tradução ----------------------------------------------------------------------


def ler_traducao(adaptador=ADAPTADOR):
    return json.loads((adaptador / "traducao.json").read_text(encoding="utf-8"))


def modelos_aplicados(cfg, traducao):
    return {n: cfg.get(f"modelo-{n}") or traducao["niveis"][n] for n in NIVEIS}


def traduzir_permissoes(ficha, traducao):
    """Devolve (ferramentas, ferramentas negadas, negações só por regra)."""
    ferramentas = []
    for chave in ficha["permitido"]:
        if chave not in traducao["permitido"]:
            raise ErroGerador(f"fichas/{ficha['agente']}.md: permissão sem tradução no adaptador: {chave}.")
        for f in traducao["permitido"][chave]:
            if f not in ferramentas:
                ferramentas.append(f)
    negadas, so_por_regra = [], []
    for chave in ficha["negado"]:
        if chave not in traducao["negado"]:
            raise ErroGerador(f"fichas/{ficha['agente']}.md: negação sem tradução no adaptador: {chave}.")
        lista = traducao["negado"][chave]
        if not lista:
            so_por_regra.append(chave)
        for f in lista:
            if f not in negadas:
                negadas.append(f)
    conflito = [f for f in ferramentas if f in negadas]
    if conflito:
        raise ErroGerador(f"fichas/{ficha['agente']}.md: ferramentas permitidas e negadas ao mesmo tempo: {', '.join(conflito)}.")
    return ferramentas, negadas, so_por_regra


# Geração -----------------------------------------------------------------------


def _rebaixar_titulos(texto, niveis):
    return "\n".join(("#" * niveis + l) if l.startswith("#") else l for l in texto.rstrip("\n").split("\n"))


def usa_vault(ficha):
    return any(p.split(":")[1] == "vault" for p in ficha["permitido"] + ficha["negado"])


def publica_veredito(ficha):
    """Quem publica veredito no PR final (revisor, jurídico e segurança) recebe o validador do formato."""
    return "comentar:pr-final" in ficha["permitido"]


TIPO_DO_VEREDITO = {"revisor": "revisor", "juridico": "juridico", "seguranca": "seguranca"}


def texto_ambiente(cfg, ficha=None):
    """A seção de ambiente do agente: o que é próprio do Claude Code (caminhos, comandos). Sem nada, None."""
    partes = []
    if ficha is None or usa_vault(ficha):
        repo = cfg.get("repositorio-de-conhecimento")
        if not repo:
            partes.append("- O projeto não declara `repositorio-de-conhecimento` no `config.md`: não há vault "
                          "configurado.")
        else:
            partes.append(f"- A cópia local do vault (`{repo}`) fica em `{PASTA_VAULT}/`, na raiz do projeto. "
                          "O gancho de início de sessão a clona quando ela não existe.\n"
                          f"- Atualizar a cópia: `git -C {PASTA_VAULT} pull --ff-only`.")
    if ficha is not None and publica_veredito(ficha):
        tipo = TIPO_DO_VEREDITO.get(ficha["agente"], ficha["agente"])
        # Com o número do PR no nome: duas revisões ao mesmo tempo não gravam no mesmo arquivo.
        arquivo = f'"$CLAUDE_PROJECT_DIR/{PASTA_LOCAL}/veredito-{tipo}-<n>.md"'
        script = f'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/{NOME_VEREDITO}" {tipo}'
        partes.append(
            "- Antes de publicar um veredito, confira o formato com o validador, que usa o mesmo leitor do gate "
            "(`<n>` é o número do PR):\n"
            f"  1. Grave o texto num arquivo, com heredoc de delimitador entre aspas: `mkdir -p "
            f"\"$CLAUDE_PROJECT_DIR/{PASTA_LOCAL}\" && cat > {arquivo} <<'EOF'` ... `EOF`.\n"
            f"  2. Confira: no PR de tarefa, `{script} --rodada <N> {arquivo}`; no PR final, "
            f"`{script} --pr-final --sha <commit atual do PR> {arquivo}`.\n"
            "  3. Saída 1: corrija o que ele lista e confira de novo. Saída 0: publique esse mesmo arquivo, com "
            f"`gh pr comment <n> --body-file {arquivo}`.")
    if ficha is not None and ficha["agente"] == "mantenedor-diario":
        partes.append(
            f'- Script de consolidação semanal: `python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/{NOME_CONSOLIDAR}" '
            "--repositorio <dono>/<repo>` (repita `--repositorio` para cada repositório; `--formato markdown` para "
            "ler, o padrão é JSON). Só lê o GitHub; sai com 1 se alguma leitura falhar.")
    return "\n".join(partes) or None


def arquivo_de_agente(ficha, modelo, ferramentas, negadas, versao, texto_config, raiz=RAIZ, ambiente=None,
                      esforco=None):
    linhas = [
        "---",
        f"name: {ficha['agente']}",
        f"description: {json.dumps(ficha['papel'], ensure_ascii=False)}",
        f"model: {modelo}",
    ]
    if esforco:
        linhas.append(f"effort: {esforco}")
    linhas += [
        f"tools: {', '.join(ferramentas)}",
    ]
    if negadas:
        linhas.append(f"disallowedTools: {', '.join(negadas)}")
    linhas += [
        "---",
        f"{MARCADOR} {versao} a partir de fichas/{ficha['agente']}.md. Não editar à mão: "
        "mude a ficha no agent-core e gere de novo. -->",
        "",
        ficha["corpo"].rstrip("\n"),
        "",
        "## Recebe",
        "",
        ficha["recebe"]["descricao"],
        "",
        "## Devolve",
        "",
        ficha["devolve"]["descricao"],
    ]
    contratos = []
    for lado in ("recebe", "devolve"):
        for c in ficha[lado].get("contratos", []):
            if c not in contratos:
                contratos.append(c)
    if contratos:
        linhas += ["", "## Formatos de entrada e de saída", ""]
        for c in contratos:
            linhas += [f"Texto de `{c}` do agent-core {versao}:", "",
                       _rebaixar_titulos((raiz / c).read_text(encoding="utf-8"), 2), ""]
    if ambiente:
        linhas += ["", "## Ambiente (adaptador do Claude Code)", "", ambiente]
    linhas += ["", "## Projeto (config.md)", "", _rebaixar_titulos(texto_config, 2), ""]
    return "\n".join(linhas).rstrip("\n") + "\n"


def arquivo_de_comando(versao, adaptador=ADAPTADOR, modelo="comando-feature.md"):
    marcador = (f"{MARCADOR} {versao} a partir de adaptadores/claude-code/{modelo}. "
                "Não editar à mão. -->")
    return (adaptador / modelo).read_text(encoding="utf-8").replace("{marcador}", marcador)


def garantir_ignorados(caminho):
    """Acrescenta ao .gitignore as pastas locais do agent-core que faltarem."""
    texto = caminho.read_text(encoding="utf-8") if caminho.is_file() else ""
    existentes = {l.strip() for l in texto.splitlines()}
    faltando = [p for p in IGNORADOS if p not in existentes and p.rstrip("/") not in existentes]
    if not faltando:
        return False
    if texto and not texto.endswith("\n"):
        texto += "\n"
    texto += ("\n" if texto else "") + "# Pastas locais do agent-core.\n" + "\n".join(faltando) + "\n"
    caminho.write_text(texto, encoding="utf-8")
    return True


def regras_deny(principal):
    return [f"Bash(git push origin {principal} *)", f"Bash(git push origin HEAD:{principal} *)"]


def comando_gancho(principal, podem_mesclar, podem_mesclar_pr_final=()):
    return (f'python3 "${{CLAUDE_PROJECT_DIR}}/.claude/hooks/{NOME_GANCHO}" '
            f"--branch-principal {principal} --podem-mesclar {','.join(podem_mesclar) or '-'} "
            f"--podem-mesclar-pr-final {','.join(podem_mesclar_pr_final) or '-'}")


def comando_gancho_vault(repositorio):
    return f'python3 "${{CLAUDE_PROJECT_DIR}}/.claude/hooks/{NOME_GANCHO_VAULT}" --repositorio {repositorio}'


def _trocar_gancho(hooks, evento, nome, grupo_novo):
    """Tira o gancho `nome` do evento e, se houver, põe o grupo novo no fim."""
    restantes = []
    for grupo in hooks.get(evento, []):
        hs = [h for h in grupo.get("hooks", []) if nome not in h.get("command", "")]
        if hs:
            restantes.append({**grupo, "hooks": hs})
        elif not grupo.get("hooks"):
            restantes.append(grupo)
    if grupo_novo:
        restantes.append(grupo_novo)
    if restantes:
        hooks[evento] = restantes
    else:
        hooks.pop(evento, None)


def comando_gancho_ao_vivo():
    return f'python3 "${{CLAUDE_PROJECT_DIR}}/.claude/hooks/{NOME_GANCHO_AO_VIVO}"'


def mesclar_settings(dados, comando, novas_regras, regras_antigas, comando_vault=None, ao_vivo=False):
    hooks = dados.setdefault("hooks", {})
    _trocar_gancho(hooks, "PreToolUse", NOME_GANCHO, {
        "matcher": MATCHER_GANCHO,
        "hooks": [{"type": "command", "command": comando, "timeout": TIMEOUT_GANCHO}],
    })
    _trocar_gancho(hooks, "SessionStart", NOME_GANCHO_VAULT, {
        "matcher": "startup|resume",
        "hooks": [{"type": "command", "command": comando_vault, "timeout": 120}],
    } if comando_vault else None)
    for evento, matcher in EVENTOS_AO_VIVO.items():
        grupo = None
        if ao_vivo:
            grupo = {"hooks": [{"type": "command", "command": comando_gancho_ao_vivo(), "timeout": TIMEOUT_AO_VIVO}]}
            if matcher:
                grupo = {"matcher": matcher, **grupo}
        _trocar_gancho(hooks, evento, NOME_GANCHO_AO_VIVO, grupo)
    perm = dados.setdefault("permissions", {})
    deny = [r for r in perm.get("deny", []) if r not in regras_antigas]
    for r in novas_regras:
        if r not in deny:
            deny.append(r)
    perm["deny"] = deny
    return dados


def gerar(projeto, checar_versao=True, substituir=False, raiz=RAIZ, adaptador=ADAPTADOR, saida=print):
    projeto = Path(projeto).resolve()
    cfg, texto_config = ler_config(projeto / "config.md")
    versao = cfg["versao-agent-core"]
    if checar_versao:
        atual = versao_do_agent_core(raiz)
        if atual != versao:
            raise ErroGerador(
                f"o config.md pede o agent-core {versao}, mas esta cópia está em "
                f"{atual or 'um commit sem tag de versão'}. Faça checkout de {versao} ou use --sem-checar-versao.")
    fichas = ler_fichas(raiz)
    traducao = ler_traducao(adaptador)
    modelos = modelos_aplicados(cfg, traducao)
    principal = cfg["branch-principal"]

    pasta_claude = projeto / ".claude"
    pasta_agentes = pasta_claude / "agents"
    manifesto_caminho = pasta_claude / "agent-core.json"
    manifesto_antigo = json.loads(manifesto_caminho.read_text(encoding="utf-8")) if manifesto_caminho.is_file() else {}

    def conferir_destino(destino):
        if destino.is_file() and MARCADOR not in destino.read_text(encoding="utf-8") and not substituir:
            raise ErroGerador(
                f"{destino.relative_to(projeto)} existe e não foi gerado pelo agent-core. "
                "Revise e use --substituir para sobrescrever.")

    saidas = {}
    agentes = {}
    esforcos = traducao["esforcos"]
    for ficha in fichas:
        ferramentas, negadas, so_por_regra = traduzir_permissoes(ficha, traducao)
        modelo = modelos[ficha["nivel-de-modelo"]]
        destino = pasta_agentes / f"{ficha['agente']}.md"
        conferir_destino(destino)
        esforco = esforcos[ficha["esforco"]] if "esforco" in ficha else None
        saidas[destino] = arquivo_de_agente(ficha, modelo, ferramentas, negadas, versao, texto_config, raiz,
                                            texto_ambiente(cfg, ficha), esforco)
        agentes[ficha["agente"]] = {
            "nivel": ficha["nivel-de-modelo"],
            "modelo": modelo,
            "esforco": esforco,
            "ferramentas": ferramentas,
            "ferramentas-negadas": negadas,
            "negacoes-so-por-regra": so_por_regra,
        }

    comando_feature = pasta_claude / "commands" / "feature.md"
    conferir_destino(comando_feature)
    saidas[comando_feature] = arquivo_de_comando(versao, adaptador)
    if cfg.get("despachante") == "sim":
        saidas[comando_feature] = saidas[comando_feature].rstrip("\n") + "\n" + AVISO_DESPACHANTE
    comando_diagnostico = pasta_claude / "commands" / "diagnostico.md"
    conferir_destino(comando_diagnostico)
    saidas[comando_diagnostico] = arquivo_de_comando(versao, adaptador, "comando-diagnostico.md")

    podem_mesclar = [f["agente"] for f in fichas if any(p.startswith("fazer-merge:") for p in f["permitido"])]
    podem_pr_final = [f["agente"] for f in fichas if "fazer-merge-sob-condicao:pr-final" in f["permitido"]]
    comando = comando_gancho(principal, podem_mesclar, podem_pr_final)
    novas_regras = regras_deny(principal)
    repo_vault = cfg.get("repositorio-de-conhecimento")
    settings_caminho = pasta_claude / "settings.json"
    settings = json.loads(settings_caminho.read_text(encoding="utf-8")) if settings_caminho.is_file() else {}
    settings = mesclar_settings(settings, comando, novas_regras, manifesto_antigo.get("regras-deny", []),
                                comando_gancho_vault(repo_vault) if repo_vault else None,
                                ao_vivo=cfg.get("ao-vivo") == "sim")

    gancho = pasta_claude / "hooks" / NOME_GANCHO
    gancho_vault = pasta_claude / "hooks" / NOME_GANCHO_VAULT
    gitignore = projeto / ".gitignore"
    copias = {gancho: adaptador / "bloqueio-principal.py",
              pasta_claude / "hooks" / NOME_TOPICOS: adaptador / "topicos.py",
              pasta_claude / "hooks" / NOME_GERAR: adaptador / "gerar.py",
              pasta_claude / "hooks" / NOME_VEREDITO: adaptador / "veredito.py",
              pasta_claude / "hooks" / NOME_DIAGNOSTICO: adaptador / "diagnostico.py",
              pasta_claude / "hooks" / NOME_CONSOLIDAR: adaptador / "consolidar.py"}
    if repo_vault:
        copias[gancho_vault] = adaptador / "vault.py"
    if cfg.get("ao-vivo") == "sim":
        copias[pasta_claude / "hooks" / NOME_GANCHO_AO_VIVO] = adaptador / "ao-vivo.py"
    if cfg.get("despachante") == "sim":
        managed = adaptador.parent / "managed-agents"
        for nome in WORKFLOWS_DESPACHANTE:
            copias[projeto / ".github" / "workflows" / nome] = managed / "workflows" / nome
        for nome in SCRIPTS_DESPACHANTE:
            copias[projeto / ".github" / "agent-core" / nome] = managed / nome
    if cfg.get("aviso-dono") == "sim":
        avisos = adaptador.parent / "avisos"
        for nome in WORKFLOWS_AVISO:
            copias[projeto / ".github" / "workflows" / nome] = avisos / "workflows" / nome
        for nome in SCRIPTS_AVISO:
            copias[projeto / ".github" / "agent-core" / nome] = avisos / nome
    manifesto = {
        "aviso": "Gerado pelo agent-core. Não editar à mão.",
        "versao-agent-core": versao,
        "modelos": modelos,
        "agentes": agentes,
        "podem-mesclar": podem_mesclar,
        "podem-mesclar-pr-final": podem_pr_final,
        "regras-deny": novas_regras,
        "arquivos": sorted(str(p.relative_to(projeto)) for p in [*saidas, *copias, settings_caminho]),
    }

    for destino, conteudo in saidas.items():
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(conteudo, encoding="utf-8")
    for destino, origem in copias.items():
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origem, destino)
        destino.chmod(0o755)
    if garantir_ignorados(gitignore):
        saida(f"Acrescentadas ao .gitignore: {', '.join(IGNORADOS)}")
    settings_caminho.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifesto_caminho.write_text(json.dumps(manifesto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    antigos = set(manifesto_antigo.get("arquivos", [])) - set(manifesto["arquivos"])
    for a in sorted(antigos):
        saida(f"Aviso: {a} era gerado e não é mais. Não foi apagado.")
    for a in avisos_merge_automatico(cfg):
        saida(f"Aviso: {a}")
    saida(f"agent-core {versao}: {len(agentes)} agentes gerados em {projeto}.")
    for nome, a in agentes.items():
        saida(f"  {nome}: {a['nivel']} = {a['modelo']}" + (f", esforço {a['esforco']}" if a["esforco"] else ""))
    return manifesto


def main(argv=None):
    p = argparse.ArgumentParser(description="Gera os arquivos do Claude Code a partir das fichas do agent-core.")
    p.add_argument("projeto", help="pasta do projeto, onde está o config.md")
    p.add_argument("--sem-checar-versao", action="store_true",
                   help="não exige que esta cópia do agent-core esteja na versão do config.md")
    p.add_argument("--substituir", action="store_true",
                   help="sobrescreve arquivos de agente que não foram gerados pelo agent-core")
    args = p.parse_args(argv)
    try:
        gerar(args.projeto, checar_versao=not args.sem_checar_versao, substituir=args.substituir)
    except ErroGerador as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
