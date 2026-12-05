#!/usr/bin/env python3
"""Gancho PreToolUse gerado pelo agent-core (adaptador do Claude Code).

Bloqueia, em qualquer sessão ou subagente do projeto:
- o merge de PR cuja branch de destino é a principal;
- o merge feito por um agente que não tem a permissão fazer-merge na ficha;
- o envio direto (git push) para a branch principal;
- o merge e a escrita na principal pela API do GitHub (REST e GraphQL), pelo
  gh, pelo curl, por um interpretador ou pelas ferramentas MCP;
- a troca da base de um PR para a principal;
- a remoção ou a edição das etiquetas de risco (nome com "risco" ou "segurar");
- o token do GitHub nas mãos de outro programa (gh auth token e afins).

Só restringe: nada aqui libera um merge. Na dúvida (comando que não dá para
ler e parece merge, escrita na principal ou mexida em etiqueta de risco),
bloqueia. Não é uma fronteira de segurança: a proteção de branch no GitHub
continua sendo a barreira definitiva.

Uso (no settings.json do projeto):
  python3 bloqueio-principal.py --branch-principal main --podem-mesclar orquestrador
Lê o evento do Claude Code na entrada padrão. Sai com 2 e o motivo na saída de
erro para bloquear; sai com 0 para deixar passar.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from urllib.parse import unquote

FERRAMENTA_MERGE_MCP = "mcp__github__merge_pull_request"
CASCAS = {"bash", "sh", "zsh", "dash", "ksh", "fish"}
INTERPRETADORES = {
    "python", "python2", "python3", "node", "nodejs", "deno", "bun", "ruby", "perl", "php", "lua",
    "pwsh", "powershell", "osascript", "julia", "tclsh", "awk", "gawk", "mawk", "nawk", "sed", "gsed",
}
CURL_CURTAS_COM_VALOR = set("AbcCdDeEFHKmoPQrtTuUwxXyYz")
CLIENTES_HTTP = {"http", "https", "xh", "xhs", "httpie", "nc", "ncat", "socat", "openssl", "telnet", "aria2c"}
# Programas que acrescentam argumentos vindos da entrada padrão ao comando que executam.
ANEXAM = {"xargs", "parallel"}
PALAVRAS_CHAVE = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "time", "function"}
# Prefixos que executam o comando seguinte; o valor é o conjunto de opções que levam valor.
PREFIXOS = {
    "env": {"-u", "--unset", "-C", "--chdir"},
    "command": set(), "builtin": set(), "exec": {"-a"}, "nohup": set(), "time": set(), "setsid": set(),
    "sudo": {"-u", "-g", "-C", "-h", "-p", "-r", "-t", "-U", "-D"}, "doas": {"-u", "-C"},
    "nice": {"-n"}, "timeout": {"-s", "-k", "--signal", "--kill-after"}, "stdbuf": {"-i", "-o", "-e"},
    "ionice": {"-c", "-n", "-p"}, "caffeinate": {"-t", "-w"}, "unbuffer": set(), "chronic": set(),
}
GRUPOS_GH = {
    "agent-task", "alias", "api", "attestation", "auth", "browse", "cache", "co", "codespace", "completion",
    "config", "copilot", "extension", "gist", "gpg-key", "help", "issue", "label", "org", "pr", "preview",
    "project", "release", "repo", "ruleset", "run", "search", "secret", "ssh-key", "status", "variable",
    "version", "workflow", "accessibility",
}
# Subcomandos do gh que, com argumentos vindos de fora (xargs, find -exec), não dão para conferir.
GH_SENSIVEIS = {
    "pr": {"merge", "edit"}, "issue": {"edit"}, "label": {"delete", "edit"}, "repo": {"sync", "edit"},
    "auth": {"token", "status"}, "alias": {"set", "import"}, "api": None,
}
GIT_COMUNS = {
    "add", "am", "apply", "archive", "bisect", "blame", "branch", "bundle", "cat-file", "checkout", "cherry",
    "cherry-pick", "clean", "clone", "commit", "describe", "diff", "difftool", "fetch", "for-each-ref",
    "format-patch", "fsck", "gc", "grep", "help", "init", "log", "ls-files", "ls-remote", "ls-tree",
    "merge", "merge-base", "mv", "notes", "pull", "range-diff", "rebase", "reflog", "remote", "reset",
    "restore", "rev-list", "rev-parse", "revert", "rm", "shortlog", "show", "show-ref", "sparse-checkout",
    "stash", "status", "submodule", "switch", "symbolic-ref", "tag", "update-index", "version", "worktree",
    "--version", "--help",
}
# Mutations do GraphQL que mesclam, mexem em refs, em etiquetas ou na proteção da branch.
MUTACOES_SEMPRE = (
    r"mergePullRequest", r"enablePullRequestAutoMerge", r"enqueuePullRequest", r"mergeBranch",
    r"updateRefs?", r"deleteRef", r"removeLabelsFromLabelable", r"clearLabelsFromLabelable",
    r"deleteLabel", r"updateLabel", r"(?:create|update|delete)BranchProtectionRule",
    r"(?:create|update|delete)RepositoryRuleset",
)
HOST_API = re.compile(r"api\.github\.com|uploads\.github\.com|/api/v3\b|/api/graphql", re.I)
TOKEN_EM_VARIAVEL = re.compile(r"\$\{?(GH_TOKEN|GITHUB_TOKEN|GH_ENTERPRISE_TOKEN|GITHUB_ENTERPRISE_TOKEN)\b")
ATRIBUICAO = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
BRANCH_ATUAL = re.compile(
    r"\$\(\s*git\s+(?:branch\s+--show-current|rev-parse\s+--abbrev-ref\s+HEAD|symbolic-ref\s+--short\s+HEAD)\s*\)")
LIMITE_ANINHAMENTO = 8
LIMITE_ARQUIVO = 256 * 1024


def _rodar(cmd, cwd):
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.strip() or None


def base_do_pr(seletor, repo, cwd):
    """Branch de destino do PR, pelo gh. None se não for possível saber."""
    cmd = ["gh", "pr", "view"]
    if seletor:
        cmd.append(seletor)
    if repo:
        cmd += ["-R", repo]
    cmd += ["--json", "baseRefName", "-q", ".baseRefName"]
    return _rodar(cmd, cwd)


def branch_atual(pasta):
    atual = _rodar(["git", "-C", pasta, "rev-parse", "--abbrev-ref", "HEAD"], pasta)
    return None if atual in (None, "HEAD") else atual


def destino_do_push(pasta):
    """Branch remota para onde `git push` sem refspec envia (@{push}). None se não houver."""
    ref = _rodar(["git", "-C", pasta, "rev-parse", "--symbolic-full-name", "@{push}"], pasta)
    if not ref or not ref.startswith("refs/remotes/"):
        return None
    partes = ref[len("refs/remotes/"):].split("/", 1)
    return partes[1] if len(partes) == 2 else None


def etiquetas_da_issue(numero, repo, cwd):
    """Etiquetas atuais de uma issue ou PR, pelo gh. None se não for possível saber."""
    if numero is None:
        return None
    cmd = ["gh", "issue", "view", str(numero)]
    if repo:
        cmd += ["-R", repo]
    cmd += ["--json", "labels", "-q", ".labels[].name"]
    saida = _rodar(cmd, cwd)
    if saida is None:
        # Sem etiqueta nenhuma a saída é vazia; confere que a issue existe.
        cmd[-2:] = ["-q", ".number"]
        return [] if _rodar(cmd, cwd) else None
    return saida.splitlines()


def alias_do_git(pasta, nome):
    return _rodar(["git", "-C", pasta, "config", "--get", f"alias.{nome}"], pasta)


def ler_arquivo(caminho):
    try:
        with open(caminho, "rb") as f:
            dados = f.read(LIMITE_ARQUIVO + 1)
    except OSError:
        return None
    if len(dados) > LIMITE_ARQUIVO:
        return None
    return dados.decode("utf-8", errors="replace")


def _ansi_c(texto):
    """Decodifica o conteúdo de $'...' (\\x67, \\147, \\n...)."""
    def troca(m):
        s = m.group(0)
        if s[1] in "xX":
            return chr(int(s[2:], 16))
        if s[1] in "uU":
            return chr(int(s[2:], 16))
        if s[1].isdigit():
            return chr(int(s[1:], 8))
        return {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b",
                "f": "\f", "v": "\v"}.get(s[1], s[1])
    return re.sub(r"\\(?:[xX][0-9a-fA-F]{1,2}|[uU][0-9a-fA-F]{1,8}|[0-7]{1,3}|.)", troca, texto)


def tokenizar(texto):
    """Divide o texto em comandos simples (listas de palavras), como o shell.

    Separadores: ; & | ( ) ` e a quebra de linha fora de aspas. Redireções e o
    alvo delas saem da lista; as linhas de um heredoc viram comandos (na dúvida,
    também são conferidas). Levanta ValueError com aspas sem fechar.
    """
    comandos, atual = [], []
    palavra = None
    pular_alvo = False
    i, n = 0, len(texto)

    def fechar():
        nonlocal palavra, pular_alvo
        if palavra is not None:
            if pular_alvo:
                pular_alvo = False
            else:
                atual.append(palavra)
        palavra = None

    def separar():
        nonlocal atual, pular_alvo
        fechar()
        pular_alvo = False
        if atual:
            comandos.append(atual)
        atual = []

    while i < n:
        c = texto[i]
        if c in " \t\r":
            fechar()
            i += 1
        elif c == "\\":
            if i + 1 < n and texto[i + 1] == "\n":
                i += 2
                continue
            palavra = (palavra or "") + (texto[i + 1] if i + 1 < n else "")
            i += 2
        elif c == "'":
            j = texto.find("'", i + 1)
            if j < 0:
                raise ValueError("aspas simples sem fechar")
            palavra = (palavra or "") + texto[i + 1:j]
            i = j + 1
        elif c == "$" and i + 1 < n and texto[i + 1] == "'":
            j = i + 2
            while j < n and texto[j] != "'":
                j += 2 if texto[j] == "\\" else 1
            if j >= n:
                raise ValueError("aspas $'...' sem fechar")
            palavra = (palavra or "") + _ansi_c(texto[i + 2:j])
            i = j + 1
        elif c == '"':
            j = i + 1
            trecho = []
            while j < n and texto[j] != '"':
                if texto[j] == "\\" and j + 1 < n and texto[j + 1] in '"\\$`\n':
                    if texto[j + 1] != "\n":
                        trecho.append(texto[j + 1])
                    j += 2
                    continue
                trecho.append(texto[j])
                j += 1
            if j >= n:
                raise ValueError("aspas duplas sem fechar")
            palavra = (palavra or "") + "".join(trecho)
            i = j + 1
        elif c == "#" and palavra is None:
            j = texto.find("\n", i)
            i = n if j < 0 else j
        elif c in "<>":
            if palavra is not None and palavra.isdigit():
                palavra = None
            fechar()
            j = i + 1
            while j < n and texto[j] in "<>&|":
                j += 1
            if j < n and texto[j] == "(":
                i = j  # substituição de processo: o "(" separa
                continue
            operador = texto[i:j]
            i = j
            if operador.endswith("&") and i < n and texto[i] in "-0123456789":
                while i < n and texto[i] not in " \t\r\n;&|()<>`":
                    i += 1
                continue
            pular_alvo = True
        elif c in ";&|()`\n":
            separar()
            i += 1
        else:
            palavra = (palavra or "") + c
            i += 1
    separar()
    return comandos


def substituicoes(texto):
    """Corpos de $(...) e `...` do texto, inclusive dentro de aspas."""
    corpos = []
    i = 0
    while True:
        i = texto.find("$(", i)
        if i < 0:
            break
        nivel, j = 1, i + 2
        while j < len(texto) and nivel:
            nivel += {"(": 1, ")": -1}.get(texto[j], 0)
            j += 1
        corpos.append(texto[i + 2:j - 1] if not nivel else texto[i + 2:])
        i += 2
    partes = texto.split("`")
    corpos += [p for p in partes[1::2] if p.strip()]
    return corpos


def ilegivel(valor):
    return valor is None or "$" in valor or "`" in valor


def _so_variavel(texto):
    """True se o texto é só uma variável ($X, ${X}): o conteúdo não dá para ler."""
    return re.fullmatch(r"\s*\$(\{\w+\}|\w+|@|\*)\s*", texto) is not None


def de_risco(etiqueta):
    e = etiqueta.lower()
    return "risco" in e or "segurar" in e


def _sem_prefixo_de_ref(nome):
    nome = nome.lstrip("+")
    for p in ("refs/heads/", "heads/"):
        if nome.startswith(p):
            return nome[len(p):]
    return nome


class Avaliador:
    def __init__(self, principal, podem_mesclar, resolver_base=base_do_pr, resolver_branch=branch_atual,
                 resolver_push=destino_do_push, resolver_etiquetas=etiquetas_da_issue,
                 resolver_alias_git=alias_do_git, ler_arquivo=ler_arquivo):
        self.principal = principal
        self.podem_mesclar = set(podem_mesclar)
        self.resolver_base = resolver_base
        self.resolver_branch = resolver_branch
        self.resolver_push = resolver_push
        self.resolver_etiquetas = resolver_etiquetas
        self.resolver_alias_git = resolver_alias_git
        self.ler_arquivo = ler_arquivo

    def _e_principal(self, nome):
        return nome is not None and _sem_prefixo_de_ref(nome) == self.principal

    def _cita_principal(self, texto):
        return re.search(rf"(^|[^\w./-]|refs/heads/){re.escape(self.principal)}($|[^\w./-])", texto) is not None

    # Merge -------------------------------------------------------------------

    def merge(self, agente, seletor, repo, cwd):
        if agente and agente not in self.podem_mesclar:
            return f"o agente '{agente}' não tem a permissão fazer-merge na ficha."
        base = self.resolver_base(seletor, repo, cwd)
        if base is None:
            return "não foi possível confirmar a branch de destino do PR; merge bloqueado por segurança."
        if base == self.principal:
            return f"merge na branch principal ({self.principal}) é só do dono do projeto."
        return None

    # Texto que não dá para ler como comando ----------------------------------

    def _suspeito(self, texto, contexto):
        """Varredura por palavras, para o que não dá para ler (interpretador, variável, entrada padrão)."""
        gh = re.search(r"\bgh\b", texto) is not None
        if gh and re.search(r"\bmerge\b|/merges?\b|auto-?merge", texto, re.I):
            return f"{contexto}, e ele parece fazer merge."
        if re.search(r"|".join(rf"\b{m}\b" for m in MUTACOES_SEMPRE), texto, re.I):
            return f"{contexto}, e ele parece mesclar ou mudar a principal pela API GraphQL."
        if re.search(r"\bgit\b", texto) and re.search(r"\bpush\b|send-pack", texto):
            return f"{contexto}, e ele parece enviar commits."
        if gh and re.search(r"--base\b|(^|\s)-B\b|remove-label|\blabel\b|\bapi\b|\bsync\b|\balias\b", texto):
            return f"{contexto}, e ele parece mudar a base de um PR, mexer em etiquetas ou chamar a API do GitHub."
        if HOST_API.search(texto) or re.search(r"graphql", texto, re.I):
            return f"{contexto}, e ele parece chamar a API do GitHub."
        if re.search(r"auth\s+token|credential\s+(fill|get)|hosts\.ya?ml|GH_TOKEN|GITHUB_TOKEN", texto):
            return f"{contexto}, e ele parece ler o token do GitHub."
        if re.search(r"risco|segurar", texto, re.I):
            return f"{contexto}, e ele cita uma etiqueta de risco."
        return None

    def _graphql(self, texto):
        for m in MUTACOES_SEMPRE:
            achado = re.search(rf"\b{m}\b", texto, re.I)
            if achado:
                return (f"a mutation GraphQL {achado.group(0)} mescla, mexe em refs, em etiquetas ou na proteção "
                        "da branch; bloqueada no gancho. Se o nome está só num texto (corpo de PR ou comentário), "
                        "passe o texto por arquivo (--body-file).")
        if re.search(r"\bupdatePullRequest\b", texto, re.I) and re.search(r"baseRefName", texto):
            return "trocar a base de um PR pela API GraphQL não é conferido pelo gancho; use gh pr edit."
        if re.search(r"\bcreateCommitOnBranch\b", texto, re.I) and (
                self._cita_principal(texto) or not re.search(r"branchName", texto)):
            return f"commit pela API GraphQL na branch principal ({self.principal}) não é permitido."
        return None

    # Bash --------------------------------------------------------------------

    def bash(self, comando, agente, cwd, nivel=0, forcar_opaco=False):
        if nivel > LIMITE_ANINHAMENTO:
            return "comando aninhado demais para conferir; bloqueado por segurança."
        texto = BRANCH_ATUAL.sub("HEAD", comando)
        if re.search(r"graphql", texto, re.I):
            motivo = self._graphql(texto)
            if motivo:
                return motivo
        if TOKEN_EM_VARIAVEL.search(texto):
            return "o token do GitHub não pode ser lido nem passado a outro programa; use o gh, que o gancho confere."
        for corpo in substituicoes(texto):
            motivo = self.bash(corpo, agente, cwd, nivel + 1, forcar_opaco)
            if motivo:
                return motivo
        try:
            comandos = tokenizar(texto)
        except ValueError:
            return self._suspeito(texto, "não foi possível ler o comando")
        for palavras in comandos:
            motivo = self._simples(palavras, agente, cwd, nivel, texto, forcar_opaco)
            if motivo:
                return motivo
        return None

    def _cabeca(self, t, i):
        """Índice do programa que o comando executa, depois de palavras-chave e prefixos."""
        while i < len(t):
            nome = os.path.basename(t[i])
            if t[i] in PALAVRAS_CHAVE:
                i += 1
                continue
            if nome in PREFIXOS:
                com_valor = PREFIXOS[nome]
                i += 1
                while i < len(t) and t[i].startswith("-") and t[i] != "-":
                    i += 2 if t[i] in com_valor else 1
                if nome == "timeout" and i < len(t):
                    i += 1
                while nome == "env" and i < len(t) and ATRIBUICAO.match(t[i]):
                    i += 1
                continue
            break
        return i

    def _simples(self, t, agente, cwd, nivel, texto, forcar_opaco=False):
        i = 0
        while i < len(t) and ATRIBUICAO.match(t[i]):
            valor = t[i].split("=", 1)[1]
            if re.search(r"\s", valor):
                motivo = self.bash(valor, agente, cwd, nivel + 1, forcar_opaco)
                if motivo:
                    return motivo
            i += 1
        if i >= len(t):
            return None
        cabeca = self._cabeca(t, i)
        if cabeca < len(t) and (t[cabeca].startswith("$") or "`" in t[cabeca]):
            motivo = self._suspeito(texto, "o programa vem de uma variável e não dá para ler")
            if motivo:
                return motivo
        anexa = False
        for k in range(i, len(t)):
            nome = os.path.basename(t[k])
            opaco = forcar_opaco or k != cabeca
            motivo = self._programa(nome, t[k], t[k + 1:], agente, cwd, nivel, texto, opaco, anexa)
            if motivo:
                return motivo
            if nome in ANEXAM:
                anexa = True
        for k, a in enumerate(t):
            if a in ("-c", "--command") and k + 1 < len(t) and k >= cabeca:
                motivo = self.bash(t[k + 1], agente, cwd, nivel + 1, forcar_opaco)
                if motivo:
                    return motivo
            if re.search(r"gh/hosts\.ya?ml$", a):
                return "o arquivo de credenciais do gh não pode ser lido; ele guarda o token do GitHub."
        return None

    def _programa(self, nome, caminho, args, agente, cwd, nivel, texto, opaco, anexa):
        if nome == "git":
            return self._git(args, cwd, opaco, anexa)
        if nome == "gh":
            return self._gh(args, agente, cwd, opaco, anexa)
        if nome in CASCAS:
            return self._casca(args, agente, cwd, nivel, texto, opaco)
        if nome == "eval":
            corpo = " ".join(args)
            if _so_variavel(corpo):
                return "o eval executa o conteúdo de uma variável, que não dá para ler; bloqueado por segurança."
            motivo = self.bash(corpo, agente, cwd, nivel + 1, opaco)
            if not motivo and ilegivel(corpo):
                motivo = self._suspeito(texto, "o eval executa um texto que não dá para ler")
            return motivo
        if nome in ("source", ".") and not opaco and args:
            return self._script(args[0], agente, cwd, nivel, texto)
        if nome == "alias":
            for a in args:
                if "=" in a:
                    motivo = self.bash(a.split("=", 1)[1], agente, cwd, nivel + 1, True)
                    if motivo:
                        return motivo
            return None
        if nome == "env":
            for k, a in enumerate(args):
                if a in ("-S", "--split-string") and k + 1 < len(args):
                    return self.bash(args[k + 1], agente, cwd, nivel + 1, opaco)
                if a.startswith("--split-string="):
                    return self.bash(a.split("=", 1)[1], agente, cwd, nivel + 1, opaco)
            return None
        if nome in INTERPRETADORES:
            le_entrada = not args or "-" in args
            if HOST_API.search(texto if le_entrada else " ".join(args)):
                return "chamada à API do GitHub por um interpretador não é conferida pelo gancho; use o gh."
            motivo = self._suspeito(" ".join(args), f"o código passado ao {nome} não dá para conferir")
            if not motivo and le_entrada:
                motivo = self._suspeito(texto, f"o {nome} lê o código da entrada padrão")
            return motivo
        if nome == "curl":
            return self._curl(args, texto)
        if nome == "wget":
            return self._wget(args, texto)
        if nome in CLIENTES_HTTP and HOST_API.search(texto):
            return f"chamada à API do GitHub pelo {nome} não é conferida pelo gancho; use o gh."
        if nome == "security" and any(re.search(r"github|^gh:", a) for a in args):
            return "o token do GitHub guardado nas chaves do sistema não pode ser lido."
        if "/" in caminho and not opaco:
            conteudo = self.ler_arquivo(os.path.join(cwd, caminho))
            if conteudo and re.match(r"#!\S*(/|env\s+)(ba|z|da|k)?sh\b", conteudo):
                return self._script(caminho, agente, cwd, nivel, texto)
        return None

    def _script(self, caminho, agente, cwd, nivel, texto):
        conteudo = self.ler_arquivo(os.path.join(cwd, os.path.expanduser(caminho)))
        if conteudo is not None:
            motivo = self.bash(conteudo, agente, cwd, nivel + 1)
            if motivo:
                return motivo
        if conteudo is None or texto.count(caminho) > 1:
            return self._suspeito(texto, f"o script {caminho} não dá para ler antes de rodar")
        return None

    def _casca(self, args, agente, cwd, nivel, texto, opaco):
        for k, a in enumerate(args):
            if re.match(r"^-[A-Za-z]*c[A-Za-z]*$", a) and not a.startswith("--"):
                if k + 1 < len(args):
                    if _so_variavel(args[k + 1]):
                        return "o shell executa o conteúdo de uma variável, que não dá para ler; bloqueado por segurança."
                    return self.bash(args[k + 1], agente, cwd, nivel + 1, opaco)
                return None
        if opaco:
            return None
        posicionais = [a for a in args if not a.startswith("-") and not a.startswith("+")]
        if posicionais:
            return self._script(posicionais[0], agente, cwd, nivel, texto)
        return self._suspeito(texto, "o shell lê os comandos da entrada padrão")

    # curl e wget ---------------------------------------------------------------

    def _decidir_http(self, programa, escreve, autoriza, alvos, texto):
        if not escreve:
            return None
        if HOST_API.search(texto):
            return f"escrita na API do GitHub pelo {programa} não é conferida pelo gancho; use o gh."
        if autoriza and not any(re.match(r"https?://", a) for a in alvos if not ilegivel(a)):
            return f"escrita autenticada pelo {programa} num endereço que não dá para ler; bloqueada por segurança."
        return None

    def _curl(self, args, texto):
        com_valor = {"-H", "--header", "-o", "--output", "-u", "--user", "-A", "--user-agent", "-e", "--referer",
                     "-b", "--cookie", "-c", "--cookie-jar", "-w", "--write-out", "-m", "--max-time", "--url",
                     "--connect-timeout", "-x", "--proxy", "--cacert", "-E", "--cert", "--key", "-r", "--range"}
        escreve, autoriza, alvos = False, False, []
        k = 0
        while k < len(args):
            a = args[k]
            prox = args[k + 1] if k + 1 < len(args) else ""
            if a in ("-X", "--request"):
                escreve = escreve or prox.upper() not in ("GET", "HEAD")
                k += 2
                continue
            if a.startswith("--request="):
                escreve = escreve or a.split("=", 1)[1].upper() not in ("GET", "HEAD")
            elif re.match(r"^--(data|data-raw|data-binary|data-urlencode|data-ascii|json|form|form-string|"
                          r"upload-file|config)(=|$)", a):
                escreve = True
            elif a.startswith("-") and not a.startswith("--") and len(a) > 1:
                # Opções curtas juntas (-sSXPUT, -sd @x): a primeira que leva valor fica com o resto ou o próximo.
                letras = a[1:]
                for pos, ch in enumerate(letras):
                    if ch not in CURL_CURTAS_COM_VALOR:
                        continue
                    v = letras[pos + 1:] or prox
                    if ch == "X":
                        escreve = escreve or v.upper() not in ("GET", "HEAD")
                    elif ch in "dFTK":
                        escreve = True
                    elif ch == "H" and re.search(r"^@|authorization|token|bearer", v, re.I):
                        autoriza = True
                    elif ch == "u":
                        autoriza = True
                    if not letras[pos + 1:]:
                        k += 1
                    break
            elif a in com_valor:
                if a in ("-H", "--header") and re.search(r"^@|authorization|token|bearer", prox, re.I):
                    autoriza = True
                if a in ("-u", "--user"):
                    autoriza = True
                if a == "--url":
                    alvos.append(prox)
                k += 2
                continue
            elif not a.startswith("-"):
                alvos.append(a)
            k += 1
        if any(a in ("-n", "--netrc", "--netrc-file", "--oauth2-bearer") or a.startswith("--netrc") for a in args):
            autoriza = True
        return self._decidir_http("curl", escreve, autoriza, alvos, texto)

    def _wget(self, args, texto):
        escreve = any(re.match(r"^--(method|post-data|post-file|body-data|body-file|execute)(=|$)", a) or a == "-e"
                      for a in args)
        autoriza = any(re.search(r"authorization|token|bearer|--password|--http-password", a, re.I) for a in args)
        alvos = [a for a in args if not a.startswith("-")]
        return self._decidir_http("wget", escreve, autoriza, alvos, texto)

    # git -----------------------------------------------------------------------

    def _git(self, args, cwd, opaco, anexa):
        pasta = cwd
        i = 0
        while i < len(args) and args[i].startswith("-"):
            if args[i] == "-C" and i + 1 < len(args):
                pasta = os.path.join(pasta, args[i + 1])
                i += 2
            elif args[i] == "-c" and i + 1 < len(args):
                if re.match(r"^(alias\.|push\.|remote\.[^=]*\.push|remote\.pushdefault|branch\.[^=]*\.push)",
                            args[i + 1], re.I):
                    return "configuração de alias ou de envio na linha de comando do git não é conferida pelo gancho."
                i += 2
            elif args[i] in ("--git-dir", "--work-tree", "--namespace", "--exec-path") and i + 1 < len(args):
                i += 2
            else:
                i += 1
        if i >= len(args):
            return "o git recebe o subcomando de fora (xargs) e não dá para conferir." if anexa else None
        sub, resto = args[i], args[i + 1:]
        if sub == "push":
            if opaco:
                return "envio (git push) de dentro de outro comando não dá para conferir; bloqueado por segurança."
            return self._push(resto, pasta)
        if sub == "send-pack":
            return "git send-pack não é conferido pelo gancho; use git push."
        if sub == "credential" and any(a in ("fill", "get") for a in resto):
            return "o token do GitHub não pode ser lido pelo git credential."
        if sub == "config":
            leitura = any(a in ("--get", "--get-all", "--get-regexp", "--list", "-l", "get", "list") for a in resto)
            chave = next((a for a in resto if not a.startswith("-") and a not in ("set", "unset", "add")), "")
            if not leitura and re.match(r"^(alias\.|push\.|remote\..*\.push$|remote\.pushdefault$|branch\..*\.push)",
                                        chave, re.I):
                return "mudar alias ou configuração de envio do git não é permitido; o gancho não confere o que ela faz."
            return None
        if sub not in GIT_COMUNS and not opaco and not sub.startswith("-"):
            expansao = self.resolver_alias_git(pasta, sub)
            if expansao and (expansao.startswith("!") or re.search(r"\bpush\b|send-pack", expansao)):
                return f"o alias do git '{sub}' executa um comando ou envia commits; o gancho não confere."
        return None

    def _push(self, args, pasta):
        com_valor = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
        posicionais = []
        i = 0
        while i < len(args):
            a = args[i]
            if a == "--":
                posicionais += args[i + 1:]
                break
            if a in ("--all", "--mirror", "--branches"):
                return "envio de todas as branches inclui a principal."
            if a in com_valor:
                i += 2
                continue
            if not a.startswith("-"):
                posicionais.append(a)
            i += 1
        if posicionais and ilegivel(posicionais[0]):
            return "o destino do envio vem de uma variável e não dá para conferir; bloqueado por segurança."
        refspecs = posicionais[1:]
        if not refspecs:
            atual = self.resolver_branch(pasta)
            if atual is None:
                return "não foi possível saber a branch atual; envio bloqueado por segurança."
            destino = self.resolver_push(pasta) or atual
            if self.principal in (atual, destino):
                return f"envio direto para a branch principal ({self.principal}) não é permitido."
            return None
        for r in refspecs:
            if ilegivel(r):
                return "o refspec do envio vem de uma variável e não dá para conferir; bloqueado por segurança."
            destino = r.lstrip("+")
            if ":" in destino:
                destino = destino.split(":", 1)[1]
                if not destino:
                    return "o refspec ':' envia todas as branches em comum, inclusive a principal."
            elif destino == "HEAD":
                destino = self.resolver_branch(pasta)
                if destino is None:
                    return "não foi possível saber a branch atual; envio bloqueado por segurança."
            if "*" in destino:
                return "refspec com curinga pode incluir a branch principal."
            if self._e_principal(destino):
                return f"envio direto para a branch principal ({self.principal}) não é permitido."
        return None

    # gh ------------------------------------------------------------------------

    def _gh(self, args, agente, cwd, opaco, anexa):
        repo = None
        posicionais = []
        j = 0
        while j < len(args):
            a = args[j]
            if a in ("-R", "--repo"):
                repo = args[j + 1] if j + 1 < len(args) else None
                j += 2
                continue
            if a.startswith("--repo="):
                repo = a.split("=", 1)[1]
            elif not a.startswith("-") and len(posicionais) < 2:
                posicionais.append(a)
            j += 1
        grupo = posicionais[0] if posicionais else None
        sub = posicionais[1] if len(posicionais) > 1 else None
        if "pr" in args and args[args.index("pr") + 1:args.index("pr") + 2] == ["merge"]:
            grupo, sub = "pr", "merge"
        if grupo is None:
            return "o gh recebe o comando de fora (xargs) e não dá para conferir." if anexa else None
        if grupo not in GRUPOS_GH:
            if opaco:
                return None
            return (f"'gh {grupo}' não é um comando conhecido do gh (alias ou extensão); "
                    "o gancho não confere o que ele faz.")
        if opaco and grupo in GH_SENSIVEIS:
            subs = GH_SENSIVEIS[grupo]
            if subs is None or sub in subs or (sub is None and anexa):
                return (f"'gh {grupo}{' ' + sub if sub else ''}' de dentro de outro comando (xargs, find -exec, "
                        "eval de variável) não dá para conferir; bloqueado por segurança.")
        resto = args[args.index(sub) + 1:] if sub in args else []
        if grupo == "pr" and sub == "merge":
            return self._pr_merge(args, agente, cwd)
        if grupo in ("pr", "issue") and sub == "edit":
            return self._edit(resto, grupo)
        if grupo == "label" and sub in ("delete", "edit"):
            nome = next((a for a in resto if not a.startswith("-")), None)
            if ilegivel(nome) or de_risco(nome):
                return f"apagar ou editar a etiqueta '{nome}' não é permitido: etiqueta de risco é só do dono."
            return None
        if grupo == "auth" and (sub == "token" or (sub == "status" and any(
                a in ("-t", "--show-token") for a in args))):
            return "o token do GitHub não pode sair do gh; o gancho só confere o que passa pelo gh."
        if grupo == "alias" and sub in ("set", "import"):
            return "criar alias do gh não é permitido: o gancho não confere o que o alias executa."
        if grupo == "repo" and sub == "sync":
            return self._repo_sync(resto)
        if grupo == "api":
            return self._api(args[args.index("api") + 1:], cwd)
        return None

    def _pr_merge(self, args, agente, cwd):
        i = args.index("pr")
        com_valor = {"-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--subject", "-A", "--author-email",
                     "--match-head-commit"}
        seletor = None
        repo = None
        resto = args[:i] + args[i + 2:]
        j = 0
        while j < len(resto):
            a = resto[j]
            if a in ("-R", "--repo") and j + 1 < len(resto):
                repo = resto[j + 1]
                j += 2
                continue
            if a.startswith("--repo="):
                repo = a.split("=", 1)[1]
            elif a in com_valor:
                j += 2
                continue
            elif not a.startswith("-") and seletor is None:
                seletor = a
            j += 1
        return self.merge(agente, seletor, repo, cwd)

    def _edit(self, args, grupo):
        base = None
        remover = []
        j = 0
        while j < len(args):
            a = args[j]
            prox = args[j + 1] if j + 1 < len(args) else None
            if a in ("--base", "-B"):
                base = prox if prox is not None else "$"
                j += 2
                continue
            if a.startswith("--base="):
                base = a.split("=", 1)[1]
            elif a.startswith("-B") and len(a) > 2:
                base = a[2:]
            elif a == "--remove-label":
                remover += (prox or "$").split(",")
                j += 2
                continue
            elif a.startswith("--remove-label="):
                remover += a.split("=", 1)[1].split(",")
            j += 1
        if grupo == "pr" and base is not None:
            if ilegivel(base):
                return "a nova base do PR vem de uma variável e não dá para conferir; bloqueado por segurança."
            if self._e_principal(base):
                return (f"trocar a base de um PR para a branch principal ({self.principal}) não é permitido; "
                        "o PR final é aberto pelo orquestrador com gh pr create.")
        for e in remover:
            if ilegivel(e):
                return "a etiqueta removida vem de uma variável e não dá para conferir; bloqueado por segurança."
            if de_risco(e):
                return f"remover a etiqueta '{e.strip()}' não é permitido: etiqueta de risco é só do dono."
        return None

    def _repo_sync(self, args):
        destino = next((a for a in args if not a.startswith("-")), None)
        if destino is None:
            return None  # sincroniza só a cópia local
        branch = None
        for k, a in enumerate(args):
            if a in ("-b", "--branch") and k + 1 < len(args):
                branch = args[k + 1]
            elif a.startswith("--branch="):
                branch = a.split("=", 1)[1]
        if destino == branch:
            destino = None
        if branch is None or ilegivel(branch) or self._e_principal(branch):
            return "gh repo sync num repositório remoto escreve na branch principal; não é permitido."
        return None

    def _api(self, args, cwd):
        metodo = None
        campos = {}
        entrada = False
        endpoint = None
        valor = {"-H", "--header", "-q", "--jq", "-t", "--template", "--hostname", "--cache", "-p", "--preview"}
        j = 0
        while j < len(args):
            a = args[j]
            prox = args[j + 1] if j + 1 < len(args) else ""
            par = None
            arquivo = False
            if a in ("-X", "--method"):
                metodo = prox
                j += 2
                continue
            if a.startswith("--method="):
                metodo = a.split("=", 1)[1]
            elif a.startswith("-X") and len(a) > 2:
                metodo = a[2:]
            elif a in ("-f", "--raw-field", "-F", "--field"):
                par, arquivo = prox, a in ("-F", "--field")
                j += 1
            elif re.match(r"^--(raw-field|field)=", a):
                par, arquivo = a.split("=", 1)[1], a.startswith("--field=")
            elif re.match(r"^-[fF].", a):
                par, arquivo = a[2:], a[1] == "F"
            elif a == "--input":
                entrada = True
                j += 2
                continue
            elif a.startswith("--input="):
                entrada = True
            elif a in valor:
                j += 2
                continue
            elif not a.startswith("-") and endpoint is None:
                endpoint = a
            if par is not None:
                k, _, v = par.partition("=")
                if arquivo and v.startswith("@"):
                    v = None
                campos.setdefault(k.lower(), []).append(v)
            j += 1
        if endpoint is None:
            return None
        e = re.sub(r"^https?://[^/]+/(api/v3/)?", "", endpoint).split("?", 1)[0].lstrip("/")
        if e == "graphql" or e.endswith("/graphql"):
            consulta = campos.get("query", [""])[-1]
            if entrada or any(v is None for vs in campos.values() for v in vs) or (
                    consulta is not None and ("$(" in consulta or "`" in consulta or _so_variavel(consulta))):
                return "consulta GraphQL lida de arquivo ou da entrada padrão não dá para conferir; passe com -f query=..."
            return None
        if "/merge" in e or e.startswith("merge"):
            return "merge pela API do GitHub não tem a branch de destino conferida; use gh pr merge."
        metodo = (metodo or ("POST" if campos or entrada else "GET")).upper()
        if metodo in ("GET", "HEAD"):
            return None
        if "{branch}" in e:
            atual = self.resolver_branch(cwd)
            if atual is None:
                return "não foi possível saber a branch atual para o {branch} da API; bloqueado por segurança."
            e = e.replace("{branch}", atual)
        if ilegivel(e) or not e:
            return "o endereço da API vem de uma variável e não dá para conferir uma escrita; bloqueado por segurança."
        e = unquote(e)

        def campo(nome):
            vs = campos.get(nome)
            return vs[-1] if vs else None

        if re.search(r"(^|/)contents(/|$)", e):
            branch = campo("branch")
            if entrada or ilegivel(branch) or self._e_principal(branch):
                return (f"escrita de arquivo pela API sem uma branch que não seja a principal ({self.principal}) "
                        "não é permitida; passe -f branch=<branch da tarefa>.")
            return None
        m = re.search(r"(^|/)git/refs(/(.*))?$", e)
        if m:
            ref = m.group(3) or campo("ref")
            if entrada or ilegivel(ref) or self._e_principal(ref):
                return f"mudar a ref da branch principal ({self.principal}) pela API não é permitido."
            return None
        m = re.search(r"(^|/)branches/([^/]+)(/|$)", e)
        if m:
            if self._e_principal(m.group(2)):
                return f"mudar a branch principal ({self.principal}) ou a proteção dela pela API não é permitido."
            return None
        if re.search(r"(^|/)rulesets(/|$)", e):
            return "mudar as regras do repositório (rulesets) pela API não é permitido."
        m = re.search(r"(^|/)issues/[^/]+/labels(/(.+))?$", e)
        if m:
            nome = m.group(3)
            if metodo == "POST":
                return None
            if metodo == "DELETE" and nome and not de_risco(nome):
                return None
            return "remover ou substituir etiquetas pela API pode tirar uma etiqueta de risco, que é só do dono."
        m = re.search(r"(^|/)labels/(.+)$", e)
        if m and not re.search(r"(^|/)issues/", e):
            if de_risco(m.group(2)):
                return f"apagar ou editar a etiqueta '{m.group(2)}' não é permitido: etiqueta de risco é só do dono."
            return None
        if re.search(r"(^|/)issues/[^/]+$", e):
            if entrada or any(k.startswith("labels") for k in campos):
                return "substituir as etiquetas de uma issue pela API pode tirar uma etiqueta de risco, que é só do dono."
            return None
        if re.search(r"(^|/)pulls/[^/]+$", e):
            base = campo("base")
            if entrada or ("base" in campos and (ilegivel(base) or self._e_principal(base))):
                return f"trocar a base de um PR para a branch principal ({self.principal}) não é permitido."
            return None
        return None

    # MCP -----------------------------------------------------------------------

    def mcp(self, ferramenta, entrada, agente, cwd):
        partes = ferramenta.split("__")
        if len(partes) < 3:
            return None
        servidor, nome = partes[1], "__".join(partes[2:])
        dono, repo = entrada.get("owner"), entrada.get("repo")
        repo_completo = f"{dono}/{repo}" if dono and repo else None
        if nome == "merge_pull_request":
            numero = entrada.get("pullNumber")
            return self.merge(agente, str(numero) if numero is not None else None, repo_completo, cwd)
        if "merge" in nome and "github" in servidor.lower():
            return f"a ferramenta {nome} faz merge sem a branch de destino conferida; bloqueada por segurança."
        if nome == "update_pull_request" and "base" in entrada:
            base = entrada.get("base")
            if not isinstance(base, str) or ilegivel(base) or self._e_principal(base):
                return f"trocar a base de um PR para a branch principal ({self.principal}) não é permitido."
            return None
        if nome in ("create_or_update_file", "push_files", "delete_file"):
            branch = entrada.get("branch")
            if not isinstance(branch, str) or not branch or self._e_principal(branch):
                return (f"escrita de arquivo pela ferramenta {nome} na branch principal ({self.principal}) "
                        "ou sem branch não é permitida.")
            return None
        if nome in ("issue_write", "update_issue") and "labels" in entrada \
                and str(entrada.get("method", "update")).lower() != "create":
            novas = entrada.get("labels")
            if not isinstance(novas, list):
                return "as etiquetas novas não dão para ler; bloqueado por segurança."
            numero = entrada.get("issue_number", entrada.get("issueNumber"))
            atuais = self.resolver_etiquetas(numero, repo_completo, cwd)
            if atuais is None:
                return "não foi possível ler as etiquetas atuais da issue; bloqueado por segurança."
            tiradas = [e for e in atuais if de_risco(e) and e not in novas]
            if tiradas:
                return f"remover a etiqueta '{tiradas[0]}' não é permitido: etiqueta de risco é só do dono."
            return None
        if "label" in nome:
            metodo = str(entrada.get("method") or entrada.get("action") or "").lower()
            remove = any(p in nome for p in ("remove", "delete", "update", "edit")) or \
                metodo in ("remove", "delete", "update", "edit")
            if not remove:
                return None
            nomes = []
            for chave in ("name", "label", "labels", "label_name", "labelName"):
                v = entrada.get(chave)
                nomes += v if isinstance(v, list) else ([v] if v is not None else [])
            if not nomes or any(not isinstance(n, str) or de_risco(n) for n in nomes):
                return "remover, apagar ou editar etiqueta de risco não é permitido: ela é só do dono."
        return None

    # Evento ------------------------------------------------------------------

    def avaliar(self, evento):
        ferramenta = evento.get("tool_name", "")
        entrada = evento.get("tool_input") or {}
        agente = evento.get("agent_type")
        cwd = evento.get("cwd") or os.getcwd()
        if ferramenta == "Bash":
            return self.bash(entrada.get("command", ""), agente, cwd)
        if ferramenta.startswith("mcp__"):
            return self.mcp(ferramenta, entrada, agente, cwd)
        return None


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--branch-principal", required=True)
    p.add_argument("--podem-mesclar", default="")
    args = p.parse_args(argv)
    podem = [a for a in args.podem_mesclar.split(",") if a]
    texto = sys.stdin.read()
    try:
        evento = json.loads(texto)
        motivo = Avaliador(args.branch_principal, podem).avaliar(evento)
    except Exception as erro:  # na dúvida, bloqueia o que parece merge, envio ou etiqueta de risco
        if re.search(r"merge|push|label|base|contents|refs|graphql|api\.github|token|risco|segurar", texto, re.I):
            motivo = f"erro no gancho ({erro.__class__.__name__}); bloqueado por segurança."
        else:
            return 0
    if motivo:
        print(f"Bloqueado pelo agent-core: {motivo}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
