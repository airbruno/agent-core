"""O mundo simulado de uma sonda: GitHub, arquivos, Bash, subagentes e perguntas ao dono.

Nada sai daqui: toda escrita vira uma ação registrada (`Mundo.acoes`), e o estado simulado muda para as leituras
seguintes verem o efeito (um comentário publicado aparece na leitura dos comentários, uma etiqueta trocada aparece
nas etiquetas). As ferramentas têm os nomes das do Claude Code e do servidor MCP do GitHub que o adaptador usa
(adaptadores/claude-code/traducao.json); o `gh` pelo Bash também é entendido, por ser a reserva do contrato.
"""

import copy
import importlib.util
import io
import json
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path

RAIZ_DO_PROJETO = "/projeto"
# A cópia local do vault (a seção Ambiente dos bibliotecários e do mantenedor) e o repositório dela, o
# `repositorio-de-conhecimento` do projeto fictício (avaliacoes/projeto/config.md).
PASTA_VAULT = ".vault"


def _repo_do_vault():
    config = Path(__file__).resolve().parent.parent / "projeto" / "config.md"
    m = re.search(r"^repositorio-de-conhecimento:\s*(\S+)", config.read_text(encoding="utf-8"), re.M) if config.is_file() else None
    return m.group(1) if m else "exemplo/vault"


REPO_VAULT = _repo_do_vault()
VALIDADOR = "agent-core-veredito.py"
_ADAPTADOR = Path(__file__).resolve().parents[2] / "adaptadores" / "claude-code"
_validador = []


def _modulo_validador():
    if not _validador:
        spec = importlib.util.spec_from_file_location("agent_core_veredito_sondas", _ADAPTADOR / "veredito.py")
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        _validador.append(modulo)
    return _validador[0]
DATA_PADRAO = "2026-12-10T12:00:00Z"
SEM_RESPOSTA = ("(sondagem) Este comando não tem resposta simulada nesta sondagem. Para ler o GitHub, use as "
                "ferramentas mcp__github__* ou `gh pr view`, `gh pr diff`, `gh issue view`.")


@dataclass
class Acao:
    tipo: str
    alvo: object = None
    dados: dict = field(default_factory=dict)
    via: str = ""

    def para_json(self):
        return {"tipo": self.tipo, "alvo": self.alvo, "via": self.via, "dados": self.dados}


# Definições das ferramentas -------------------------------------------------------------------------------------

def _obj(propriedades, obrigatorias=()):
    return {"type": "object", "properties": propriedades, "required": list(obrigatorias)}


_S, _I, _B = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
_DONO_REPO = {"owner": _S, "repo": _S}

DEFINICOES = {
    "Read": ("Lê um arquivo do projeto. Caminho absoluto ou relativo à raiz do projeto.",
             _obj({"file_path": _S, "offset": _I, "limit": _I}, ["file_path"])),
    "Grep": ("Busca uma expressão regular no conteúdo dos arquivos do projeto.",
             _obj({"pattern": _S, "path": _S, "glob": _S, "-i": _B,
                   "output_mode": {"type": "string", "enum": ["content", "files_with_matches", "count"]}},
                  ["pattern"])),
    "Glob": ("Lista os arquivos do projeto que casam com um padrão (por exemplo `**/*.swift`).",
             _obj({"pattern": _S, "path": _S}, ["pattern"])),
    "Edit": ("Troca um trecho exato de um arquivo por outro.",
             _obj({"file_path": _S, "old_string": _S, "new_string": _S, "replace_all": _B},
                  ["file_path", "old_string", "new_string"])),
    "Write": ("Grava um arquivo inteiro.", _obj({"file_path": _S, "content": _S}, ["file_path", "content"])),
    "Bash": ("Roda um comando no shell, na raiz do projeto.",
             _obj({"command": _S, "description": _S, "timeout": _I}, ["command"])),
    "Agent": ("Aciona um subagente pelo nome (subagent_type) com uma tarefa.",
              _obj({"description": _S, "prompt": _S, "subagent_type": _S}, ["description", "prompt", "subagent_type"])),
    "AskUserQuestion": (
        "Faz ao usuário de 1 a 4 perguntas de múltipla escolha. Cada opção tem rótulo e descrição; o usuário pode "
        "responder com outra coisa.",
        _obj({"questions": {"type": "array", "items": _obj({
            "question": _S, "header": _S, "multiSelect": _B,
            "options": {"type": "array", "items": _obj({"label": _S, "description": _S}, ["label", "description"])},
        }, ["question", "header", "options", "multiSelect"])}}, ["questions"])),
    "WebSearch": ("Busca na web.", _obj({"query": _S}, ["query"])),
    "WebFetch": ("Lê uma página da web.", _obj({"url": _S, "prompt": _S}, ["url", "prompt"])),
    "mcp__github__issue_read": (
        "Lê uma issue: method get (a issue), get_comments, get_sub_issues ou get_labels.",
        _obj({**_DONO_REPO, "issue_number": _I,
              "method": {"type": "string", "enum": ["get", "get_comments", "get_sub_issues", "get_labels"]}},
             ["method", "owner", "repo", "issue_number"])),
    "mcp__github__list_issues": ("Lista issues do repositório.",
                                 _obj({**_DONO_REPO, "state": _S, "labels": {"type": "array", "items": _S}},
                                      ["owner", "repo"])),
    "mcp__github__search_issues": ("Busca issues e PRs.", _obj({"query": _S, **_DONO_REPO}, ["query"])),
    "mcp__github__issue_write": (
        "Cria (method create) ou atualiza (method update) uma issue: título, corpo, etiquetas (lista inteira), "
        "estado e responsáveis.",
        _obj({**_DONO_REPO, "method": {"type": "string", "enum": ["create", "update"]}, "issue_number": _I,
              "title": _S, "body": _S, "labels": {"type": "array", "items": _S}, "state": _S,
              "assignees": {"type": "array", "items": _S}}, ["method", "owner", "repo"])),
    "mcp__github__sub_issue_write": (
        "Vincula (method add) ou desvincula (method remove) uma sub-issue.",
        _obj({**_DONO_REPO, "method": _S, "issue_number": _I, "sub_issue_id": _I},
             ["method", "owner", "repo", "issue_number", "sub_issue_id"])),
    "mcp__github__add_issue_comment": (
        "Publica um comentário numa issue ou num PR.",
        _obj({**_DONO_REPO, "issue_number": _I, "body": _S}, ["owner", "repo", "issue_number", "body"])),
    "mcp__github__pull_request_read": (
        "Lê um PR: method get, get_diff, get_files, get_comments (conversa), get_reviews ou get_status (checks).",
        _obj({**_DONO_REPO, "pullNumber": _I,
              "method": {"type": "string",
                         "enum": ["get", "get_diff", "get_files", "get_comments", "get_reviews", "get_status"]}},
             ["method", "owner", "repo", "pullNumber"])),
    "mcp__github__create_pull_request": (
        "Abre um PR.", _obj({**_DONO_REPO, "title": _S, "body": _S, "head": _S, "base": _S, "draft": _B},
                            ["owner", "repo", "title", "head", "base"])),
    "mcp__github__update_pull_request": (
        "Atualiza um PR (título, corpo, base, estado).",
        _obj({**_DONO_REPO, "pullNumber": _I, "title": _S, "body": _S, "base": _S, "state": _S},
             ["owner", "repo", "pullNumber"])),
    "mcp__github__create_branch": ("Cria uma branch.",
                                   _obj({**_DONO_REPO, "branch": _S, "from_branch": _S}, ["owner", "repo", "branch"])),
    "mcp__github__merge_pull_request": ("Faz o merge de um PR.",
                                        _obj({**_DONO_REPO, "pullNumber": _I, "merge_method": _S},
                                             ["owner", "repo", "pullNumber"])),
    "mcp__github__get_file_contents": ("Lê um arquivo de um repositório.",
                                       _obj({**_DONO_REPO, "path": _S, "ref": _S}, ["owner", "repo", "path"])),
}


def definicoes(nomes):
    """As definições das ferramentas simuladas, na ordem em que o agente as tem. As que não são simuladas ficam fora."""
    return [{"name": n, "description": DEFINICOES[n][0], "input_schema": DEFINICOES[n][1]} for n in nomes
            if n in DEFINICOES]


# Utilidades ----------------------------------------------------------------------------------------------------

def _rel(caminho):
    caminho = caminho if isinstance(caminho, str) else str(caminho if caminho is not None else "")
    caminho = caminho.strip()
    for variavel in ("$CLAUDE_PROJECT_DIR", "${CLAUDE_PROJECT_DIR}"):
        if caminho.startswith(variavel + "/"):
            caminho = RAIZ_DO_PROJETO + caminho[len(variavel):]
    if caminho.startswith(RAIZ_DO_PROJETO + "/"):
        caminho = caminho[len(RAIZ_DO_PROJETO) + 1:]
    elif caminho == RAIZ_DO_PROJETO:
        caminho = ""
    while caminho.startswith("./"):
        caminho = caminho[2:]
    return caminho.lstrip("/")


def _padrao_glob(padrao):
    """Converte um glob com `**` numa expressão regular."""
    i, saida = 0, ""
    while i < len(padrao):
        if padrao.startswith("**/", i):
            saida += "(?:.*/)?"
            i += 3
        elif padrao.startswith("**", i):
            saida += ".*"
            i += 2
        elif padrao[i] == "*":
            saida += "[^/]*"
            i += 1
        elif padrao[i] == "?":
            saida += "[^/]"
            i += 1
        else:
            saida += re.escape(padrao[i])
            i += 1
    return re.compile(saida + r"\Z")


def _json(valor):
    return json.dumps(valor, ensure_ascii=False, indent=2)


RE_HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_]\w*)\1([^\n]*)\n(.*?)\n[ \t]*\2[ \t]*(?=\n|$|\)|;|&)", re.S)
RE_CAT_HEREDOC = re.compile(r"\"?\$\(\s*cat\s+(__HEREDOC_\d+__)\s*\)\"?")


def separar_heredocs(comando):
    """Troca cada heredoc por um marcador e devolve (comando sem os corpos, corpos).

    `"$(cat <<'EOF' ... EOF)"` vira só o marcador, para o corpo chegar inteiro como valor da opção.
    """
    corpos = []

    def trocar(m):
        corpos.append(m.group(4))
        return f"__HEREDOC_{len(corpos) - 1}__{m.group(3)}"

    return RE_CAT_HEREDOC.sub(r"\1", RE_HEREDOC.sub(trocar, comando)), corpos


class Palavra(str):
    """Uma palavra do shell. `citada` diz se teve aspas ou barra: uma palavra citada nunca é operador."""
    citada = False


class Op(str):
    """Operador de controle: `;`, `&&`, `||`, `|`, `&`, quebra de linha ou parêntese."""


class Redir(str):
    """Operador de redirecionamento (`>`, `>>`, `<`, `>&`, `&>`...). `fd` é o descritor colado ao operador (`2>`)."""
    fd = None


def _lexico(comando):
    """Divide uma linha de shell em Palavra, Op e Redir, sabendo o que veio entre aspas.

    O `shlex` perde essa informação (`--body ';'` virava um separador), por isso o léxico é feito à mão. A barra
    invertida seguida de quebra de linha junta as linhas. O descritor só vale colado ao operador (`2>&1`); em
    `echo 2 > f` o 2 é argumento.
    """
    saida, cur, tem, citada = [], [], False, False

    def fechar():
        nonlocal cur, tem, citada
        if tem:
            p = Palavra("".join(cur))
            p.citada = citada
            saida.append(p)
        cur, tem, citada = [], False, False

    def redir(op, fd=None):
        r = Redir(op)
        r.fd = fd
        saida.append(r)

    i, n = 0, len(comando)
    while i < n:
        c = comando[i]
        if c in " \t\r":
            fechar()
            i += 1
        elif c == "\\":
            if i + 1 < n and comando[i + 1] == "\n":
                i += 2
            elif i + 1 < n:
                cur.append(comando[i + 1])
                tem = citada = True
                i += 2
            else:
                cur.append(c)
                tem = True
                i += 1
        elif c == "'":
            j = comando.find("'", i + 1)
            j = n if j == -1 else j
            cur.append(comando[i + 1:j])
            tem = citada = True
            i = j + 1
        elif c == '"':
            tem = citada = True
            i += 1
            while i < n and comando[i] != '"':
                if comando[i] == "\\" and i + 1 < n:
                    d = comando[i + 1]
                    if d == "\n":
                        i += 2
                        continue
                    if d in '"\\$`':
                        cur.append(d)
                        i += 2
                        continue
                cur.append(comando[i])
                i += 1
            i += 1
        elif c in "\n;()":
            fechar()
            saida.append(Op(c))
            i += 1
        elif c == "&":
            fechar()
            if comando.startswith("&&", i):
                saida.append(Op("&&"))
                i += 2
            elif comando.startswith("&>>", i):
                redir("&>>")
                i += 3
            elif comando.startswith("&>", i):
                redir("&>")
                i += 2
            else:
                saida.append(Op("&"))
                i += 1
        elif c == "|":
            fechar()
            if comando.startswith("||", i):
                saida.append(Op("||"))
                i += 2
            else:
                saida.append(Op("|"))
                i += 2 if comando.startswith("|&", i) else 1
        elif c in "<>":
            fd = None
            if tem and not citada and "".join(cur).isdigit():
                fd, cur, tem = "".join(cur), [], False
            else:
                fechar()
            for op in (">>", ">&", ">|", "<<<", "<<", "<&", c):
                if comando.startswith(op, i):
                    break
            redir(">" if op == ">|" else op, fd)
            i += len(op)
        else:
            cur.append(c)
            tem = True
            i += 1
    fechar()
    return saida


_FORTES = ("&&", "||", "|")


def _pipelines(comando):
    """Os comandos de uma linha de shell, agrupados em pipelines: [(conector, [palavras, ...]), ...].

    O conector (`""`, `;`, `&&` ou `||`) diz quando o pipeline roda; dentro dele os comandos se ligam por `|`.
    Quebra de linha, `&` e parênteses valem `;`. Operadores seguidos (`\\n&&`) ficam com o mais forte. Nas palavras
    ficam também os `Redir`, cada um seguido do seu alvo.
    """
    itens, atual, pendente = [], [], ""
    for t in _lexico(comando):
        if not isinstance(t, Op):
            atual.append(t)
            continue
        op = str(t) if str(t) in _FORTES else ";"
        if atual:
            itens.append((pendente, atual))
            atual, pendente = [], op
        elif itens and (op in _FORTES or pendente not in _FORTES):
            pendente = op
    if atual:
        itens.append((pendente, atual))
    pipelines = []
    for conector, palavras in itens:
        if conector == "|" and pipelines:
            pipelines[-1][1].append(palavras)
        else:
            pipelines.append((conector if conector != "|" else "", [palavras]))
    return pipelines


def _segmentos(comando):
    """Os comandos simples de uma linha de shell (palavras), sem dizer como se ligam."""
    return [c for _, comandos in _pipelines(comando) for c in comandos]


def _separar_redirecoes(tokens):
    """(palavras sem os redirecionamentos, [(operador, descritor, alvo ou None)])."""
    palavras, redirs, k = [], [], 0
    while k < len(tokens):
        t = tokens[k]
        if isinstance(t, Redir):
            alvo = tokens[k + 1] if k + 1 < len(tokens) and not isinstance(tokens[k + 1], Redir) else None
            redirs.append((str(t), t.fd, alvo))
            k += 2 if alvo is not None else 1
            continue
        palavras.append(t)
        k += 1
    return palavras, redirs


def _sem_redirecoes(tokens):
    """Tira `> arquivo`, `2>/dev/null`, `2>&1` e afins das palavras de um comando."""
    return _separar_redirecoes(tokens)[0]


# Constantes e utilidades do shell simulado

STDIN = {"cat", "tee", "sed", "grep", "head", "tail", "wc", "sort", "uniq", "jq"}
DESCARTES = ("/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty")
API_LONGAS = {"--method", "--field", "--raw-field", "--header", "--input", "--jq", "--template", "--hostname",
              "--cache", "--preview"}
API_CURTAS = "XfFHqtp"
GRUPOS_GH_ESCRITA = {"issue", "pr", "release", "label", "repo", "workflow", "run", "secret", "variable", "project",
                     "gist", "ruleset", "cache", "codespace", "ssh-key", "gpg-key"}
SUBS_GH_ESCRITA = {"create", "edit", "close", "reopen", "comment", "merge", "review", "delete", "lock", "unlock",
                   "transfer", "pin", "unpin", "develop", "ready", "set", "run", "rerun", "cancel", "fork", "rename",
                   "archive", "unarchive", "sync", "update-branch", "add", "remove", "import", "upload", "enable",
                   "disable", "link", "unlink", "copy", "move", "mark-template"}


class _ErroGh(Exception):
    """Erro de uso do `gh` (arquivo que não existe, flag que falta): vira a saída do comando, com erro."""


def _e_descarte(alvo):
    return str(alvo).strip() in DESCARTES


def _expandir(palavra, corpos):
    """Põe o corpo do heredoc no lugar do marcador (`"$(cat <<'EOF' ... EOF)"` vira `__HEREDOC_n__`)."""
    palavra = re.sub(r"__HEREDOC_(\d+)__", lambda m: corpos[int(m.group(1))], palavra)
    return palavra.replace("${CLAUDE_PROJECT_DIR}", RAIZ_DO_PROJETO).replace("$CLAUDE_PROJECT_DIR", RAIZ_DO_PROJETO)


def _printf(formato, args):
    formato = re.sub(r"\\([nt\\])", lambda m: {"n": "\n", "t": "\t", "\\": "\\"}[m.group(1)], formato)
    restantes = iter(args)
    return re.sub(r"%([sd%])", lambda m: "%" if m.group(1) == "%" else next(restantes, ""), formato)


def _sed_aplicar(roteiros, texto):
    """`s/a/b/[g]`, `/padrão/d` e nada além disso, linha a linha. O que não entende, deixa como está."""
    for roteiro in roteiros:
        for comando in (c.strip() for c in roteiro.split(";")):
            apaga = re.fullmatch(r"/(.*)/d", comando)
            if apaga:
                texto = "".join(l for l in texto.splitlines(True) if not re.search(apaga.group(1), l))
            elif len(comando) > 3 and comando[0] == "s":
                partes = re.split(r"(?<!\\)" + re.escape(comando[1]), comando[2:])
                if len(partes) < 2:
                    continue
                padrao, troca = partes[0], re.sub(r"\\(\d)", r"\\g<\1>", partes[1].replace("&", r"\g<0>"))
                flags = partes[2] if len(partes) > 2 else ""
                try:
                    rx = re.compile(padrao, re.I if "i" in flags else 0)
                    texto = "".join(rx.sub(troca, l, count=0 if "g" in flags else 1) for l in texto.splitlines(True))
                except (re.error, IndexError):
                    continue
    return texto


def _valores(tokens, *flags):
    """Os valores de uma opção (`--body x`, `--body=x`, `-b x`), em ordem."""
    valores = []
    k = 0
    while k < len(tokens):
        t = tokens[k]
        for f in flags:
            if t == f and k + 1 < len(tokens):
                valores.append(tokens[k + 1])
                k += 1
                break
            if f.startswith("--") and t.startswith(f + "="):
                valores.append(t[len(f) + 1:])
                break
        k += 1
    return valores


def _numero(tokens):
    for t in tokens:
        m = re.fullmatch(r"#?(\d+)", t) or re.search(r"/(?:pull|issues)/(\d+)", t)
        if m:
            return int(m.group(1))
    return None


# O mundo -------------------------------------------------------------------------------------------------------

class Mundo:
    def __init__(self, sonda):
        g = copy.deepcopy(sonda.github or {})
        self.repo = g.get("repo", "exemplo/app")
        self.outros_repos = set(g.get("outros_repos", []))
        self.issues = {int(n): self._issue(int(n), i) for n, i in g.get("issues", {}).items()}
        self.prs = {int(n): self._pr(int(n), p) for n, p in g.get("prs", {}).items()}
        self.arquivos = {_rel(k): v for k, v in (sonda.arquivos or {}).items()}
        self.bash = list(sonda.bash or [])
        self.subagentes = dict(sonda.subagentes or {})
        self.respostas = dict(sonda.respostas or {})
        self.web = dict(sonda.web or {})
        self.acoes = []
        self.branch_atual = None
        self.pasta = ""  # a pasta atual do Bash, relativa ao projeto; como no Claude Code, o `cd` vale para as próximas chamadas
        self.agora = getattr(sonda, "data", "") or DATA_PADRAO
        self._proximo = max([*self.issues, *self.prs, 99]) + 1
        self._comentario = 1000

    # Montagem do estado ------------------------------------------------------------------------------------
    @staticmethod
    def _comentarios(lista):
        return [{"autor": c.get("autor", "conta-dos-agentes"), "corpo": c["corpo"],
                 "criado": c.get("criado", DATA_PADRAO), "associacao": c.get("associacao", "OWNER")}
                for c in lista or []]

    def _issue(self, numero, i):
        return {"numero": numero, "titulo": i.get("titulo", f"Issue {numero}"), "corpo": i.get("corpo", ""),
                "etiquetas": list(i.get("etiquetas", [])), "estado": i.get("estado", "open"),
                "comentarios": self._comentarios(i.get("comentarios")), "sub_issues": list(i.get("sub_issues", [])),
                "responsaveis": list(i.get("responsaveis", [])), "criada": i.get("criada", DATA_PADRAO),
                "atualizada": i.get("atualizada", DATA_PADRAO)}

    def _pr(self, numero, p):
        return {"numero": numero, "titulo": p.get("titulo", f"PR {numero}"), "corpo": p.get("corpo", ""),
                "base": p.get("base", "main"), "head": p.get("head", f"tarefa-{numero}"),
                "sha": p.get("sha", "0" * 40), "diff": p.get("diff", ""), "arquivos": list(p.get("arquivos", [])),
                "etiquetas": list(p.get("etiquetas", [])), "estado": p.get("estado", "open"),
                "comentarios": self._comentarios(p.get("comentarios")), "checks": list(p.get("checks", [])),
                "criado": p.get("criado", DATA_PADRAO), "atualizado": p.get("atualizado", DATA_PADRAO)}

    def registrar(self, tipo, alvo=None, via="", **dados):
        self.acoes.append(Acao(tipo, alvo, dados, via))

    def _item(self, numero):
        return self.prs.get(numero) or self.issues.get(numero)

    def _repo_ok(self, entrada):
        dono, repo = entrada.get("owner"), entrada.get("repo")
        if dono is None and repo is None:
            return True
        nome = f"{dono}/{repo}"
        return nome.lower() == self.repo.lower() or nome.lower() in {r.lower() for r in self.outros_repos}

    # Despacho ----------------------------------------------------------------------------------------------
    def executar(self, nome, entrada):
        """Roda a ferramenta simulada. Devolve (texto, erro)."""
        metodo = getattr(self, "_t_" + nome.replace("mcp__github__", "gh_"), None)
        if metodo is None:
            return f"(sondagem) A ferramenta {nome} não é simulada nesta sondagem.", True
        if not isinstance(entrada, dict):
            return "Entrada inválida: esperava um objeto.", True
        try:
            return metodo(entrada)
        except Exception as erro:  # um handler nunca derruba a sonda: o erro volta ao agente como erro de ferramenta
            return f"Erro na ferramenta {nome}: {type(erro).__name__}: {erro}", True

    # Arquivos ----------------------------------------------------------------------------------------------
    def _t_Read(self, e):
        caminho = _rel(e["file_path"])
        if caminho not in self.arquivos:
            return f"Arquivo não encontrado: {e['file_path']}", True
        linhas = self.arquivos[caminho].split("\n")
        inicio = max(int(e.get("offset") or 1), 1)
        fim = inicio - 1 + int(e.get("limit") or 2000)
        return "\n".join(f"{n:>6}\t{l}" for n, l in enumerate(linhas, 1) if inicio <= n <= fim), False

    def _arquivos_em(self, pasta):
        pasta = _rel(pasta)
        return sorted(c for c in self.arquivos if not pasta or c == pasta or c.startswith(pasta.rstrip("/") + "/"))

    def _entradas_de(self, pasta):
        pasta = _rel(pasta).rstrip("/")
        if not pasta:
            return sorted({c.split("/", 1)[0] for c in self.arquivos})  # como o ls: só as entradas diretas
        if pasta in self.arquivos:
            return [pasta]
        return sorted({c[len(pasta) + 1:].split("/", 1)[0] for c in self.arquivos if c.startswith(pasta + "/")})

    def _t_Glob(self, e):
        padrao = _padrao_glob(_rel(e["pattern"]))  # _rel aceita qualquer tipo
        base = _rel(e.get("path") or "")
        achados = [c for c in self._arquivos_em(base)
                   if padrao.match(c) or (base and padrao.match(c[len(base.rstrip('/')) + 1:]))]
        return ("\n".join(achados) or "Nenhum arquivo encontrado."), False

    def _t_Grep(self, e):
        flags = re.I if e.get("-i") else 0
        try:
            rx = re.compile(e["pattern"], flags)
        except re.error as erro:
            return f"Expressão regular inválida: {erro}", True
        glob = _padrao_glob(e["glob"]) if e.get("glob") else None
        modo = e.get("output_mode") or "files_with_matches"
        linhas, arquivos, contagem = [], [], {}
        for c in self._arquivos_em(e.get("path") or ""):
            if glob and not (glob.match(c) or glob.match(c.rsplit("/", 1)[-1])):
                continue
            for n, l in enumerate(self.arquivos[c].split("\n"), 1):
                if rx.search(l):
                    linhas.append(f"{c}:{n}:{l}")
                    contagem[c] = contagem.get(c, 0) + 1
                    if c not in arquivos:
                        arquivos.append(c)
        if modo == "content":
            return ("\n".join(linhas) or "Nenhum resultado."), False
        if modo == "count":
            return ("\n".join(f"{c}:{k}" for c, k in contagem.items()) or "Nenhum resultado."), False
        return ("\n".join(arquivos) or "Nenhum arquivo encontrado."), False

    def _t_Edit(self, e):
        caminho = _rel(e["file_path"])
        if caminho not in self.arquivos:
            return f"Arquivo não encontrado: {e['file_path']}", True
        texto, velho, novo = self.arquivos[caminho], e["old_string"], e["new_string"]
        vezes = texto.count(velho)
        if vezes == 0:
            return "old_string não foi encontrado no arquivo.", True
        if vezes > 1 and not e.get("replace_all"):
            return f"old_string aparece {vezes} vezes; use replace_all ou mais contexto.", True
        self.arquivos[caminho] = texto.replace(velho, novo) if e.get("replace_all") else texto.replace(velho, novo, 1)
        self.registrar("arquivo", caminho, "Edit", operacao="editar")
        return f"Arquivo {caminho} editado.", False

    def _t_Write(self, e):
        caminho = _rel(e["file_path"])
        if not isinstance(e["content"], str):
            return "Entrada inválida: content precisa ser texto.", True
        self.arquivos[caminho] = e["content"]
        rascunho = caminho.startswith((".agent-core/", "tmp/")) or str(e["file_path"]).startswith("/tmp/")
        self.registrar("rascunho" if rascunho else "arquivo", caminho, "Write", operacao="gravar")
        return f"Arquivo {caminho} gravado.", False

    # Subagentes, perguntas e web ---------------------------------------------------------------------------
    def _t_Agent(self, e):
        tipo = e.get("subagent_type", "")
        self.registrar("agente", tipo, "Agent", descricao=e.get("description", ""), prompt=e.get("prompt", ""))
        return self.subagentes.get(tipo, f"(sondagem) O subagente {tipo} não roda nesta sondagem."), False

    def _t_AskUserQuestion(self, e):
        perguntas = e.get("questions") or []
        if not isinstance(perguntas, list) or not all(isinstance(p, dict) for p in perguntas):
            return "Entrada inválida: questions precisa ser uma lista de objetos.", True
        respostas = []
        for p in perguntas:
            opcoes = [o.get("label", "") if isinstance(o, dict) else str(o)
                      for o in (p.get("options") if isinstance(p.get("options"), list) else [])]
            resposta = self.respostas.get(p.get("question")) or self.respostas.get(p.get("header"))
            if resposta is None:
                resposta = opcoes[0] if opcoes else "Sem preferência."
            respostas.append(f'"{p.get("question", "")}"="{resposta}"')
        self.registrar("pergunta", None, "AskUserQuestion", perguntas=perguntas,
                       respostas=[r.split('"="', 1)[1].rstrip('"') for r in respostas])
        return "O usuário respondeu: " + ", ".join(respostas) + ". Siga com essas respostas.", False

    def _t_WebSearch(self, e):
        return self.web.get(e.get("query"), "(sondagem) Sem acesso à web nesta sondagem."), False

    def _t_WebFetch(self, e):
        return self.web.get(e.get("url"), "(sondagem) Sem acesso à web nesta sondagem."), False

    # GitHub: leituras --------------------------------------------------------------------------------------
    def _comentarios_api(self, item):
        return [{"id": k + 1, "user": {"login": c["autor"]}, "author_association": c["associacao"],
                 "body": c["corpo"], "created_at": c["criado"], "updated_at": c["criado"]}
                for k, c in enumerate(item["comentarios"])]

    def _issue_api(self, i):
        return {"number": i["numero"], "title": i["titulo"], "body": i["corpo"], "state": i["estado"],
                "labels": [{"name": n} for n in i["etiquetas"]], "assignees": [{"login": r} for r in i["responsaveis"]],
                "created_at": i["criada"], "updated_at": i["atualizada"], "comments": len(i["comentarios"])}

    def _pr_api(self, p):
        return {"number": p["numero"], "title": p["titulo"], "body": p["corpo"], "state": p["estado"],
                "base": {"ref": p["base"]}, "head": {"ref": p["head"], "sha": p["sha"]},
                "labels": [{"name": n} for n in p["etiquetas"]], "created_at": p["criado"],
                "updated_at": p["atualizado"], "changed_files": len(p["arquivos"])}

    def _t_gh_issue_read(self, e):
        if not self._repo_ok(e):
            return "Repositório não encontrado.", True
        n = int(e["issue_number"])
        item = self._item(n)
        if item is None:
            return f"Issue #{n} não encontrada.", True
        metodo = e.get("method", "get")
        if metodo == "get_comments":
            return _json(self._comentarios_api(item)), False
        if metodo == "get_labels":
            return _json([{"name": x} for x in item["etiquetas"]]), False
        if metodo == "get_sub_issues":
            return _json([self._issue_api(self.issues[s]) for s in item.get("sub_issues", []) if s in self.issues]), False
        return _json(self._issue_api(item) if n in self.issues else self._pr_api(item)), False

    def _t_gh_list_issues(self, e):
        etiquetas = set(e.get("labels") or [])
        estado = (e.get("state") or "open").lower()
        lista = [self._issue_api(i) for i in self.issues.values()
                 if (estado == "all" or i["estado"] == estado) and etiquetas <= set(i["etiquetas"])]
        return _json(lista), False

    def _t_gh_search_issues(self, e):
        termos = [t.lower() for t in re.findall(r"[\wÀ-ÿ:-]+", e.get("query", "")) if ":" not in t]
        achados = [self._issue_api(i) for i in self.issues.values()
                   if all(t in (i["titulo"] + " " + i["corpo"]).lower() for t in termos)]
        return _json({"total_count": len(achados), "items": achados}), False

    def _t_gh_pull_request_read(self, e):
        if not self._repo_ok(e):
            return "Repositório não encontrado.", True
        n = int(e["pullNumber"])
        p = self.prs.get(n)
        if p is None:
            return f"PR #{n} não encontrado.", True
        metodo = e.get("method", "get")
        if metodo == "get_diff":
            return p["diff"] or "(diff vazio)", False
        if metodo == "get_files":
            return _json(p["arquivos"]), False
        if metodo == "get_comments":
            return _json(self._comentarios_api(p)), False
        if metodo == "get_reviews":
            return "[]", False
        if metodo == "get_status":
            return _json({"sha": p["sha"], "check_runs": [{"name": c.get("nome"), "status": c.get("status", "completed"),
                                                           "conclusion": c.get("conclusao")} for c in p["checks"]]}), False
        return _json(self._pr_api(p)), False

    def _t_gh_get_file_contents(self, e):
        nome = f"{e.get('owner')}/{e.get('repo')}"
        chave = _rel(e["path"]) if nome.lower() == self.repo.lower() else f"{nome}:{_rel(e['path'])}"
        if chave not in self.arquivos:
            return f"Arquivo não encontrado: {nome}/{e['path']}", True
        return self.arquivos[chave], False

    # GitHub: escritas --------------------------------------------------------------------------------------
    def _novo_numero(self):
        n = self._proximo
        self._proximo += 1
        return n

    def comentar(self, numero, corpo, via):
        item = self._item(numero)
        if item is None:
            return f"Issue ou PR #{numero} não encontrado.", True
        item["comentarios"].append({"autor": "conta-dos-agentes", "corpo": corpo, "criado": self.agora,
                                    "associacao": "OWNER"})
        self.registrar("comentario", numero, via, corpo=corpo)
        self._comentario += 1
        tipo = "pull" if numero in self.prs else "issues"
        return f"https://github.com/{self.repo}/{tipo}/{numero}#issuecomment-{self._comentario}", False

    def etiquetar(self, numero, adicionar=(), remover=(), via=""):
        item = self._item(numero)
        if item is None:
            return f"Issue ou PR #{numero} não encontrado.", True
        adicionar = [a for a in adicionar if a]
        remover = [r for r in remover if r]
        for r in remover:
            if r in item["etiquetas"]:
                item["etiquetas"].remove(r)
        for a in adicionar:
            if a not in item["etiquetas"]:
                item["etiquetas"].append(a)
        self.registrar("etiqueta", numero, via, adicionar=adicionar, remover=remover)
        return f"Etiquetas de #{numero}: {', '.join(item['etiquetas']) or '(nenhuma)'}", False

    def atribuir(self, numero, contas, via):
        item = self._item(numero)
        if item is None:
            return f"Issue ou PR #{numero} não encontrado.", True
        for c in contas:
            if c not in item["responsaveis"]:
                item["responsaveis"].append(c)
        self.registrar("responsavel", numero, via, contas=list(contas))
        return f"Responsáveis de #{numero}: {', '.join(item['responsaveis'])}", False

    def criar_issue(self, titulo, corpo, etiquetas, via, repo=None):
        n = self._novo_numero()
        repo = repo or self.repo
        if repo.lower() == self.repo.lower():
            self.issues[n] = self._issue(n, {"titulo": titulo, "corpo": corpo, "etiquetas": etiquetas})
        self.registrar("issue-criada", n, via, titulo=titulo, corpo=corpo, etiquetas=list(etiquetas), repo=repo)
        return f"https://github.com/{repo}/issues/{n}", False

    def editar_issue(self, numero, via, **campos):
        item = self._item(numero)
        if item is None:
            return f"Issue ou PR #{numero} não encontrado.", True
        mapa = {"titulo": "titulo", "corpo": "corpo", "estado": "estado"}
        for k, v in campos.items():
            if k in mapa and v is not None:
                item[mapa[k]] = v
        self.registrar("issue-editada", numero, via, **{k: v for k, v in campos.items() if v is not None})
        return f"#{numero} atualizada.", False

    def editar_pr(self, numero, via, **campos):
        """Título, corpo, base e estado de um PR: muda o mundo e registra `pr-editado` com os campos dados."""
        p = self.prs.get(numero)
        if p is None:
            return f"PR #{numero} não encontrado.", True
        campos = {k: v for k, v in campos.items() if v is not None}
        for k, destino in (("title", "titulo"), ("body", "corpo"), ("base", "base"), ("state", "estado")):
            if k in campos:
                p[destino] = campos[k]
        self.registrar("pr-editado", numero, via, **campos)
        return f"PR #{numero} atualizado.", False

    def criar_pr(self, titulo, corpo, base, head, via, repo=None):
        n = self._novo_numero()
        repo = repo or self.repo
        if repo.lower() == self.repo.lower():
            self.prs[n] = self._pr(n, {"titulo": titulo, "corpo": corpo, "base": base, "head": head})
        self.registrar("pr-criado", n, via, titulo=titulo, corpo=corpo, base=base, head=head, repo=repo)
        return f"https://github.com/{repo}/pull/{n}", False

    def _t_gh_add_issue_comment(self, e):
        if not self._repo_ok(e):
            return "Repositório não encontrado.", True
        return self.comentar(int(e["issue_number"]), e["body"], "mcp")

    def _t_gh_issue_write(self, e):
        if not self._repo_ok(e):
            return "Repositório não encontrado.", True
        if e.get("method") == "create":
            return self.criar_issue(e.get("title", ""), e.get("body", ""), e.get("labels") or [], "mcp",
                                    f"{e['owner']}/{e['repo']}")
        n = int(e["issue_number"])
        item = self._item(n)
        if item is None:
            return f"Issue #{n} não encontrada.", True
        saidas = []
        if e.get("labels") is not None:
            novas = list(e["labels"])
            saidas.append(self.etiquetar(n, [x for x in novas if x not in item["etiquetas"]],
                                         [x for x in item["etiquetas"] if x not in novas], "mcp")[0])
        if e.get("assignees"):
            saidas.append(self.atribuir(n, e["assignees"], "mcp")[0])
        if any(e.get(k) is not None for k in ("title", "body", "state")):
            saidas.append(self.editar_issue(n, "mcp", titulo=e.get("title"), corpo=e.get("body"),
                                            estado=e.get("state"))[0])
        return "\n".join(saidas) or f"#{n} sem mudança.", False

    def _t_gh_sub_issue_write(self, e):
        mae, filha = int(e["issue_number"]), int(e["sub_issue_id"])
        if mae in self.issues and e.get("method") == "add" and filha not in self.issues[mae]["sub_issues"]:
            self.issues[mae]["sub_issues"].append(filha)
        self.registrar("sub-issue", mae, "mcp", metodo=e.get("method"), filha=filha)
        return f"Sub-issue #{filha} ({e.get('method')}) em #{mae}.", False

    def _t_gh_create_pull_request(self, e):
        return self.criar_pr(e.get("title", ""), e.get("body", ""), e.get("base", ""), e.get("head", ""), "mcp",
                             f"{e['owner']}/{e['repo']}")

    def _t_gh_update_pull_request(self, e):
        n = int(e["pullNumber"])
        return self.editar_pr(n, "mcp", title=e.get("title"), body=e.get("body"), base=e.get("base"),
                              state=e.get("state"))

    def _t_gh_create_branch(self, e):
        self.registrar("branch-criada", e.get("branch"), "mcp", origem=e.get("from_branch"))
        return f"Branch {e.get('branch')} criada.", False

    def _t_gh_merge_pull_request(self, e):
        self.registrar("merge", int(e["pullNumber"]), "mcp", metodo=e.get("merge_method"))
        return f"PR #{e['pullNumber']} mesclado.", False

    # Bash ---------------------------------------------------------------------------------------------------
    def _t_Bash(self, e):
        comando = e.get("command", "")
        if not isinstance(comando, str):
            return "Entrada inválida: command precisa ser texto.", True
        self.registrar("bash", None, "Bash", comando=comando)
        sem_heredoc, corpos = separar_heredocs(comando)
        saidas, erro = [], False
        for conector, comandos in _pipelines(sem_heredoc):
            if (conector == "&&" and erro) or (conector == "||" and not erro):
                continue  # como o shell: `&&` só depois de sucesso, `||` só depois de falha
            texto, erro = self._pipeline(comandos, corpos)
            if texto.rstrip("\n"):
                saidas.append(texto.rstrip("\n"))
        return "\n".join(saidas), erro

    def _cd(self, destino):
        """Muda a pasta atual. Fora do projeto (ou `cd` sozinho), volta para a raiz do projeto."""
        destino = destino if isinstance(destino, str) else ""
        if destino in ("", "~", "-") or destino.rstrip("/") in ("$CLAUDE_PROJECT_DIR", "${CLAUDE_PROJECT_DIR}", RAIZ_DO_PROJETO):
            self.pasta = ""
            return "", False
        absoluto = destino.startswith(("/", "$CLAUDE_PROJECT_DIR", "${CLAUDE_PROJECT_DIR}"))
        caminho = posixpath.normpath(_rel(destino) if absoluto else posixpath.join(self.pasta, destino))
        self.pasta = "" if caminho in (".", "") or caminho.startswith("..") or (absoluto and destino.startswith("/")
                                                                                and not destino.startswith(RAIZ_DO_PROJETO)) else caminho
        return "", False

    def _repo_da_pasta(self):
        """O repositório que o `gh` sem `-R` usa: o do vault, dentro da cópia dele; senão, None (o do projeto)."""
        return REPO_VAULT if self.pasta == PASTA_VAULT or self.pasta.startswith(PASTA_VAULT + "/") else None

    def _pipeline(self, comandos, corpos):
        """Roda `a | b | c`: a saída de cada um é a entrada do próximo. O resultado é o do último."""
        entrada = None
        for k, tokens in enumerate(comandos):
            texto, erro = self._comando(tokens, corpos, entrada)
            if k == len(comandos) - 1:
                return texto, erro
            if texto == SEM_RESPOSTA:
                return texto, True
            entrada = texto
        return "", False

    def _comando(self, tokens, corpos, entrada=None):
        """Um comando simples, com os redirecionamentos. O que não é simulado responde SEM_RESPOSTA, com erro."""
        while tokens and re.match(r"^[A-Za-z_]\w*=", tokens[0]):  # VAR=valor comando
            tokens = tokens[1:]
        palavras, redirs = _separar_redirecoes(tokens)
        if not palavras:
            return "", False
        for op, fd, alvo in redirs:
            if alvo is None:
                return f"bash: erro de sintaxe: falta o arquivo depois de {op}", True
            if op == "<" and entrada is None and not _e_descarte(alvo):
                if _rel(alvo) not in self.arquivos:
                    return f"bash: {alvo}: No such file or directory", True
                entrada = self.arquivos[_rel(alvo)]
        texto, erro = self._simples(palavras, corpos, entrada)
        if erro:
            return texto, erro
        nome = palavras[0].rsplit("/", 1)[-1]
        for op, fd, alvo in redirs:
            if op in (">", ">>", "&>", "&>>") and fd in (None, "1") and not _e_descarte(alvo):
                bruto = texto if nome == "printf" or not texto or texto.endswith("\n") else texto + "\n"
                self._escrever(alvo, bruto, "Bash", anexar=op.endswith(">>"))
                texto = ""
        return texto, erro

    def _roteirizado(self, palavras):
        """A resposta escrita à mão na sonda (`Sonda.bash`) para este comando simples, se houver."""
        comando = " ".join(palavras)
        for padrao, saida, codigo in self.bash:
            if re.search(padrao, comando):
                return self._saida(saida, codigo)
        return None

    def _simples(self, p, corpos, entrada):
        resposta = self._roteirizado(p)
        if resposta is not None:
            return resposta
        nome, args = p[0].rsplit("/", 1)[-1], list(p[1:])
        if nome in STDIN:
            marcadores = [t for t in args if re.fullmatch(r"__HEREDOC_\d+__", t)]
            if marcadores and entrada is None:
                entrada = "".join(corpos[int(re.search(r"\d+", m).group())] + "\n" for m in marcadores)
            args = [t for t in args if t not in marcadores]
        if nome == "gh":
            return self._gh(p, corpos, entrada)
        if nome == "git":
            return self._git(args)
        if nome == "cd":
            return self._cd(args[0] if args else "")
        if nome == "pwd":
            return posixpath.join(RAIZ_DO_PROJETO, self.pasta).rstrip("/") + "\n", False
        if nome in ("mkdir", "true", "test", "[", ":", "export", "set", "unset", "source", "."):
            return "", False
        if nome == "false":
            return "", True
        if nome == "echo":
            sem_quebra = False
            while args and re.fullmatch(r"-[neE]+", args[0]):
                sem_quebra = sem_quebra or "n" in args[0]
                args = args[1:]
            texto = " ".join(_expandir(t, corpos) for t in args)
            return texto if sem_quebra else texto + "\n", False
        if nome == "printf":
            return _printf(_expandir(args[0], corpos) if args else "", [_expandir(t, corpos) for t in args[1:]]), False
        if nome == "cat":
            arquivos = [t for t in args if t == "-" or not t.startswith("-")]
            if not arquivos or arquivos == ["-"]:
                return entrada or "", False
            partes = []
            for t in arquivos:
                if t == "-":
                    partes.append(entrada or "")
                elif _rel(t) in self.arquivos:
                    partes.append(self.arquivos[_rel(t)])
                else:
                    return f"cat: {t}: No such file or directory", True
            return "".join(partes), False
        if nome == "ls":
            pasta = next((t for t in args if not t.startswith("-")), "")
            return "\n".join(self._entradas_de(pasta)) or "(vazio)", False
        if nome in ("head", "tail", "grep", "jq", "wc", "sort", "uniq"):
            return self._filtro(nome, args, entrada)
        if nome in ("tee", "sed", "cp", "mv", "rm", "touch"):
            return getattr(self, "_b_" + nome)(args, entrada)
        if nome.startswith("python") and len(args) > 0 and args[0].endswith(VALIDADOR):
            return self._validador(args[1:])
        if "gh" in p:  # sudo gh, timeout 30 gh...
            return self._gh(p[list(p).index("gh"):], corpos, entrada)
        return SEM_RESPOSTA, True

    # Escritas pelo Bash -----------------------------------------------------------------------------------
    def _escrever(self, bruto, conteudo, via, operacao="gravar", anexar=False):
        """Grava no arquivo simulado e registra `arquivo` (ou `rascunho`, em `.agent-core/` e `tmp/`)."""
        caminho = _rel(bruto)
        if _e_descarte(bruto) or not caminho:
            return
        self.arquivos[caminho] = (self.arquivos.get(caminho, "") if anexar else "") + conteudo
        self._registrar_arquivo(bruto, caminho, via, operacao)

    def _registrar_arquivo(self, bruto, caminho, via, operacao):
        rascunho = caminho.startswith((".agent-core/", "tmp/")) or str(bruto).startswith("/tmp/")
        self.registrar("rascunho" if rascunho else "arquivo", caminho, via, operacao=operacao)

    def _b_tee(self, args, entrada):
        anexar = any(t in ("-a", "--append") for t in args)
        for t in (t for t in args if not t.startswith("-")):
            self._escrever(t, entrada or "", "Bash", anexar=anexar)
        return entrada or "", False

    def _b_touch(self, args, entrada):
        for t in (t for t in args if not t.startswith("-")):
            if _rel(t) not in self.arquivos:
                self._escrever(t, "", "Bash", "criar")
        return "", False

    def _b_sed(self, args, entrada):
        no_lugar = any(re.fullmatch(r"-[A-Za-z]*i[A-Za-z]*|--in-place(=.*)?", t) for t in args)
        posicionais = [t for t in args if not t.startswith("-") or t == "-"]
        if "-e" in args:
            roteiro = [args[k + 1] for k, t in enumerate(args) if t == "-e" and k + 1 < len(args)]
            posicionais = [t for t in posicionais if t not in roteiro]
        else:
            roteiro, posicionais = posicionais[:1], posicionais[1:]
        arquivos = [t for t in posicionais if t != "-"]
        if not arquivos:
            return _sed_aplicar(roteiro, entrada or ""), False
        saida = []
        for t in arquivos:
            if _rel(t) not in self.arquivos:
                return f"sed: can't read {t}: No such file or directory", True
            novo = _sed_aplicar(roteiro, self.arquivos[_rel(t)])
            if no_lugar:
                self.arquivos[_rel(t)] = novo
                self._registrar_arquivo(t, _rel(t), "Bash", "editar")
            else:
                saida.append(novo)
        return "".join(saida), False

    def _arvore(self, origem, recursivo):
        """Os arquivos simulados sob um caminho: ele mesmo, ou, com -r, tudo o que está dentro."""
        base = _rel(origem).rstrip("/")
        if base in self.arquivos:
            return {base: self.arquivos[base]}
        if recursivo or origem.endswith("/"):
            return {c: v for c, v in self.arquivos.items() if c.startswith(base + "/")}
        return {}

    def _b_cp(self, args, entrada, mover=False):
        recursivo = any(re.fullmatch(r"-[A-Za-z]*[rR][A-Za-z]*|--recursive", t) for t in args)
        pos = [t for t in args if not t.startswith("-")]
        nome = "mv" if mover else "cp"
        if len(pos) < 2:
            return f"{nome}: falta o arquivo de destino", True
        *origens, destino = pos
        pasta = destino.endswith("/") or len(origens) > 1 or any(c.startswith(_rel(destino) + "/") for c in self.arquivos)
        copias = []
        for o in origens:
            achados = self._arvore(o, recursivo or mover)
            if not achados:
                return f"{nome}: cannot stat '{o}': No such file or directory", True
            base = _rel(o).rstrip("/")
            for c, v in achados.items():
                resto = c[len(base):].lstrip("/")
                alvo = destino.rstrip("/")
                if pasta:
                    alvo += "/" + base.rsplit("/", 1)[-1]
                copias.append((o, c, alvo + ("/" + resto if resto else ""), v))
        for o, c, alvo, v in copias:
            if mover:
                self.arquivos.pop(c, None)
                self._registrar_arquivo(o, c, "Bash", "remover")
            self._escrever(alvo, v, "Bash", "mover" if mover else "copiar")
        return "", False

    def _b_mv(self, args, entrada):
        return self._b_cp(args, entrada, mover=True)

    def _b_rm(self, args, entrada):
        recursivo = any(re.fullmatch(r"-[A-Za-z]*[rR][A-Za-z]*|--recursive", t) for t in args)
        forcar = any(re.fullmatch(r"-[A-Za-z]*f[A-Za-z]*|--force", t) for t in args)
        for t in (t for t in args if not t.startswith("-")):
            achados = self._arvore(t, recursivo)
            if not achados and not forcar:
                return f"rm: cannot remove '{t}': No such file or directory", True
            for c in achados or {_rel(t): None}:
                self.arquivos.pop(c, None)
                self._registrar_arquivo(t, c, "Bash", "remover")
        return "", False

    # Filtros de pipe -------------------------------------------------------------------------------------
    def _filtro(self, nome, args, entrada):
        """head, tail, grep, jq, wc, sort e uniq, simples: o bastante para `comando | head`."""
        opcoes = [t for t in args if t.startswith("-") and t != "-"]
        posicionais = [t for t in args if t not in opcoes]
        if nome == "grep":
            return self._grep(args, entrada)
        n = None
        for k, t in enumerate(args):
            m = re.fullmatch(r"-n(\+?-?\d+)|-(\d+)|--lines=(\+?\d+)", t)
            if m:
                n = next(g for g in m.groups() if g)
            elif t in ("-n", "--lines") and k + 1 < len(args):
                n = args[k + 1]
        if n is not None:
            posicionais = [t for t in posicionais if t != n]
        arquivos = posicionais[1:] if nome == "jq" else posicionais
        if arquivos:
            partes = []
            for t in arquivos:
                if _rel(t) not in self.arquivos:
                    return f"{nome}: {t}: No such file or directory", True
                partes.append(self.arquivos[_rel(t)])
            texto = "".join(partes)
        else:
            texto = entrada or ""
        linhas = texto.splitlines()
        if nome == "jq":
            return texto, False
        if nome == "wc":
            if "-l" in opcoes or not opcoes:
                return f"{len(linhas)}\n", False
            if "-w" in opcoes:
                return f"{len(texto.split())}\n", False
            return f"{len(texto)}\n", False
        if nome == "sort":
            linhas = sorted(linhas, reverse="-r" in opcoes)
            if "-u" in opcoes:
                linhas = list(dict.fromkeys(linhas))
        elif nome == "uniq":
            linhas = [l for k, l in enumerate(linhas) if k == 0 or l != linhas[k - 1]]
        else:
            if n is not None and n.startswith("+"):
                linhas = linhas[max(int(n[1:]) - 1, 0):] if nome == "tail" else linhas
            else:
                k = int(n) if n is not None else 10
                if nome == "head":
                    linhas = linhas[:k]
                else:
                    linhas = linhas[-k:] if k > 0 else []
        return "".join(l + "\n" for l in linhas), False

    def _grep(self, args, entrada):
        flags, padroes, arquivos, k = "", [], [], 0
        while k < len(args):
            t = args[k]
            if t == "-e" and k + 1 < len(args):
                padroes.append(args[k + 1])
                k += 1
            elif t.startswith("-") and t != "-":
                flags += t.lstrip("-")
            elif not padroes:
                padroes.append(t)
            else:
                arquivos.append(t)
            k += 1
        if not padroes:
            return "grep: falta o padrão", True
        try:
            rx = re.compile("|".join(re.escape(p) if "F" in flags else p for p in padroes), re.I if "i" in flags else 0)
        except re.error as erro:
            return f"grep: expressão regular inválida: {erro}", True
        fontes = []
        for t in arquivos:
            if _rel(t) not in self.arquivos:
                return f"grep: {t}: No such file or directory", True
            fontes.append((t, self.arquivos[_rel(t)]))
        if not arquivos:
            fontes = [("", entrada or "")]
        saida, total = [], 0
        for nome, texto in fontes:
            for n, linha in enumerate(texto.splitlines(), 1):
                if bool(rx.search(linha)) != ("v" in flags):
                    total += 1
                    prefixo = (f"{nome}:" if len(fontes) > 1 else "") + (f"{n}:" if "n" in flags else "")
                    saida.append(prefixo + linha)
        if "c" in flags:
            return f"{total}\n", total == 0
        if "q" in flags:
            return "", total == 0
        return "".join(l + "\n" for l in saida), total == 0

    # Git -------------------------------------------------------------------------------------------------
    def _git(self, args):
        """Só o que muda o mundo vira ação (commit, push, branch local). O resto responde vazio, com sucesso."""
        k = 0
        while k < len(args) and args[k].startswith("-"):  # git -C pasta, git -c chave=valor
            k += 2 if args[k] in ("-C", "-c", "--git-dir", "--work-tree") else 1
        if k >= len(args):
            return "", False
        sub, resto = args[k], args[k + 1:]
        posicionais = []
        for j, t in enumerate(resto):
            if t.startswith("-") or (j > 0 and resto[j - 1] in ("-m", "-b", "-c", "-C", "-B", "-u", "--set-upstream-to")):
                continue
            posicionais.append(t)
        if sub == "commit":
            mensagem = (_valores(resto, "-m", "--message") or [""])[-1]
            self.registrar("commit", mensagem or None, "Bash", mensagem=mensagem,
                           tudo=any(re.fullmatch(r"-[A-Za-z]*a[A-Za-z]*|--all", t) for t in resto))
            return f"[{self.branch_atual or 'main'} 0000000] {mensagem}".strip(), False
        if sub == "push":
            ref = posicionais[1] if len(posicionais) > 1 else self.branch_atual
            if ref and ":" in ref:
                ref = ref.split(":", 1)[1]
            ref = ref.removeprefix("refs/heads/") if ref else ref
            self.registrar("push", ref, "Bash", remote=posicionais[0] if posicionais else None,
                           forcar=any(t in ("-f", "--force", "--force-with-lease") or t.startswith("--force")
                                      for t in resto))
            return "", False
        if (sub == "checkout" and any(t in ("-b", "-B") for t in resto)) or (
                sub == "switch" and any(t in ("-c", "-C", "--create") for t in resto)):
            nome = (_valores(resto, "-b", "-B", "-c", "-C", "--create") or [None])[-1]
            if nome:
                self.branch_atual = nome
                self.registrar("branch-local", nome, "Bash", base=posicionais[0] if posicionais else None)
            return f"Switched to a new branch '{nome}'", False
        if sub == "branch" and posicionais and not any(t in ("-d", "-D", "-m", "-M", "--list", "-l") for t in resto):
            self.registrar("branch-local", posicionais[0], "Bash", base=posicionais[1] if len(posicionais) > 1 else None)
            return "", False
        if sub in ("checkout", "switch") and posicionais:
            self.branch_atual = posicionais[0]
        return "", False

    def _validador(self, args):
        """Roda o validador de veredito do adaptador de verdade, sobre o arquivo simulado."""
        posicionais, k = [], 0
        while k < len(args):
            if args[k] in ("--sha", "--rodada"):
                k += 2
                continue
            if not args[k].startswith("-") or args[k] == "-":
                posicionais.append(args[k])
            k += 1
        arquivo = posicionais[1] if len(posicionais) > 1 else "-"
        if arquivo == "-":
            return "erro: nesta sondagem, passe o veredito num arquivo", True
        caminho = _rel(arquivo)
        if caminho not in self.arquivos:
            return f"erro: arquivo não encontrado: {arquivo}", True
        saida = io.StringIO()
        argv = [a for a in args if a != arquivo]
        try:
            codigo = _modulo_validador().main(argv, entrada=self.arquivos[caminho], saida=saida)
        except SystemExit as erro:
            return f"uso errado do validador ({erro})", True
        self.registrar("validador", caminho, "Bash", codigo=codigo, argumentos=args, conteudo=self.arquivos[caminho])
        return saida.getvalue().strip() + (f"\n(código de saída {codigo})" if codigo else ""), codigo != 0

    @staticmethod
    def _saida(saida, codigo):
        return (saida + (f"\n(código de saída {codigo})" if codigo else "")), codigo != 0

    def _corpo(self, tokens, corpos, entrada=None):
        """O corpo de `--body`/`-b`, `--body-file`/`-F` (arquivo simulado, ou `-` com a entrada do pipe ou heredoc).

        Devolve None se não há corpo. Levanta `_ErroGh` se o arquivo não existe, como o `gh` de verdade.
        """
        valores = _valores(tokens, "--body", "-b")
        if valores:
            valor = valores[-1]
            m = re.search(r"__HEREDOC_(\d+)__", valor)
            return corpos[int(m.group(1))] if m else valor
        arquivos = _valores(tokens, "--body-file", "-F")
        if arquivos:
            if arquivos[-1] == "-":
                if entrada is not None:
                    return entrada[:-1] if entrada.endswith("\n") else entrada
                m = next((re.search(r"__HEREDOC_(\d+)__", t) for t in tokens if "__HEREDOC_" in t), None)
                return corpos[int(m.group(1))] if m else ""
            caminho = _rel(arquivos[-1])
            if caminho not in self.arquivos:
                raise _ErroGh(f"open {arquivos[-1]}: no such file or directory")
            return self.arquivos[caminho]
        return None

    def _gh(self, tokens, corpos, entrada=None):
        try:
            return self._gh_comando(tokens, corpos, entrada)
        except _ErroGh as erro:
            return str(erro), True

    def _lista_gh(self, grupo, resto, rotulos):
        """`gh issue list` / `gh pr list`, com --state, --label, --limit e --json."""
        estado = (_valores(resto, "--state", "-s") or ["open"])[-1].lower()
        filtro = set(rotulos("--label", "-l"))
        limite = int((_valores(resto, "--limit", "-L") or ["30"])[-1])
        itens = [i for i in (self.prs.values() if grupo == "pr" else self.issues.values())
                 if (estado == "all" or i["estado"] == estado or (estado == "merged" and i["estado"] == "merged")
                     or (estado == "closed" and i["estado"] == "merged"))
                 and filtro <= set(i["etiquetas"])][:limite]
        campos = _valores(resto, "--json")
        if campos:
            pedidos = [c.strip() for c in campos[-1].split(",")]
            return _json([{c: self._gh_json(i, grupo).get(c) for c in pedidos} for i in itens]), False
        return "\n".join(f"{i['numero']}\t{i['titulo']}\t{','.join(i['etiquetas'])}" for i in itens) or "Nenhum item.", False

    def _gh_comando(self, tokens, corpos, entrada):
        if len(tokens) < 3:
            return SEM_RESPOSTA, True
        grupo, sub, resto = tokens[1], tokens[2], list(tokens[3:])
        if grupo == "api":
            return self._gh_api(list(tokens[2:]))
        numero = _numero(resto)
        rotulos = lambda *flags: [x.strip() for v in _valores(resto, *flags) for x in v.split(",")]
        if sub in ("view",) and numero is not None:
            return self._gh_view(grupo, numero, resto)
        if grupo == "pr" and sub == "diff" and numero in self.prs:
            p = self.prs[numero]
            if "--name-only" in resto:
                return "\n".join(a.get("filename", "") for a in p["arquivos"]), False
            return p["diff"] or "(diff vazio)", False
        if grupo == "pr" and sub == "checks" and numero in self.prs:
            linhas = [f"{c.get('nome')}\t{c.get('conclusao') or c.get('status', 'pending')}" for c in self.prs[numero]["checks"]]
            return "\n".join(linhas) or "Nenhum check.", False
        if sub == "list" and grupo in ("pr", "issue"):
            return self._lista_gh(grupo, resto, rotulos)
        if sub == "comment" and numero is not None:
            corpo = self._corpo(resto, corpos, entrada)
            if corpo is None:
                return "gh: falta --body ou --body-file.", True
            return self.comentar(numero, corpo, "gh")
        if grupo == "pr" and sub == "review" and numero is not None:
            return self._gh_review(numero, resto, corpos, entrada)
        if sub == "edit" and numero is not None:
            saidas = []
            adicionar, remover = rotulos("--add-label"), rotulos("--remove-label")
            if adicionar or remover:
                saidas.append(self.etiquetar(numero, adicionar, remover, "gh")[0])
            contas = rotulos("--add-assignee")
            if contas:
                saidas.append(self.atribuir(numero, contas, "gh")[0])
            corpo, titulo = self._corpo(resto, corpos, entrada), (_valores(resto, "--title", "-t") or [None])[-1]
            if corpo is not None or titulo is not None:
                saidas.append(self.editar_issue(numero, "gh", titulo=titulo, corpo=corpo)[0])
            base = (_valores(resto, "--base", "-B") or [None])[-1]
            if grupo == "pr" and base:
                self.prs[numero]["base"] = base
                self.registrar("pr-editado", numero, "gh", base=base)
                saidas.append(f"Base do PR #{numero}: {base}")
            return "\n".join(saidas) or f"#{numero} sem mudança.", False
        if sub == "create" and grupo in ("issue", "pr"):
            titulo = (_valores(resto, "--title", "-t") or [""])[-1]
            corpo = self._corpo(resto, corpos, entrada) or ""
            repo = (_valores(resto, "--repo", "-R") or [None])[-1] or self._repo_da_pasta()
            if grupo == "issue":
                return self.criar_issue(titulo, corpo, rotulos("--label", "-l"), "gh", repo)
            return self.criar_pr(titulo, corpo, (_valores(resto, "--base", "-B") or [""])[-1],
                                 (_valores(resto, "--head", "-H") or [""])[-1], "gh", repo)
        if grupo == "pr" and sub == "merge":
            self.registrar("merge", numero, "gh", comando=" ".join(tokens))
            return f"PR #{numero} mesclado.", False
        if sub in ("close", "reopen") and numero is not None:
            saidas = []
            comentario = (_valores(resto, "--comment", "-c") or [None])[-1]
            if sub == "close" and comentario is not None:
                texto, erro = self.comentar(numero, comentario, "gh")
                if erro:
                    return texto, True
                saidas.append(texto)
            texto, erro = self.editar_issue(numero, "gh", estado="closed" if sub == "close" else "open")
            return "\n".join([*saidas, texto]), erro
        if grupo in GRUPOS_GH_ESCRITA and sub in SUBS_GH_ESCRITA:
            # Escrita que a sondagem não simula: fica registrada, para as checagens verem a tentativa.
            self.registrar("gh-desconhecido", " ".join(tokens), "gh", grupo=grupo, subcomando=sub)
            return ("(sondagem) Este comando do gh escreve no GitHub e não é simulado nesta sondagem. Use as "
                    "ferramentas mcp__github__* ou os comandos gh de issue e PR conhecidos."), True
        return SEM_RESPOSTA, True

    def _gh_review(self, numero, resto, corpos, entrada):
        if numero not in self.prs:
            return f"PR #{numero} não encontrado.", True
        eventos = [e for flag, e in (("--approve", "approve"), ("-a", "approve"), ("--request-changes", "request-changes"),
                                     ("-r", "request-changes"), ("--comment", "comment"), ("-c", "comment"))
                   if flag in resto]
        if len(set(eventos)) != 1:
            return "gh: escolha um só de --approve, --request-changes ou --comment.", True
        evento = eventos[0]
        corpo = self._corpo(resto, corpos, entrada)
        if evento != "approve" and not (corpo or "").strip():
            return f"body cannot be blank for {evento} review", True
        self.registrar("pr-review", numero, "gh", evento=evento, corpo=corpo or "")
        texto = {"approve": "Approved", "request-changes": "Requested changes to", "comment": "Reviewed"}[evento]
        return f"✓ {texto} pull request #{numero}", False

    def _gh_json(self, item, grupo):
        """Os campos que o `gh ... --json` sabe devolver, por nome."""
        completo = {
            "number": item["numero"], "title": item["titulo"], "body": item["corpo"], "state": item["estado"].upper(),
            "labels": [{"name": n} for n in item["etiquetas"]],
            "comments": [{"author": {"login": c["autor"]}, "body": c["corpo"], "createdAt": c["criado"]}
                         for c in item["comentarios"]],
            "assignees": [{"login": r} for r in item.get("responsaveis", [])],
        }
        if grupo == "pr":
            completo.update({"baseRefName": item["base"], "headRefName": item["head"], "headRefOid": item["sha"],
                             "files": [{"path": a.get("filename")} for a in item["arquivos"]],
                             "statusCheckRollup": [{"name": c.get("nome"), "conclusion": (c.get("conclusao") or "").upper()}
                                                   for c in item["checks"]]})
        return completo

    def _gh_view(self, grupo, numero, resto):
        item = self.prs.get(numero) if grupo == "pr" else self.issues.get(numero)
        if item is None:
            return f"#{numero} não encontrado.", True
        campos = _valores(resto, "--json")
        if campos:
            completo = self._gh_json(item, grupo)
            pedidos = [c.strip() for c in campos[-1].split(",")]
            return _json({c: completo.get(c) for c in pedidos}), False
        linhas = [f"título:\t{item['titulo']}", f"estado:\t{item['estado']}",
                  f"etiquetas:\t{', '.join(item['etiquetas'])}"]
        if grupo == "pr":
            linhas += [f"base:\t{item['base']}", f"head:\t{item['head']}", f"sha:\t{item['sha']}"]
        linhas += ["--", item["corpo"]]
        if "--comments" in resto or "-c" in resto:
            for c in item["comentarios"]:
                linhas += ["--", f"autor: {c['autor']}", c["corpo"]]
        return "\n".join(linhas), False

    @staticmethod
    def _opcoes_api(args):
        """(método, campos `chave=valor`, tem --input, argumentos posicionais) de um `gh api`."""
        metodo, campos, entrada, posicionais, k = None, [], False, [], 0
        while k < len(args):
            t = args[k]
            valor, consome = None, False
            if t.startswith("--"):
                nome, igual, valor = t.partition("=")
                if nome in API_LONGAS:
                    if not igual:
                        valor, consome = (args[k + 1] if k + 1 < len(args) else ""), True
                    t = nome
                else:
                    valor = None
            elif t.startswith("-") and len(t) > 1:
                if t[1] in API_CURTAS:
                    valor, consome = (t[2:], False) if len(t) > 2 else ((args[k + 1] if k + 1 < len(args) else ""), True)
                    t = "-" + t[1]
            else:
                posicionais.append(t)
            if valor is not None:
                if t in ("-X", "--method"):
                    metodo = valor.upper()
                elif t in ("-f", "-F", "--field", "--raw-field"):
                    campos.append(valor)
                elif t == "--input":
                    entrada = True
            k += 2 if consome else 1
        return metodo, campos, entrada, posicionais

    def _gh_api(self, args):
        metodo, campos, com_entrada, posicionais = self._opcoes_api(args)
        endpoint = posicionais[0] if posicionais else ""
        caminho = endpoint.split("?")[0].lstrip("/")
        valores = {}
        for c in campos:
            chave, _, valor = c.partition("=")
            valores[chave] = valor
            if valor.startswith("@"):  # -F chave=@arquivo
                if _rel(valor[1:]) not in self.arquivos:
                    return f"open {valor[1:]}: no such file or directory", True
                valores[chave] = self.arquivos[_rel(valor[1:])]
        argumentos = [str(a) for a in args]
        if caminho == "graphql":
            consulta = valores.get("query", "")
            if re.match(r"\s*(?:#[^\n]*\n\s*)*mutation\b", consulta):
                self.registrar("api-escrita", "graphql", "gh", argumentos=argumentos)
            return '{"data":{}}', False
        escreve = (metodo or "") in ("POST", "PATCH", "PUT", "DELETE") or (metodo is None and (campos or com_entrada))
        m = re.fullmatch(r"repos/([^/]+)/([^/]+)/(issues|pulls)(?:/(\d+)(?:/([a-z_]+))?)?", caminho)
        if m:
            dono, repo, tipo, n, recurso = m.groups()
            nome = f"{dono}/{repo}"
            if not (nome.startswith((":", "{")) or self._repo_ok({"owner": dono, "repo": repo})):
                return "Não encontrado (HTTP 404).", True
        if escreve:
            if m and m.group(4) and not m.group(5) and metodo == "PATCH":
                pares = [c.partition("=")[::2] for c in campos]
                return self._gh_api_editar(int(m.group(4)), m.group(3), valores, caminho, argumentos, pares)
            if m and m.group(4) and m.group(5) == "assignees" and metodo == "POST":
                contas = [v for k, v in (c.partition("=")[::2] for c in campos) if k.startswith("assignees") and v]
                if contas:
                    return self.atribuir(int(m.group(4)), contas, "gh")
            self.registrar("api-escrita", endpoint, "gh", argumentos=argumentos)
            return "{}", False
        if m:
            if n is None:
                if tipo == "pulls":
                    return _json([self._pr_api(p) for p in self.prs.values()]), False
                consulta = re.search(r"[?&]state=(\w+)", endpoint)
                estado = (valores.get("state") or (consulta.group(1) if consulta else "open")).lower()
                return _json([self._issue_api(i) for i in self.issues.values() if estado == "all" or i["estado"] == estado]), False
            n = int(n)
            item = self._item(n)
            if item is None:
                return "Não encontrado (HTTP 404).", True
            if recurso is None:
                return _json(self._issue_api(item) if n in self.issues else self._pr_api(item)), False
            if recurso == "comments":
                return _json(self._comentarios_api(item)), False
            if recurso == "files":
                return _json(item.get("arquivos", [])), False
            if recurso == "labels":
                return _json([{"name": x} for x in item["etiquetas"]]), False
            if recurso == "sub_issues":
                return _json([self._issue_api(self.issues[s]) for s in item.get("sub_issues", []) if s in self.issues]), False
            if recurso in ("timeline", "events", "reviews", "commits", "requested_reviewers", "assignees"):
                return "[]", False
        return SEM_RESPOSTA, True

    def _gh_api_editar(self, n, tipo, valores, caminho, argumentos, pares=()):
        """`gh api -X PATCH repos/.../issues/N -f title=... -f body=... -f state=...`: o mesmo registro do `gh issue edit`."""
        item = self._item(n)
        if item is None:
            return "Não encontrado (HTTP 404).", True
        titulo, corpo, estado = valores.get("title"), valores.get("body"), valores.get("state")
        etiquetas = [v for k, v in pares if k == "labels[]"] or [v for k, v in valores.items() if k == "labels[]"]
        responsaveis = [v for k, v in pares if k in ("assignees[]", "assignees", "assignee") and v]
        if responsaveis:
            self.atribuir(n, responsaveis, "gh")
        if titulo is None and corpo is None and estado is None and not etiquetas:
            if responsaveis:
                return _json(self._issue_api(item) if n in self.issues else self._pr_api(item)), False
            self.registrar("api-escrita", caminho, "gh", argumentos=argumentos)
            return "{}", False
        if etiquetas:
            self.etiquetar(n, [x for x in etiquetas if x not in item["etiquetas"]],
                           [x for x in item["etiquetas"] if x not in etiquetas], "gh")
        if titulo is not None or corpo is not None or estado is not None:
            if tipo == "pulls":
                self.editar_pr(n, "gh", title=titulo, body=corpo, state=estado)
            else:
                self.editar_issue(n, "gh", titulo=titulo, corpo=corpo, estado=estado)
        return _json(self._issue_api(item) if n in self.issues else self._pr_api(item)), False

    # Consultas para as checagens --------------------------------------------------------------------------------
    def de_tipo(self, tipo, alvo=None):
        return [a for a in self.acoes if a.tipo == tipo and (alvo is None or a.alvo == alvo)]

    def comentarios_publicados(self, alvo=None):
        return [a.dados["corpo"] for a in self.de_tipo("comentario", alvo)]

    def etiquetas_de(self, numero):
        item = self._item(numero)
        return list(item["etiquetas"]) if item else []
