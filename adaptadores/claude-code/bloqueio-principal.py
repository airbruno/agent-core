#!/usr/bin/env python3
"""Gancho PreToolUse gerado pelo agent-core (adaptador do Claude Code).

Bloqueia, em qualquer sessão ou subagente do projeto:
- o merge de PR cuja branch de destino é a principal;
- o merge feito por um agente que não tem a permissão fazer-merge na ficha;
- o envio direto (git push e afins) para a branch principal;
- o merge e a escrita na principal pela API do GitHub (REST e GraphQL), pelo
  gh, pelo curl, por um interpretador ou pelas ferramentas MCP;
- a troca da base de um PR para a principal;
- a remoção ou a edição das etiquetas que seguram o merge (nome com "risco", "segurar" ou "sensivel");
- o token do GitHub nas mãos de outro programa (gh auth token e afins);
- a gravação do próprio gancho, do .claude/settings*.json, do .git do projeto e dos perfis do shell;
- todo gh pr merge sem -R <dono>/<repo>.

Libera uma coisa só: o merge automático do PR final, na forma exata
`gh pr merge <n> -R <dono>/<repo> --squash --match-head-commit <sha>`, quando o topicos.py dá
todos os gates verdes com os dados lidos da API do GitHub e o config.md da
principal no remoto (seção "Merge automático" do contrato). Qualquer falha ao
ler nega. Fora isso, só restringe. Na dúvida (comando que não dá para
ler e parece merge, escrita na principal ou mexida em etiqueta que segura o merge),
bloqueia. Protege contra erro e contra os caminhos óbvios; não é uma fronteira
de segurança contra um agente determinado: a proteção de branch no GitHub
continua sendo a barreira definitiva.

Uso (no settings.json do projeto):
  python3 bloqueio-principal.py --branch-principal main --podem-mesclar orquestrador \
      --podem-mesclar-pr-final orquestrador
Lê o evento do Claude Code na entrada padrão. Sai com 2 e o motivo na saída de
erro para bloquear; sai com 0 para deixar passar.
"""

import argparse
import base64
import fnmatch
import importlib.util
import json
import os
import posixpath
import re
import subprocess
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, unquote

FERRAMENTA_MERGE_MCP = "mcp__github__merge_pull_request"
# Teto do comando do Bash, conferido antes de qualquer leitura. Um comando real (inclusive o corpo de um
# PR num heredoc) fica bem abaixo de 50 KB; o leitor é linear e confere 200 KB em bem menos de 1 s.
# Acima disso, o texto vai por arquivo (Write e depois --body-file).
TETO_COMANDO = 200 * 1024
# Teto de trabalho por evento (palavras e caracteres conferidos), contra entrada patológica.
TETO_TRABALHO = 3_000_000
# Chamadas ao gh e ao git por decisão, e prazo total delas. O settings.json gerado dá 30 s ao gancho; o
# prazo de 15 s (cada chamada com no máximo 6 s) deixa folga para a leitura e a partida do Python.
LIMITE_PROCESSOS = 8
PRAZO_TOTAL = 15.0
TEMPO_PROCESSO = 6.0
# O caminho que libera o merge automático lê muito mais da API (arquivos, árvores, comentários, checks), com
# orçamento próprio, sempre abaixo do timeout que o settings.json gerado dá ao gancho (90 s): estourar nega.
LIMITE_PROCESSOS_LIBERACAO = 24
PRAZO_LIBERACAO = 60.0
TEMPO_PROCESSO_LIBERACAO = 20.0
TETO_SAIDA_API = 32 * 1024 * 1024
# A única forma que o gancho libera: o PR pelo número e o merge travado no sha avaliado.
# A única forma liberada, com o repositório explícito: com -R o gh não lê remotos, GIT_* nem GH_REPO.
FORMA_MERGE_AUTOMATICO = re.compile(
    r"gh pr merge ([1-9][0-9]{0,9}) -R ([A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*) --squash --match-head-commit ([0-9a-f]{40})")
SEGUE = object()  # o comando não é o merge do PR final na principal: segue a conferência de sempre
_PRAZO = [None]  # instante (time.monotonic) em que vence o prazo da decisão em curso
LIMITE_ANINHAMENTO = 8
LIMITE_ARQUIVO = 256 * 1024
MARCA = "\x00"  # antes de toda expansão do shell ($X, $(...), crase, curinga, chaves) dentro de uma palavra

CASCAS = {"bash", "sh", "zsh", "dash", "ksh", "fish"}
INTERPRETADORES = {
    "python", "python2", "python3", "node", "nodejs", "deno", "bun", "ruby", "perl", "php", "lua",
    "pwsh", "powershell", "osascript", "julia", "tclsh", "wish", "expect",
}
CURL_CURTAS_COM_VALOR = set("AbcCdDeEFHKmoPQrtTuUwxXyYz")
CLIENTES_HTTP = {"http", "https", "xh", "xhs", "httpie", "nc", "ncat", "socat", "openssl", "telnet", "aria2c"}
# Programas que gravam arquivos: conferidos contra o gancho, o settings.json e o .git do projeto.
GRAVAM_TODOS = {"tee", "rm", "unlink", "shred", "truncate", "chmod", "chown", "mv", "touch"}
GRAVAM_DESTINO = {"cp", "install", "ln", "rsync", "scp"}
# Programas que executam outro comando, passado em palavras soltas ou numa palavra só.
EXECUTORES = {"xargs", "parallel", "find", "watch", "tmux", "screen", "ssh", "su", "runuser", "script",
              "flock", "trap", "strace", "ltrace", "entr", "chronic", "ionice", "taskset", "npx", "npm", "pnpm",
              "yarn", "bunx", "busybox"}
# Executores que acrescentam argumentos vindos da entrada padrão ao comando que executam.
ANEXAM = {"xargs", "parallel"}
PALAVRAS_CHAVE = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "time", "function",
                  "case", "in", "esac", "select", "coproc", "fi", "done"}
# Prefixos que executam o comando seguinte; o valor é o conjunto de opções que levam valor.
PREFIXOS = {
    "env": {"-u", "--unset", "-C", "--chdir", "-S", "--split-string"},
    "command": set(), "builtin": set(), "exec": {"-a"}, "nohup": set(), "time": set(), "setsid": set(),
    "sudo": {"-u", "-g", "-C", "-h", "-p", "-r", "-t", "-U", "-D"}, "doas": {"-u", "-C"},
    "nice": {"-n"}, "timeout": {"-s", "-k", "--signal", "--kill-after"}, "stdbuf": {"-i", "-o", "-e"},
    "caffeinate": {"-t", "-w"}, "unbuffer": set(),
}
GRUPOS_GH = {
    "agent-task", "alias", "api", "attestation", "auth", "browse", "cache", "co", "codespace", "completion",
    "config", "copilot", "extension", "gist", "gpg-key", "help", "issue", "label", "org", "pr", "preview",
    "project", "release", "repo", "ruleset", "run", "search", "secret", "ssh-key", "status", "variable",
    "version", "workflow", "accessibility",
}
# Arquivos de perfil do shell, na pasta pessoal: protegidos como o .gitconfig (sem diferenciar maiúsculas, como
# no macOS). A pasta do fish (~/.config/fish) e os perfis do sistema em /etc também.
PERFIS_DO_SHELL = (".bashrc", ".bash_profile", ".bash_login", ".bash_aliases", ".profile", ".zshenv", ".zshrc",
                   ".zprofile", ".zlogin", ".pam_environment")
PERFIS_DO_SISTEMA = ("profile", "bash.bashrc", "environment", "zsh*")  # em /etc; pastas: /etc/profile.d, /etc/zsh
PASTAS_DE_PERFIL_DO_SISTEMA = ("/etc/profile.d", "/etc/zsh")
# Variáveis que mudam o repositório em que o git (e o gh, que o lê) age.
VARIAVEIS_DO_REPOSITORIO = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")
# Variáveis que fazem o shell rodar código que o gancho não lê.
VARIAVEIS_QUE_RODAM_CODIGO = ("BASH_ENV", "PROMPT_COMMAND", "ZDOTDIR", "LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT")
# Subcomandos do gh que só leem: com GIT_DIR, GIT_WORK_TREE ou GIT_COMMON_DIR e sem -R, só eles passam (None: o
# grupo inteiro).
LEITURAS_GH = {
    "pr": {"view", "list", "status", "diff", "checks"}, "issue": {"view", "list", "status"}, "repo": {"view", "list"},
    "run": {"view", "list", "watch"}, "workflow": {"view", "list"}, "release": {"view", "list"}, "label": {"list"},
    "auth": {"status"}, "search": None, "status": None, "help": None, "version": None,
}
# Subcomandos do gh que, com argumentos vindos de fora (xargs, find -exec), não dão para conferir.
GH_SENSIVEIS = {
    "pr": {"merge", "edit"}, "issue": {"edit"}, "label": {"delete", "edit"}, "repo": {"sync", "edit"},
    "auth": {"token", "status", "git-credential"}, "alias": {"set", "import"}, "api": None,
}
GIT_COMUNS = {
    "add", "am", "apply", "archive", "bisect", "blame", "branch", "bundle", "cat-file", "checkout", "cherry",
    "cherry-pick", "clean", "clone", "commit", "describe", "diff", "difftool", "fetch", "for-each-ref",
    "format-patch", "fsck", "gc", "grep", "help", "init", "log", "ls-files", "ls-remote", "ls-tree",
    "merge", "merge-base", "mv", "notes", "pull", "range-diff", "rebase", "reflog", "remote", "reset",
    "restore", "rev-list", "rev-parse", "revert", "rm", "shortlog", "show", "show-ref", "sparse-checkout",
    "stash", "status", "submodule", "switch", "symbolic-ref", "tag", "update-index", "version", "worktree",
    "push", "config", "send-pack", "subtree", "credential",
}
# Chaves de configuração do git que mudam o que um comando faz ou para onde ele envia.
# Chaves de configuração do git cujo valor é um comando que o git executa: o valor é conferido como comando.
GIT_CHAVES_EXECUTAM = re.compile(
    r"^(core\.(fsmonitor|sshcommand|pager|editor|askpass|gitproxy|alternaterefscommand)|sequence\.editor|"
    r"credential\.|diff\.|filter\.|merge\.|gpg\.|pager\.|difftool\.|mergetool\.|interactive\.|uploadpack\.|"
    r"receive\.|ssh\.|protocol\.|web\.browser|browser\.|man\.|instaweb\.|remote\..*\.(uploadpack|receivepack)$)", re.I)
# Variáveis de ambiente cujo valor o git (ou o programa chamado) executa como comando.
VARIAVEIS_EXECUTAM = {"GIT_SSH", "GIT_SSH_COMMAND", "GIT_EDITOR", "GIT_SEQUENCE_EDITOR", "GIT_PAGER",
                      "GIT_EXTERNAL_DIFF", "GIT_ASKPASS", "SSH_ASKPASS", "GIT_PROXY_COMMAND", "EDITOR", "VISUAL",
                      "PAGER", "GH_EDITOR", "GH_PAGER", "GH_BROWSER", "BROWSER"}
GIT_CHAVES_PERIGOSAS = re.compile(
    r"^(alias\.|push\.|remote\..*\.push$|remote\.pushdefault$|branch\..*\.push|include\.|includeif\.|"
    r"core\.hookspath$|remote\..*\.(url|pushurl|gh-resolved)$)", re.I)
# Mutations do GraphQL que mesclam, mexem em refs, em etiquetas ou na proteção da branch.
MUTACOES_SEMPRE = (
    r"mergePullRequest", r"enablePullRequestAutoMerge", r"enqueuePullRequest", r"mergeBranch",
    r"updateRefs?", r"deleteRef", r"removeLabelsFromLabelable", r"clearLabelsFromLabelable",
    r"deleteLabel", r"updateLabel", r"(?:create|update|delete)BranchProtectionRule",
    r"(?:create|update|delete)RepositoryRuleset", r"updateIssueComment", r"deleteIssueComment",
)
RE_MUTACOES = re.compile(r"|".join(rf"\b{m}\b" for m in MUTACOES_SEMPRE), re.I)
HOST_API = re.compile(r"api\.github\.com|uploads\.github\.com|/api/v3\b|/api/graphql", re.I)
TOKEN_EM_VARIAVEL = re.compile(r"\$\{?(GH_TOKEN|GITHUB_TOKEN|GH_ENTERPRISE_TOKEN|GITHUB_ENTERPRISE_TOKEN)\b")
ARQUIVO_DO_GH = re.compile(r"(^|/)gh/(hosts|[^/]*\.ya?ml$|[^/]*[*?\[])")
ATRIBUICAO = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\[[^\]]*\])?\+?=")
BRANCH_ATUAL = re.compile(
    r"\s*git\s+(?:branch\s+--show-current|rev-parse\s+--abbrev-ref\s+HEAD|symbolic-ref\s+--short\s+HEAD)\s*")
# Palavras de escrita, inteiras: "sync" em scripts/sync.py ou "EDIT" em $EDITOR não contam.
ESCRITA = re.compile(r"(?<![\w./-])(merge|push|delete|label|api|edit|sync|graphql|send-pack|subtree|credential|"
                     r"token)(?![\w./-])")
ORDINARIO = re.compile(r"[^\s'\"\\$`#<>;&|()*?\[{]+")
ORDINARIO_DUPLO = re.compile(r"[^\"\\$`]+")
REDIRECAO = re.compile(r"<<<|<<-|<<|<>|<&|>&|>>|>\||<|>")
ESCRITA_REDIRECAO = {">", ">>", ">|", "<>", "&>", "&>>"}


class ErroLeitura(ValueError):
    pass


class Excesso(Exception):
    pass


def _rodar(cmd, cwd):
    try:
        limite = TEMPO_PROCESSO
        if _PRAZO[0] is not None:
            limite = min(limite, max(0.1, _PRAZO[0] - time.monotonic()))
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=limite)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.strip() or None


def base_do_pr(seletor, repo, cwd):
    """Branch de destino do PR, pelo gh. None se não for possível saber."""
    if not seletor or seletor.startswith("-"):
        return None
    cmd = ["gh", "pr", "view"]
    if repo:
        cmd += ["-R", repo]
    cmd += ["--json", "baseRefName", "-q", ".baseRefName", "--", seletor]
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
    if numero is None or not re.fullmatch(r"\d+", str(numero)):
        return None
    base = ["gh", "issue", "view"] + (["-R", repo] if repo else [])
    saida = _rodar(base + ["--json", "labels", "-q", ".labels[].name", "--", str(numero)], cwd)
    if saida is None:
        # Sem etiqueta nenhuma a saída é vazia; confere que a issue existe.
        return [] if _rodar(base + ["--json", "number", "-q", ".number", "--", str(numero)], cwd) else None
    return saida.splitlines()


def api_do_github(endpoint, paginar, cwd):
    """Saída de `gh api` (só leitura, GET), paginada inteira com --paginate. None se falhar ou passar do teto."""
    cmd = ["gh", "api", "-X", "GET"] + (["--paginate"] if paginar else []) + ["--", endpoint]
    try:
        limite = TEMPO_PROCESSO_LIBERACAO
        if _PRAZO[0] is not None:
            limite = min(limite, max(0.1, _PRAZO[0] - time.monotonic()))
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=limite)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if r.returncode != 0 or len(r.stdout) > TETO_SAIDA_API:
        return None
    return r.stdout


def _rodar_com_codigo(cmd, cwd):
    """(código de saída, saída) de um comando, ou None se ele não rodou."""
    try:
        limite = TEMPO_PROCESSO
        if _PRAZO[0] is not None:
            limite = min(limite, max(0.1, _PRAZO[0] - time.monotonic()))
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=limite)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return r.returncode, r.stdout


def repositorio_da_pasta(cwd, rodar=None, ambiente=None):
    """dono/nome do repositório em que o `gh pr merge` da pasta age, pela mesma resolução do gh
    (`gh api repos/{owner}/{repo}`, REST). None (e o caminho que libera não roda) quando a resolução pode divergir:
    GH_REPO, GH_HOST, GIT_DIR ou GIT_WORK_TREE no ambiente, mais de um remoto do github.com, ou gh-resolved que
    aponta para outro lugar."""
    rodar = rodar or _rodar_com_codigo
    ambiente = os.environ if ambiente is None else ambiente
    if any(ambiente.get(v) for v in ("GH_REPO", "GH_HOST") + VARIAVEIS_DO_REPOSITORIO):
        return None
    remotos = rodar(["git", "-C", cwd, "remote", "-v"], cwd)
    if remotos is None or remotos[0] != 0:
        return None
    do_github = {}
    for linha in remotos[1].splitlines():
        partes = linha.split()
        if len(partes) >= 2 and re.search(r"github\.com[:/]", partes[1]):
            # O checkout do GitHub Actions grava o token no endereço (https://x-access-token:<token>@github.com/...):
            # a parte antes do @ é só credencial, e o host continua sendo o github.com.
            m = re.fullmatch(r"(?:https://(?:[^@/\s]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)"
                             r"([\w.-]+/[\w.-]+?)(?:\.git)?/?", partes[1])
            do_github.setdefault(partes[0], set()).add(m.group(1).lower() if m else None)
    if len(do_github) != 1:
        return None
    (enderecos,) = do_github.values()
    if len(enderecos) != 1 or None in enderecos:
        return None
    resolvido = rodar(["git", "-C", cwd, "config", "--get-regexp", r"^remote\..*\.gh-resolved$"], cwd)
    if resolvido is None or resolvido[0] not in (0, 1):  # 1: nenhuma chave
        return None
    valores = [l.split(None, 1)[1].strip() if len(l.split(None, 1)) == 2 else "" for l in resolvido[1].splitlines()]
    saida = rodar(["gh", "api", "repos/{owner}/{repo}", "--jq", ".full_name"], cwd)
    if saida is None or saida[0] != 0:
        return None
    repo = saida[1].strip()
    if (not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or repo.lower() not in enderecos
            or any(v not in ("base", repo) for v in valores)):
        return None
    return repo


def alias_do_git(pasta, nome):
    return _rodar(["git", "-C", pasta, "config", "--get", f"alias.{nome}"], pasta)


def ler_arquivo(caminho):
    try:
        with open(caminho, "rb") as f:
            dados = f.read(LIMITE_ARQUIVO + 1)
    except (OSError, ValueError):
        return None
    if len(dados) > LIMITE_ARQUIVO:
        return None
    return dados.decode("utf-8", errors="replace")


def _ansi_c(texto):
    """Decodifica o conteúdo de $'...' (\\x67, \\147, \\u...). Código inválido vira U+FFFD."""
    def troca(m):
        s = m.group(0)
        try:
            if s[1] in "xXuU":
                return chr(int(s[2:], 16))
            if s[1].isdigit():
                return chr(int(s[1:], 8))
        except (ValueError, OverflowError):
            return "\ufffd"
        return {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b",
                "f": "\f", "v": "\v"}.get(s[1], s[1])
    return re.sub(r"\\(?:[xX][0-9a-fA-F]{1,2}|[uU][0-9a-fA-F]{1,8}|[0-7]{1,3}|.)", troca, texto, flags=re.S)


def _home_como_til(caminho):
    """$HOME/... e ${HOME}/... como ~/..."""
    return re.sub(r"^(\$HOME|\$\{HOME\})(?=/|$)", "~", caminho)


def _nome_de_programa(caminho):
    """Arquivo chamado gh, git, gh-<x> ou git-<x> (sem extensão), em qualquer pasta: numa pasta do PATH, ele
    rodaria no lugar do programa conferido (ou como subcomando ou extensão). Sem diferenciar maiúsculas."""
    nome = os.path.basename(os.path.normpath(caminho)).lower()
    return nome in ("gh", "git") or re.fullmatch(r"(gh|git)-[^.]+", nome) is not None


def _perfil_do_shell(q, casa):
    """Perfis do shell: rodam em todo shell novo (export GIT_DIR, alias gh). Sem diferenciar maiúsculas; curinga
    que casa com um deles conta."""
    pasta, nome = os.path.dirname(q).lower(), os.path.basename(q).lower()
    casa = casa.lower()
    if pasta == casa and any(fnmatch.fnmatchcase(perfil, nome) for perfil in PERFIS_DO_SHELL):
        return True
    fish = os.path.join(casa, ".config", "fish")
    if q.lower() == fish or q.lower().startswith(fish + os.sep) or (
            pasta == os.path.join(casa, ".config") and fnmatch.fnmatchcase("fish", nome)):
        return True
    if pasta == "/etc" and any(fnmatch.fnmatchcase(perfil, nome) or fnmatch.fnmatchcase(nome, perfil)
                               for perfil in PERFIS_DO_SISTEMA):
        return True
    return any(q.lower() == d or q.lower().startswith(d + os.sep) for d in PASTAS_DE_PERFIL_DO_SISTEMA)


def _pasta_do_env(prefixo):
    """A pasta de um `env -C <pasta>`/`--chdir` nas palavras antes do programa, ou None."""
    pasta = None
    no_env = False
    for k, w in enumerate(prefixo):
        nome = os.path.basename(w)
        if nome in PREFIXOS:
            no_env = nome == "env"
            continue
        if not no_env:
            continue
        if w in ("-C", "--chdir") and k + 1 < len(prefixo):
            pasta = prefixo[k + 1]
        elif w.startswith("--chdir="):
            pasta = w.split("=", 1)[1]
        elif w.startswith("-C") and len(w) > 2:
            pasta = w[2:]
    return pasta


def limpar(palavra):
    return palavra.replace(MARCA, "")


def ilegivel(valor):
    return valor is None or MARCA in valor


def _so_expansao(texto):
    """True se o texto é uma expansão só ($X, "$X", $(...)): o conteúdo não dá para ler."""
    return re.fullmatch(r"\s*" + MARCA + r"\S*\s*", texto) is not None


def de_risco(etiqueta):
    """Etiqueta que segura o merge automático e só o dono tira: nome com "risco", "segurar" ou "sensivel"."""
    e = etiqueta.lower()
    return "risco" in e or "segurar" in e or "sensivel" in e or "sensível" in e


def _sem_prefixo_de_ref(nome):
    nome = nome.lstrip("+").rstrip("/")
    nome = re.sub(r"/+", "/", nome)
    for p in ("refs/heads/", "heads/"):
        if nome.startswith(p):
            return nome[len(p):]
    return nome


# Leitor do shell ------------------------------------------------------------------


class Comando:
    __slots__ = ("palavras", "redirecoes", "heredocs", "herestrings", "profundidade", "pipeline", "subst")

    def __init__(self, profundidade, subst):
        self.palavras = []
        self.redirecoes = []
        self.heredocs = []  # (texto, literal)
        self.herestrings = []
        self.profundidade = profundidade
        self.pipeline = False
        self.subst = subst


class Leitor:
    """Lê o texto como o bash, numa passada só (custo linear).

    Devolve a lista plana de comandos simples, na ordem em que rodam (os de uma
    substituição vêm antes do comando que a contém). Cada palavra perde as aspas;
    cada expansão ($X, $(...), crase, curinga, chaves) fica marcada com MARCA.
    O texto entre aspas simples e o corpo de um heredoc com delimitador entre
    aspas são dados: não viram comando. Levanta ErroLeitura com aspas sem fechar.
    """

    def __init__(self, texto, saida=None):
        self.s = texto
        self.n = len(texto)
        self.i = 0
        self.comandos = [] if saida is None else saida

    def ler(self):
        self._lista(None, 0, False)
        return self.comandos

    # Uma lista de comandos, até o fim do texto ou até `fim` (")" de $(...)).
    def _lista(self, fim, prof, subst, aritmetica=False):
        s, n = self.s, self.n
        # "aritmetica": dentro de $((...)) ou $[...] (a lista toda) e os níveis de parêntese em que um ((...)) abriu.
        # Ali "<<" é deslocamento de bits, não heredoc.
        estado = {"cmd": Comando(prof, subst), "chunks": None, "aspas": False, "alvo": None,
                  "pendentes": [], "abertos": 0, "pipe": False, "aritmetica": aritmetica, "niveis_arit": []}

        def add(texto, aspas=False):
            if estado["chunks"] is None:
                estado["chunks"] = []
            estado["chunks"].append(texto)
            if aspas:
                estado["aspas"] = True

        def fechar_palavra():
            chunks = estado["chunks"]
            if chunks is None:
                return
            w = "".join(chunks)
            if w == MARCA + "{":
                w = "{"
            alvo = estado["alvo"]
            cmd = estado["cmd"]
            if alvo is None:
                cmd.palavras.append(w)
            elif alvo[0] == "heredoc":
                estado["pendentes"].append((limpar(w), estado["aspas"], alvo[1] == "<<-", cmd))
            elif alvo[0] == "herestring":
                cmd.herestrings.append(w)
            else:
                cmd.redirecoes.append((alvo[1], w))
            estado["chunks"] = None
            estado["aspas"] = False
            estado["alvo"] = None

        def fechar_comando(pipe=False):
            fechar_palavra()
            estado["alvo"] = None
            cmd = estado["cmd"]
            if estado["pipe"] or pipe:
                cmd.pipeline = True
            if cmd.palavras or cmd.redirecoes or cmd.herestrings or any(p[3] is cmd for p in estado["pendentes"]):
                self.comandos.append(cmd)
            estado["pipe"] = pipe
            estado["cmd"] = Comando(prof + estado["abertos"], subst)

        while self.i < n:
            c = s[self.i]
            if fim is not None and c == fim and estado["abertos"] == 0:
                self.i += 1
                fechar_comando()
                return
            m = ORDINARIO.match(s, self.i)
            if m:
                add(m.group(0))
                self.i = m.end()
                continue
            if c in " \t\r":
                fechar_palavra()
                self.i += 1
            elif c == "\n":
                fechar_comando()
                self.i += 1
                if estado["pendentes"]:
                    pend, estado["pendentes"] = estado["pendentes"], []
                    self._heredocs(pend, prof)
            elif c == "\\":
                if self.i + 1 < n and s[self.i + 1] == "\n":
                    self.i += 2
                    continue
                add(s[self.i + 1:self.i + 2], aspas=True)
                self.i += 2
            elif c == "'":
                j = s.find("'", self.i + 1)
                if j < 0:
                    raise ErroLeitura("aspas simples sem fechar")
                add(s[self.i + 1:j], aspas=True)
                self.i = j + 1
            elif c == '"':
                self.i += 1
                add("", aspas=True)
                self._duplo(estado["chunks"], prof, True)
            elif c == "$":
                if estado["chunks"] is None:
                    estado["chunks"] = []
                if self.i + 1 < n and s[self.i + 1] in "'\"":
                    estado["aspas"] = True
                self._dolar(estado["chunks"], prof, False)
            elif c == "`":
                if estado["chunks"] is None:
                    estado["chunks"] = []
                self._crase(estado["chunks"], prof)
            elif c == "#":
                if estado["chunks"] is None:
                    j = s.find("\n", self.i)
                    self.i = n if j < 0 else j
                else:
                    add("#")
                    self.i += 1
            elif c in "<>":
                if self.i + 1 < n and s[self.i + 1] == "(":
                    fechar_palavra()
                    self.i += 2
                    self._lista(")", prof + 1, True)
                    add(MARCA + "<()")
                    continue
                if estado["chunks"] is not None and "".join(estado["chunks"]).isdigit():
                    estado["chunks"] = None
                fechar_palavra()
                op = REDIRECAO.match(s, self.i).group(0)
                self._redirecao(op, estado)
            elif c == "&":
                if s.startswith("&>>", self.i) or s.startswith("&>", self.i):
                    fechar_palavra()
                    op = "&>>" if s.startswith("&>>", self.i) else "&>"
                    self._redirecao(op, estado)
                else:
                    fechar_comando()
                    self.i += 2 if s.startswith("&&", self.i) else 1
            elif c == "|":
                if s.startswith("||", self.i):
                    fechar_comando()
                    self.i += 2
                else:
                    fechar_comando(pipe=True)
                    self.i += 2 if s.startswith("|&", self.i) else 1
            elif c == ";":
                fechar_comando()
                while self.i < n and s[self.i] in ";&":
                    self.i += 1
            elif c == "(":
                if s.startswith("((", self.i) and estado["chunks"] is None and not estado["cmd"].palavras:
                    estado["niveis_arit"].append(estado["abertos"] + 1)
                fechar_comando()
                estado["abertos"] += 1
                estado["cmd"] = Comando(prof + estado["abertos"], subst)
                self.i += 1
            elif c == ")":
                fechar_comando()
                estado["abertos"] = max(0, estado["abertos"] - 1)
                while estado["niveis_arit"] and estado["abertos"] < estado["niveis_arit"][-1]:
                    estado["niveis_arit"].pop()
                estado["cmd"] = Comando(prof + estado["abertos"], subst)
                self.i += 1
            elif c in "*?[{":
                add(MARCA + c)
                self.i += 1
            else:  # pragma: no cover - ORDINARIO cobre o resto
                add(c)
                self.i += 1
        if fim is not None:
            raise ErroLeitura("substituição sem fechar")
        fechar_comando()
        if estado["pendentes"]:
            self._heredocs(estado["pendentes"], prof)

    def _redirecao(self, op, estado):
        s, n = self.s, self.n
        self.i += len(op)
        if op.endswith("&") and self.i < n and (s[self.i].isdigit() or s[self.i] == "-"):
            while self.i < n and (s[self.i].isdigit() or s[self.i] == "-"):
                self.i += 1
            return
        if op in ("<<", "<<-") and (estado["aritmetica"] or estado["niveis_arit"]):
            return  # deslocamento de bits dentro de ((...)), $((...)) ou $[...]
        if op in ("<<", "<<-"):
            estado["alvo"] = ("heredoc", op)
        elif op == "<<<":
            estado["alvo"] = ("herestring", op)
        else:
            estado["alvo"] = ("redir", op)

    def _heredocs(self, pendentes, prof):
        s, n = self.s, self.n
        for delim, literal, tira, cmd in pendentes:
            linhas = []
            while self.i < n:
                j = s.find("\n", self.i)
                fim_linha = n if j < 0 else j
                linha = s[self.i:fim_linha]
                comparada = linha.lstrip("\t") if tira else linha
                if comparada == delim:
                    self.i = fim_linha + 1 if j >= 0 else n
                    break
                if delim and comparada.startswith(delim) and comparada[len(delim):].strip(" )") == "":
                    # "EOF)" fechando o $(...) na mesma linha
                    self.i += linha.index(delim) + len(delim)
                    break
                linhas.append(linha)
                self.i = fim_linha + 1 if j >= 0 else n
            else:
                # O delimitador nunca aparece: o "<<" pode não ser heredoc (aritmética) e o resto seria lido como dado.
                raise ErroLeitura(f"heredoc sem o delimitador {delim!r}")
            corpo = "\n".join(linhas)
            if not literal:
                sub = Leitor(corpo, self.comandos)
                sub._duplo([], prof + 1, False)
            cmd.heredocs.append((corpo, literal))

    def _duplo(self, chunks, prof, com_aspas):
        """Dentro de aspas duplas (ou corpo de heredoc sem aspas): só $ e crase expandem."""
        s, n = self.s, self.n
        while self.i < n:
            c = s[self.i]
            if c == '"' and com_aspas:
                self.i += 1
                return
            m = ORDINARIO_DUPLO.match(s, self.i)
            if m:
                chunks.append(m.group(0))
                self.i = m.end()
            elif c == "\\":
                if self.i + 1 < n and s[self.i + 1] in '$`"\\\n':
                    if s[self.i + 1] != "\n":
                        chunks.append(s[self.i + 1])
                    self.i += 2
                else:
                    chunks.append("\\")
                    self.i += 1
            elif c == "$":
                self._dolar(chunks, prof, True)
            elif c == "`":
                self._crase(chunks, prof)
            else:
                chunks.append(c)
                self.i += 1
        if com_aspas:
            raise ErroLeitura("aspas duplas sem fechar")

    def _dolar(self, chunks, prof, entre_aspas):
        s, n = self.s, self.n
        prox = s[self.i + 1] if self.i + 1 < n else ""
        if prox == "'" and not entre_aspas:
            j = self.i + 2
            while j < n and s[j] != "'":
                j += 2 if s[j] == "\\" else 1
            if j >= n:
                raise ErroLeitura("aspas $'...' sem fechar")
            chunks.append(_ansi_c(s[self.i + 2:j]))
            self.i = j + 1
        elif prox == '"' and not entre_aspas:
            self.i += 2
            self._duplo(chunks, prof, True)
        elif prox == "[":
            j, nivel = self.i + 2, 1
            while j < n and nivel:
                nivel += {"[": 1, "]": -1}.get(s[j], 0)
                j += 1
            if nivel:
                raise ErroLeitura("$[ sem fechar")
            conteudo = s[self.i + 2:j - 1]
            if re.search(r"['\"\\]", conteudo):
                raise ErroLeitura("aspas ou barra dentro de $[...]")
            Leitor(conteudo, self.comandos)._lista(None, prof + 1, True, aritmetica=True)
            chunks.append(MARCA + "$[]")
            self.i = j
        elif prox == "(":
            self.i += 2
            inicio = self.i
            self._lista(")", prof + 1, True, aritmetica=s.startswith("(", self.i))
            corpo = s[inicio:self.i - 1]
            chunks.append("HEAD" if BRANCH_ATUAL.fullmatch(corpo) else MARCA + "$()")
        elif prox == "{":
            j, nivel = self.i + 2, 1
            while j < n and nivel:
                nivel += {"{": 1, "}": -1}.get(s[j], 0)
                j += 1
            if nivel:
                raise ErroLeitura("${ sem fechar")
            conteudo = s[self.i + 2:j - 1]
            if re.search(r"['\"\\`]", conteudo):
                # O bash lê aspas e barras dentro de ${...}; aqui a leitura não seria certa: falha fechado.
                raise ErroLeitura("aspas ou barra dentro de ${...}")
            if "$(" in conteudo:
                Leitor(conteudo, self.comandos)._lista(None, prof + 1, True)
            chunks.append(MARCA + "${" + conteudo + "}")
            self.i = j
        else:
            m = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9@*#?$!-]").match(s, self.i + 1)
            if m:
                chunks.append(MARCA + "$" + m.group(0))
                self.i = m.end()
            else:
                chunks.append("$")
                self.i += 1

    def _crase(self, chunks, prof):
        s, n = self.s, self.n
        j = self.i + 1
        partes = []
        while j < n and s[j] != "`":
            if s[j] == "\\" and j + 1 < n and s[j + 1] in "`$\\":
                partes.append(s[j + 1])
                j += 2
                continue
            partes.append(s[j])
            j += 1
        if j >= n:
            raise ErroLeitura("crase sem fechar")
        Leitor("".join(partes), self.comandos)._lista(None, prof + 1, True)
        chunks.append(MARCA + "``")
        self.i = j + 1


def ler_comandos(texto):
    return Leitor(texto).ler()


# Contexto de uma leitura -------------------------------------------------------------


class Contexto:
    """O que muda de um comando para o seguinte na mesma linha: pasta, repositório, branch."""

    def __init__(self, cwd, comandos, externo=None):
        self.cwd = cwd
        self.repo = None
        self.repo_incerto = False
        self.outro_host = False
        self.git_mudou = False  # a branch atual mudou para uma desconhecida no mesmo comando
        self.branch = None  # a branch atual, quando um checkout -b/switch no mesmo comando a define
        self.externo = externo  # o contexto do comando de fora (bash -c, eval), se houver
        self.limpo = " ".join(limpar(p) for c in comandos for p in c.palavras)
        dados = [self.limpo]
        for c in comandos:
            dados += [b for b, _ in c.heredocs] + [limpar(h) for h in c.herestrings]
        self.dados = " ".join(dados)
        self.nivel = 0
        self.agente = None
        self.config_incerta = False  # HOME ou XDG_CONFIG_HOME mudam a configuração que o git lê
        # GIT_DIR ou GIT_WORK_TREE exportados (neste comando, no de fora ou no ambiente do gancho): o gh pode agir
        # em outro repositório; sem -R, o merge e as escritas do gh são bloqueados.
        # Qualquer menção às variáveis no comando conta (export sem valor, read, printf -v, texto de eval).
        self.repo_git_incerto = bool(externo and externo.repo_git_incerto) or re.search(
            r"\bGIT_(DIR|WORK_TREE|COMMON_DIR)\b", self.dados) is not None
        self.escritos = {os.path.normpath(limpar(alvo)) for c in comandos for op, alvo in c.redirecoes
                         if op in ESCRITA_REDIRECAO and limpar(alvo)}
        # Varreduras do texto inteiro, feitas uma vez só (senão o custo fica quadrático).
        self.escrita = ESCRITA.search(self.limpo) is not None or bool(externo and externo.escrita)
        self.host = HOST_API.search(self.limpo) is not None or bool(externo and externo.host)

    def textos(self):
        """Os dados deste contexto e dos de fora, para a varredura de palavras."""
        ctx = self
        while ctx is not None:
            yield ctx.dados
            ctx = ctx.externo


# Merge automático do PR final --------------------------------------------------------
#
# O único caminho que libera. Isolado do resto do gancho: recebe o número do PR e o sha do comando, lê tudo da
# API do GitHub (só GET, paginado inteiro) e do config.md da principal no remoto, e decide pelo topicos.py.
# Qualquer erro, dado ausente, página que falha ou estouro do orçamento nega.


class NegaMerge(Exception):
    pass


class NaoEPrFinal(Exception):
    """O PR não dá para ler ou a base não é a principal: o comando segue a conferência de sempre."""


def _carregar_modulo(nome, candidatos):
    """Carrega um módulo irmão do gancho (no projeto, .claude/hooks/agent-core-<nome>.py)."""
    pasta = os.path.dirname(os.path.abspath(__file__))
    for arquivo in candidatos:
        caminho = os.path.join(pasta, arquivo)
        if os.path.isfile(caminho):
            spec = importlib.util.spec_from_file_location(nome, caminho)
            modulo = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(modulo)
            return modulo
    raise NegaMerge(f"{candidatos[0]} não está junto do gancho")


def _documentos_json(texto):
    """Os documentos JSON da saída do gh api --paginate (uma página atrás da outra)."""
    decodificador = json.JSONDecoder()
    docs, i = [], 0
    while True:
        while i < len(texto) and texto[i] in " \t\r\n":
            i += 1
        if i >= len(texto):
            return docs
        doc, i = decodificador.raw_decode(texto, i)
        docs.append(doc)


def _sem_marcas(texto):
    """Texto sem marcação nem espaços especiais, em minúsculas: acha um 'Registro do plano' mal escrito."""
    texto = "".join(" " if unicodedata.category(c) in ("Zs", "Cf") else c for c in texto)
    return re.sub(r"[*_#>`~\[\]]+", " ", texto).casefold()


def _data(texto):
    if not isinstance(texto, str):
        raise NegaMerge(f"data ilegível: {texto!r}")
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


class MergeAutomatico:
    def __init__(self, principal, resolver_api, agora=None, carregar_topicos=None):
        self.principal = principal
        self.resolver_api = resolver_api
        self.agora = agora or (lambda: datetime.now(timezone.utc))
        self.carregar_topicos = carregar_topicos or (
            lambda: _carregar_modulo("agent_core_topicos", ["topicos.py", "agent-core-topicos.py"]))
        self.chamadas = 0
        self.fim = None

    # Leitura da API

    def _ler(self, endpoint, paginar=False):
        if self.chamadas >= LIMITE_PROCESSOS_LIBERACAO or time.monotonic() > self.fim:
            raise NegaMerge("leitura da API além do orçamento do gancho")
        self.chamadas += 1
        texto = self.resolver_api(endpoint, paginar, self.cwd)
        if time.monotonic() > self.fim:
            raise NegaMerge("leitura da API além do prazo do gancho")
        if texto is None:
            raise NegaMerge(f"não foi possível ler {endpoint.split('?')[0]}")
        try:
            docs = _documentos_json(texto)
        except ValueError:
            raise NegaMerge(f"resposta ilegível de {endpoint.split('?')[0]}")
        if not docs:
            raise NegaMerge(f"resposta vazia de {endpoint.split('?')[0]}")
        return docs

    def _objeto(self, endpoint):
        docs = self._ler(endpoint)
        if len(docs) != 1 or not isinstance(docs[0], dict):
            raise NegaMerge(f"resposta inesperada de {endpoint.split('?')[0]}")
        return docs[0]

    def _lista(self, endpoint, chave=None):
        """Todas as páginas de uma lista (ou da lista `chave` de cada página)."""
        itens = []
        for doc in self._ler(endpoint, paginar=True):
            pagina = doc.get(chave) if chave and isinstance(doc, dict) else doc
            if not isinstance(pagina, list) or not all(isinstance(i, dict) for i in pagina):
                raise NegaMerge(f"página ilegível de {endpoint.split('?')[0]}")
            itens += pagina
        return itens

    # Decisão

    def decidir(self, repo, numero, sha, cwd):
        """None libera o merge; um texto é o motivo da negação."""
        self.cwd = cwd
        self.fim = time.monotonic() + PRAZO_LIBERACAO
        anterior = _PRAZO[0]
        _PRAZO[0] = self.fim
        try:
            return self._decidir(repo, numero, sha)
        except NaoEPrFinal:
            return SEGUE
        except NegaMerge as erro:
            return f"merge automático negado: {erro}; o PR final espera o dono do projeto."
        except Exception as erro:  # fechado por padrão
            return (f"merge automático negado: erro ao conferir ({erro.__class__.__name__}); "
                    "o PR final espera o dono do projeto.")
        finally:
            _PRAZO[0] = anterior

    def _decidir(self, repo, numero, sha):
        if not isinstance(repo, str) or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            raise NegaMerge("repositório da pasta ilegível")
        r = f"repos/{repo}"

        # 1. O PR, pela API REST: a base decide se é o caminho que libera (só a principal) ou a conferência de sempre.
        try:
            pr = self._objeto(f"{r}/pulls/{numero}")
        except NegaMerge:
            raise NaoEPrFinal()
        head, base = pr.get("head") or {}, pr.get("base") or {}
        if base.get("ref") != self.principal:
            raise NaoEPrFinal()
        topicos = self.carregar_topicos()

        # 2. O config.md da principal, no remoto. Sem switch ligado, nada mais é lido.
        conteudo = self._objeto(f"{r}/contents/config.md?ref={quote(self.principal, safe='')}")
        if conteudo.get("encoding") != "base64" or not isinstance(conteudo.get("content"), str):
            raise NegaMerge("config.md da principal ilegível")
        config = base64.b64decode(conteudo["content"], validate=False).decode("utf-8")
        try:
            cfg = topicos.gerar.ler_config_texto(config)
        except topicos.gerar.ErroGerador as erro:
            raise NegaMerge(f"config.md da principal ilegível ({erro})")
        if cfg.get("auto-merge") not in ("texto", "sim"):
            raise NegaMerge("merge automático desligado no config.md da principal (auto-merge: texto ou sim)")

        # 3. O PR aberto, o sha do comando e a issue mãe (linha "Issue mãe: #N" no corpo do PR final).
        if pr.get("state") != "open" or pr.get("merged") is not False or pr.get("draft") is not False:
            raise NegaMerge("o PR não está aberto, ou é rascunho")
        if not isinstance(head.get("sha"), str) or head["sha"].lower() != sha:
            raise NegaMerge("o sha do comando não é o commit atual do PR")
        maes = re.findall(r"^[ \t]*Issue mãe:[ \t]*#([0-9]+)[ \t]*$", pr.get("body") or "", re.M)
        if len(set(maes)) != 1:
            raise NegaMerge("o PR final não traz uma única linha 'Issue mãe: #N'")
        mae = maes[0]
        dono_do_repo = ((base.get("repo") or {}).get("owner") or {})
        if dono_do_repo.get("type") != "User":
            raise NegaMerge("o repositório não é de uma conta pessoal (organização nega): o dono não é conhecido")
        dono = dono_do_repo.get("login")
        agentes = self._objeto("user").get("login")

        # 4. Arquivos, com o modo de cada lado (árvore do commit atual e da base de merge).
        arquivos = self._lista(f"{r}/pulls/{numero}/files?per_page=100")
        base_de_merge = self._objeto(f"{r}/compare/{base.get('sha')}...{sha}").get("merge_base_commit") or {}
        modos = {}
        for lado, commit in (("novo", sha), ("antigo", base_de_merge.get("sha"))):
            if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
                raise NegaMerge("base de merge ilegível")
            arvore = self._objeto(f"{r}/git/trees/{commit}?recursive=1")
            if arvore.get("truncated") is not False or not isinstance(arvore.get("tree"), list):
                raise NegaMerge("árvore de arquivos truncada ou ilegível")
            modos[lado] = {e.get("path"): e.get("mode") for e in arvore["tree"] if isinstance(e, dict)}
        lista = []
        for a in arquivos:
            novo, antigo = a.get("filename"), a.get("previous_filename") or a.get("filename")
            lista.append({
                "filename": novo, "status": a.get("status"), "previous_filename": a.get("previous_filename"),
                "patch": a.get("patch"), "modo_novo": modos["novo"].get(novo), "modo_antigo": modos["antigo"].get(antigo),
            })

        # 5. Issue mãe, comentários (com edição por created_at e updated_at), PRs de tarefa e sub-issues.
        issue = self._objeto(f"{r}/issues/{mae}")
        if issue.get("pull_request") is not None:
            raise NegaMerge("a issue mãe indicada é um PR")
        if issue.get("state") != "open":
            raise NegaMerge("a issue mãe não está aberta")
        desde = quote(issue.get("created_at") or "", safe="")
        if not desde:
            raise NegaMerge("issue mãe sem data de criação")
        comentarios = self._lista(f"{r}/issues/comments?since={desde}&per_page=100")

        def de(n):
            return [c for c in comentarios if c.get("issue_url") == f"https://api.github.com/{r}/issues/{n}"]

        def editado(c):
            criado, atualizado = c.get("created_at"), c.get("updated_at")
            return not (isinstance(criado, str) and criado and criado == atualizado)

        def forma(c):
            return {"autor": (c.get("user") or {}).get("login"), "corpo": c.get("body"), "editado": editado(c)}

        tarefas = {f"https://api.github.com/{r}/issues/{p.get('number')}" for p in self._lista(
            f"{r}/pulls?base={quote(head.get('ref') or '', safe='')}&state=all&per_page=100")}
        corpos_sub = [i.get("body") or "" for i in self._lista(f"{r}/issues/{mae}/sub_issues?per_page=100")]
        corpos_sub += [i.get("body") or "" for i in self._lista(f"{r}/issues?state=all&since={desde}&per_page=100")
                       if i.get("pull_request") is None and str(i.get("number")) != mae
                       and re.search(rf"#{mae}\b", i.get("body") or "")]

        # Registro do plano: o dono aprova o plano no chat; o orquestrador registra na issue mãe, pela conta dos
        # agentes, um comentário "Registro do plano" com Branch da feature, Tópicos e Jurídico. É âncora imutável (o
        # gancho bloqueia editar e apagar comentário): editado, malformado, de outra branch ou ausente nega. Os
        # registros entram nas versões do plano junto do texto atual; vale o mais restritivo de todos.
        registros = []
        for c in de(mae):
            autor = (c.get("user") or {}).get("login")
            corpo = c.get("body") or ""
            if not (isinstance(autor, str) and isinstance(agentes, str) and autor.lower() == agentes.lower()):
                continue
            if not re.search(r"registro\s*do\s*plano", _sem_marcas(corpo)):
                continue
            if next((l.strip() for l in corpo.split("\n") if l.strip()), "") != "Registro do plano":
                raise NegaMerge("registro do plano malformado (a primeira linha deve ser exatamente 'Registro do plano')")
            if editado(c):
                raise NegaMerge("registro do plano editado")
            campos = {k: topicos._linhas(corpo, k) for k in ("Branch da feature", "Tópicos", "Jurídico")}
            if any(len(v) != 1 for v in campos.values()):
                raise NegaMerge("registro do plano sem uma única linha Branch da feature, Tópicos e Jurídico")
            if campos["Branch da feature"][0].strip("`").strip() != head.get("ref"):
                raise NegaMerge("a branch do registro do plano não é a head do PR final")
            registros.append(corpo)
        if not registros:
            raise NegaMerge("a issue mãe não tem o registro do plano")
        versoes = [issue.get("body") or ""] + registros  # um registro por último: o topicos.py lê a branch nele

        # 6. Etiquetas e eventos, check runs do commit atual e merges na principal nas últimas 24 horas.
        eventos = []
        for n in (numero, mae):
            eventos += [{"acao": e.get("event"), "etiqueta": (e.get("label") or {}).get("name"),
                         "ator": (e.get("actor") or {}).get("login")}
                        for e in self._lista(f"{r}/issues/{n}/events?per_page=100")
                        if e.get("event") in ("labeled", "unlabeled")]
        checks = self._lista(f"{r}/commits/{sha}/check-runs?per_page=100", chave="check_runs")
        agora = self.agora()
        desde_24h = (agora - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
        busca = self._objeto("search/issues?per_page=100&q=" + quote(
            f"repo:{repo} is:pr is:merged base:{self.principal} merged:>={desde_24h}", safe=""))
        if busca.get("incomplete_results") is not False or type(busca.get("total_count")) is not int:
            raise NegaMerge("busca dos merges do dia incompleta")
        merges = [_data((i.get("pull_request") or {}).get("merged_at")) for i in busca.get("items") or []]
        merges += [agora] * max(0, busca["total_count"] - len(merges))

        dados = {
            "repositorio": repo,
            "config_principal": config,
            "pr": {"base": base.get("ref"), "head": head.get("ref"),
                   "repo_da_head": (head.get("repo") or {}).get("full_name"), "sha": sha,
                   "total_arquivos": pr.get("changed_files")},
            "arquivos": lista,
            "issue_mae": {"versoes": versoes, "editada_apos_aprovacao": False},
            "comentarios_pr_final": [forma(c) for c in de(numero)],
            "comentarios_tarefas": [forma(c) for c in comentarios if c.get("issue_url") in tarefas],
            "sub_issues": corpos_sub,
            "checks": [{"nome": c.get("name"), "app": (c.get("app") or {}).get("slug"), "sha": c.get("head_sha"),
                        "conclusao": c.get("conclusion")} for c in checks],
            "etiquetas": {"pr": [e.get("name") for e in pr.get("labels") or []],
                          "issue_mae": [e.get("name") for e in issue.get("labels") or []]},
            "eventos_de_etiqueta": eventos,
            "conta_dos_agentes": agentes,
            "dono": dono,
            "merges_automaticos": merges,
            "agora": agora,
        }
        resultado = topicos.avaliar(dados)
        if (resultado.get("pode_mesclar") is True and not resultado.get("gates")
                and resultado.get("sensivel") is False and not resultado.get("topicos") and not resultado.get("travas")):
            return None
        gates = "; ".join(f"gate {n}: {', '.join(m)}" for n, m in resultado.get("gates", {}).items())
        motivos = "; ".join(resultado.get("motivos", [])[:5])
        tocados = ", ".join(resultado.get("topicos") or []) or "nenhum"
        raise NegaMerge(f"tópicos: {tocados}" + (f" ({motivos})" if motivos else "")
                        + f", {gates or 'gates não conferidos'}")


class Avaliador:
    def __init__(self, principal, podem_mesclar, resolver_base=base_do_pr, resolver_branch=branch_atual,
                 resolver_push=destino_do_push, resolver_etiquetas=etiquetas_da_issue,
                 resolver_alias_git=alias_do_git, ler_arquivo=ler_arquivo, prazo_total=PRAZO_TOTAL,
                 podem_mesclar_pr_final=(), resolver_repo=repositorio_da_pasta, resolver_api=api_do_github,
                 agora=None, carregar_topicos=None, ambiente=None):
        self.principal = principal
        self.ambiente = os.environ if ambiente is None else ambiente
        self.podem_mesclar = set(podem_mesclar)
        self.podem_mesclar_pr_final = set(podem_mesclar_pr_final)
        self.resolver_repo = resolver_repo
        self.merge_automatico = MergeAutomatico(principal, resolver_api, agora, carregar_topicos)
        self.resolver_base = resolver_base
        self.resolver_branch = resolver_branch
        self.resolver_push = resolver_push
        self.resolver_etiquetas = resolver_etiquetas
        self.resolver_alias_git = resolver_alias_git
        self.ler_arquivo = ler_arquivo
        self.prazo_total = prazo_total
        self._trabalho = 0
        self._varridos = {}
        self._consultas = {}
        self._processos = 0
        self._fim = None

    def _consultar(self, nome, funcao, *args):
        """Chama um resolvedor (gh ou git) com cache, teto de chamadas e prazo total; estourar bloqueia."""
        chave = (nome,) + args
        if chave in self._consultas:
            return self._consultas[chave]
        if self._processos >= LIMITE_PROCESSOS or (self._fim is not None and time.monotonic() > self._fim):
            raise Excesso()
        self._processos += 1
        resultado = funcao(*args)
        if self._fim is not None and time.monotonic() > self._fim:
            raise Excesso()
        self._consultas[chave] = resultado
        return resultado

    def _gastar(self, n):
        self._trabalho += n
        if self._trabalho > TETO_TRABALHO:
            raise Excesso()

    def _e_principal(self, nome):
        return nome is not None and _sem_prefixo_de_ref(nome) == self.principal

    def _cita_principal(self, texto):
        return re.search(rf"(^|[^\w./-]|refs/heads/){re.escape(self.principal)}($|[^\w./-])", texto) is not None

    # Merge -------------------------------------------------------------------

    def _merge_do_pr_final(self, comando, agente, cwd):
        """O caminho que libera: só a forma exata, só para o PR cuja base é a principal. SEGUE devolve o comando
        à conferência de sempre (PR de tarefa, forma diferente ou base que não dá para saber)."""
        m = FORMA_MERGE_AUTOMATICO.fullmatch(comando)
        if not m:
            return SEGUE
        numero, repo_do_comando, sha = m.groups()
        if not self.podem_mesclar_pr_final or (agente and agente not in self.podem_mesclar_pr_final):
            return SEGUE  # sem a permissão fazer-merge-sob-condicao: a conferência de sempre bloqueia
        if self._repositorio_do_ambiente_incerto():
            return SEGUE  # GIT_DIR e afins no ambiente: o repositório da pasta não dá para conferir
        repo = self._consultar("repo", self.resolver_repo, cwd)
        if repo is None:
            return SEGUE
        if repo_do_comando.lower() != repo.lower():
            return (f"o -R do merge ({repo_do_comando}) não é o repositório desta pasta ({repo}); "
                    "merge bloqueado por segurança.")
        # A base vem do PR lido pela API REST; base que não é a principal (PR de tarefa) segue a conferência de sempre.
        return self.merge_automatico.decidir(repo, numero, sha, cwd)

    def _repositorio_do_ambiente_incerto(self):
        return any(self.ambiente.get(v) for v in VARIAVEIS_DO_REPOSITORIO)

    def merge(self, agente, seletor, repo, cwd):
        if agente and agente not in self.podem_mesclar:
            return f"o agente '{agente}' não tem a permissão fazer-merge na ficha."
        if not seletor or ilegivel(seletor) or seletor.startswith("-"):
            return "informe o número ou o endereço do PR no merge; sem ele o gancho não confere o destino."
        if repo is not None and (ilegivel(repo) or not re.fullmatch(r"[\w.-]+/[\w.-]+|[\w.-]+/[\w.-]+/[\w.-]+",
                                                                         repo) or repo.startswith("-")):
            return "o repositório do merge não dá para conferir; merge bloqueado por segurança."
        if repo is None:
            return ("informe o repositório no merge com -R <dono>/<repo>: sem ele, o gh escolhe o repositório pelos "
                    "remotos, pela pasta e por variáveis (GIT_DIR, GH_REPO), e o gancho não confere o destino.")
        # O -R precisa ser o repositório da pasta: a principal conferida é a deste projeto.
        da_pasta = self._consultar("repo", self.resolver_repo, cwd) if cwd else None
        if da_pasta is None or self._repositorio_do_ambiente_incerto():
            return "não foi possível confirmar o repositório desta pasta; merge bloqueado por segurança."
        if repo.lower() != da_pasta.lower():
            return f"o -R do merge ({repo}) não é o repositório desta pasta ({da_pasta}); merge bloqueado por segurança."
        base = self._consultar("base", self.resolver_base, seletor, repo, cwd)
        if base is None:
            return "não foi possível confirmar a branch de destino do PR; merge bloqueado por segurança."
        if base == self.principal:
            return f"merge na branch principal ({self.principal}) é só do dono do projeto."
        return None

    # Texto que não dá para ler como comando ----------------------------------

    def _suspeito(self, texto, contexto):
        """Varredura por palavras, para o que não dá para ler (interpretador, variável, entrada padrão)."""
        if texto not in self._varridos:
            self._gastar(len(texto))
            self._varridos[texto] = self._categoria(texto)
        achado = self._varridos[texto]
        return f"{contexto}, e ele {achado}." if achado else None

    def _suspeito_ctx(self, ctx, contexto):
        for texto in ctx.textos():
            motivo = self._suspeito(texto, contexto)
            if motivo:
                return motivo
        return None

    def _categoria(self, texto):
        gh = re.search(r"\bgh\b", texto) is not None
        if gh and re.search(r"\bmerge\b|/merges?\b|auto-?merge", texto, re.I):
            return "parece fazer merge"
        if RE_MUTACOES.search(texto):
            return "parece mesclar ou mudar a principal pela API GraphQL"
        if re.search(r"\bgit\b|git-", texto) and re.search(r"\bpush\b|send-pack|subtree", texto):
            return "parece enviar commits"
        if gh and re.search(r"--base\b|(^|\s)-B|remove-label|\blabel\b|\bapi\b|\bsync\b|\balias\b|\bauth\b",
                            texto):
            return "parece mudar a base de um PR, mexer em etiquetas ou chamar a API do GitHub"
        if HOST_API.search(texto) or re.search(r"graphql", texto, re.I):
            return "parece chamar a API do GitHub"
        if re.search(r"auth\s+(token|git-credential)|credential|hosts\.ya?ml|GH_TOKEN|GITHUB_TOKEN", texto):
            return "parece ler o token do GitHub"
        if re.search(r"mcp__", texto):
            return "parece chamar uma ferramenta MCP"
        if re.search(r"risco|segurar|sens[ií]vel", texto, re.I):
            return "cita uma etiqueta que segura o merge"
        return None

    def _nao_lido(self, texto):
        """Quando o leitor falha: varredura do texto sem aspas e barras, mais restritiva que a leitura."""
        limpo = re.sub(r"[\"'\\]", "", texto)
        motivo = self._suspeito(limpo, "não foi possível ler o comando")
        if motivo:
            return motivo
        if re.search(r"\b(gh|git)\b|git-|mcp__|\.claude/|\.git/", limpo):
            return "não foi possível ler o comando, e ele usa gh, git ou arquivos protegidos; bloqueado por segurança."
        return None

    def _graphql(self, texto):
        achado = RE_MUTACOES.search(texto)
        if achado:
            return (f"a mutation GraphQL {achado.group(0)} mescla, mexe em refs, em etiquetas ou na proteção "
                    "da branch; bloqueada no gancho.")
        if re.search(r"\b(updatePullRequest|updateIssue)\b", texto, re.I) and re.search(r"labelIds", texto, re.I):
            return "trocar as etiquetas pela API GraphQL pode tirar uma etiqueta que segura o merge, que é só do dono."
        if re.search(r"\bupdatePullRequest\b", texto, re.I) and re.search(r"baseRefName", texto, re.I):
            return "trocar a base de um PR pela API GraphQL não é conferido pelo gancho; use gh pr edit."
        if re.search(r"\bcreateCommitOnBranch\b", texto, re.I) and (
                self._cita_principal(texto) or not re.search(r"branchName", texto)):
            return f"commit pela API GraphQL na branch principal ({self.principal}) não é permitido."
        if re.search(r"\bcreateRef\b", texto, re.I) and self._cita_principal(texto):
            return f"criar a ref da branch principal ({self.principal}) pela API não é permitido."
        return None

    # Arquivos protegidos --------------------------------------------------------

    def _protegido(self, caminho, cwd):
        """O gancho, o settings*.json do .claude e o .git do projeto."""
        if caminho is None:
            return False
        p = os.path.expanduser(_home_como_til(limpar(caminho)))
        if not p:
            return False
        if _nome_de_programa(p):
            return True
        casa = os.path.expanduser("~")
        relativo_sem_pasta = not os.path.isabs(p) and not cwd
        if not os.path.isabs(p) and cwd:
            p = os.path.join(cwd, p)
        candidatos = {os.path.normpath(p)}
        if relativo_sem_pasta:  # pasta incerta (pushd, cd para variável): pode ser a pasta pessoal
            candidatos.add(os.path.normpath(os.path.join(casa, p)))
        try:
            candidatos.add(os.path.realpath(p))  # um link para .claude/ ou .git/ conta como o destino
        except (OSError, ValueError):
            pass
        for q in candidatos:
            if q == "/etc/ld.so.preload":
                return True
            if q == os.path.join(casa, ".gitconfig") or q == os.path.join(casa, ".config", "git") or \
                    q.startswith(os.path.join(casa, ".config", "git") + os.sep):
                return True
            if _perfil_do_shell(q, casa):
                return True
            partes = q.split(os.sep)
            for k, parte in enumerate(partes):
                if parte == ".git":
                    resto = partes[k + 1:]
                    if not resto or resto[0] in ("hooks", "info") or resto[0].startswith("config") or \
                            re.search(r"[*?\[]", resto[0]) or (resto[0] == "worktrees" and any(
                                x in ("hooks", "info") or x.startswith("config") for x in resto[1:])):
                        return True
                if parte == ".claude":
                    if k + 1 == len(partes):
                        return True  # o próprio diretório como destino (cp -r, rm -rf, tar -C)
                    prox = partes[k + 1]
                    if prox == "hooks" or prox.startswith("settings") or re.search(r"[*?\[]", prox):
                        return True
        return False

    def _patch_protegido(self, arquivo, ctx):
        """Um patch (git apply, patch) que mexe no gancho, no settings.json ou no .git; ilegível = bloqueia."""
        if ilegivel(arquivo):
            return self.MSG_PROTEGIDO
        conteudo = self.ler_arquivo(os.path.join(ctx.cwd or "", os.path.expanduser(arquivo)))
        if conteudo is None:
            return "o patch não dá para ler antes de aplicar; bloqueado por segurança."
        if re.search(r"^(\+\+\+|---|diff --git|rename to|copy to)\s.*(\.claude/(hooks|settings)|\.git/|"
                     r"\.gitconfig)", conteudo, re.M):
            return self.MSG_PROTEGIDO
        return None

    def _valor_executado(self, valor, ctx, origem):
        """O valor de uma configuração ou variável que o git executa como comando."""
        if ilegivel(valor):
            return f"o comando de {origem} vem de uma expansão do shell e não dá para conferir; bloqueado por segurança."
        return self.bash(limpar(valor).lstrip("!"), ctx.agente, ctx.cwd, ctx.nivel + 1, True, ctx)

    MSG_PROTEGIDO = ("o gancho de bloqueio, o .claude/settings*.json, o .git do projeto, a configuração global do git, "
                     "os perfis do shell, o /etc/ld.so.preload e arquivos chamados gh, git, gh-<x> ou git-<x> não "
                     "podem ser alterados por agente; peça ao dono do projeto.")

    # Bash --------------------------------------------------------------------

    def bash(self, comando, agente, cwd, nivel=0, forcar_opaco=False, externo=None):
        if nivel > LIMITE_ANINHAMENTO:
            return "comando aninhado demais para conferir; bloqueado por segurança."
        self._gastar(len(comando))
        try:
            comandos = ler_comandos(comando)
        except (ErroLeitura, RecursionError):
            return self._nao_lido(comando)
        ctx = Contexto(cwd, comandos, externo)
        ctx.nivel, ctx.agente = nivel, agente
        if "BASH_FUNC_" in ctx.dados:
            return "BASH_FUNC_* exporta uma função que outro shell roda sem o gancho ler; bloqueado por segurança."
        ctx.repo_git_incerto = ctx.repo_git_incerto or self._repositorio_do_ambiente_incerto()
        for c in comandos:
            for corpo, literal in c.heredocs:
                if not literal and TOKEN_EM_VARIAVEL.search(corpo):
                    return "o token do GitHub não pode ser lido nem passado a outro programa; use o gh."
        for c in comandos:
            motivo = self._simples(c, ctx, agente, nivel, forcar_opaco)
            if motivo:
                return motivo
        return None

    def _cabeca(self, t, i):
        """Índice do programa, depois de palavras-chave e prefixos; textos de env -S; atribuições do env."""
        extras, atribuicoes = [], []
        while i < len(t):
            nome = os.path.basename(t[i])
            if t[i] == "function":
                i += 2  # "function f { ...": o nome da função não é o programa
                continue
            if t[i] in PALAVRAS_CHAVE:
                i += 1
                continue
            if nome in PREFIXOS:
                com_valor = PREFIXOS[nome]
                i += 1
                while i < len(t) and t[i].startswith("-") and t[i] != "-":
                    if nome == "env" and t[i] in ("-S", "--split-string") and i + 1 < len(t):
                        extras.append(t[i + 1])
                    elif nome == "env" and t[i].startswith("--split-string="):
                        extras.append(t[i].split("=", 1)[1])
                    i += 2 if t[i] in com_valor else 1
                if nome == "timeout" and i < len(t):
                    i += 1
                while nome == "env" and i < len(t) and ATRIBUICAO.match(t[i]):
                    atribuicoes.append(t[i])
                    i += 1
                continue
            break
        return i, extras, atribuicoes

    def _atribuir(self, palavra, ctx, local, persistente):
        nome, _, valor = palavra.partition("=")
        nome = nome.rstrip("+")
        if nome.startswith("GIT_CONFIG"):
            return "configuração do git por variável de ambiente (GIT_CONFIG_*) não é conferida pelo gancho."
        if nome in VARIAVEIS_DO_REPOSITORIO:
            ctx.git_mudou = True  # o repositório incerto para o gh vem da varredura do texto (Contexto)
        if nome in VARIAVEIS_QUE_RODAM_CODIGO or nome.startswith("DYLD_"):  # BASH_FUNC_* é bloqueado em qualquer lugar do comando (bash())
            return f"{nome} faz o shell rodar código que o gancho não lê; bloqueado por segurança."
        if nome == "ENV" and re.search(r"(?<![\w.-])(ba|da|k|z|fi)?sh(?![\w.-])", ctx.limpo):
            return "ENV faz o sh rodar um arquivo que o gancho não lê; bloqueado por segurança."
        if nome == "PATH" and re.search(r"(?<![\w.-])(gh|git)(?![\w.])|git-", ctx.dados):
            return "mudar o PATH num comando com gh ou git troca o programa que roda; bloqueado por segurança."
        if nome == "GIT_EXEC_PATH":
            return "GIT_EXEC_PATH troca os programas que o git executa; não é conferido pelo gancho."
        if nome in ("HOME", "XDG_CONFIG_HOME"):
            ctx.config_incerta = True
        if nome in VARIAVEIS_EXECUTAM:
            motivo = self._valor_executado(valor, ctx, nome)
            if motivo:
                return motivo
        if nome in ("GH_HOST", "GH_ENTERPRISE_TOKEN", "GITHUB_API_URL"):
            ctx.outro_host = True
        if nome == "GH_REPO":
            if local is not None:
                local["GH_REPO"] = valor
            elif persistente:
                ctx.repo = valor
            else:
                ctx.repo_incerto = True
        return None

    def _simples(self, c, ctx, agente, nivel, forcar_opaco):
        t = c.palavras
        self._gastar(len(t) + 1)
        for w in t:
            if MARCA in w and TOKEN_EM_VARIAVEL.search(w):
                return "o token do GitHub não pode ser lido nem passado a outro programa; use o gh, que o gancho confere."
            if ARQUIVO_DO_GH.search(limpar(w)):
                return "o arquivo de credenciais do gh não pode ser lido; ele guarda o token do GitHub."
        for op, alvo in c.redirecoes:
            if op in ESCRITA_REDIRECAO and self._protegido(alvo, ctx.cwd):
                return self.MSG_PROTEGIDO
        i = 0
        while i < len(t) and ATRIBUICAO.match(t[i]):
            i += 1
        cabeca, extras, do_env = self._cabeca(t, i)
        local = {} if cabeca < len(t) else None
        for w in t[:i] + do_env:
            motivo = self._atribuir(w, ctx, local, persistente=False)
            if motivo:
                return motivo
        for texto in extras:
            motivo = self.bash(texto, agente, ctx.cwd, nivel + 1, True, ctx)
            if motivo:
                return motivo
        if cabeca >= len(t):
            return None
        cab = t[cabeca]
        if MARCA in cab and "=" in cab and MARCA in cab.split("=", 1)[0]:
            return "o nome da variável vem de uma expansão do shell e não dá para conferir; bloqueado por segurança."
        if MARCA in cab:
            if ctx.escrita or ESCRITA.search(limpar(cab)):
                return ("o programa vem de uma expansão do shell (variável, chaves ou curinga) e o comando "
                        "parece escrever no GitHub ou no git; bloqueado por segurança.")
            return None
        nome = os.path.basename(cab)
        pasta = _pasta_do_env(t[:cabeca])
        if pasta is not None:  # env -C/--chdir: como um cd só para este comando
            anterior = ctx.cwd
            ctx.cwd = None if ilegivel(pasta) or anterior is None else os.path.normpath(
                os.path.join(anterior, os.path.expanduser(pasta)))
            try:
                motivo = self._programa(nome, cab, t[cabeca + 1:], c, ctx, agente, nivel, forcar_opaco, False, local)
            finally:
                ctx.cwd = anterior
        else:
            motivo = self._programa(nome, cab, t[cabeca + 1:], c, ctx, agente, nivel, forcar_opaco, False, local)
        if motivo:
            return motivo
        if nome in EXECUTORES:
            anexa = nome in ANEXAM
            for k in range(cabeca + 1, len(t)):
                w = t[k]
                nk = os.path.basename(limpar(w))
                if nk in CONFERIDOS or nk.startswith("git-"):
                    motivo = self._programa(nk, w, t[k + 1:], c, ctx, agente, nivel, True, anexa, {})
                    if motivo:
                        return motivo
                if re.search(r"\s", w):
                    motivo = self.bash(w, agente, ctx.cwd, nivel + 1, True, ctx)
                    if motivo:
                        return motivo
            if anexa and not t[cabeca + 1:] or (nome == "xargs" and all(a.startswith("-") for a in t[cabeca + 1:])):
                return None  # xargs sozinho roda echo
        return None

    def _programa(self, nome, caminho, args, c, ctx, agente, nivel, opaco, anexa, local):
        self._gastar(len(args) + 1)
        if nome.startswith("git-") and nome != "git-lfs":
            return self._git([nome[4:]] + args, ctx, opaco, anexa)
        if nome == "git":
            return self._git(args, ctx, opaco, anexa)
        if nome == "gh":
            return self._gh(args, ctx, agente, opaco, anexa, local or {})
        if nome in ("cd", "pushd", "popd") and not opaco:
            self._cd(nome, args, c, ctx)
            return None
        if nome in ("export", "declare", "typeset", "local", "readonly") and not opaco:
            opcoes = "".join(a[1:] for a in args if a.startswith("-"))
            if "f" in opcoes and (nome == "export" or "x" in opcoes):
                return "exportar função do shell (export -f) faz outro shell rodar código que o gancho não lê."
            for a in args:
                if not a.startswith(("-", "+")) and MARCA in a.split("=", 1)[0]:
                    return "o nome da variável vem de uma expansão do shell e não dá para conferir; bloqueado por segurança."
            for a in args:
                if ATRIBUICAO.match(a):
                    motivo = self._atribuir(a, ctx, None, persistente=nome == "export" or "-x" in args)
                    if motivo:
                        return motivo
            return None
        if nome in ("read", "printf", "mapfile", "readarray") and not opaco:
            com_valor = {"read": set("adinNptu"), "printf": set(), "mapfile": set("dnOsuC"), "readarray": set("dnOsuC")}
            k = 0
            while k < len(args):
                a = args[k]
                if nome == "printf" and a == "-v":
                    if k + 1 < len(args) and MARCA in args[k + 1]:
                        return "o nome da variável vem de uma expansão do shell e não dá para conferir; bloqueado por segurança."
                    break
                if nome == "printf":
                    break
                if a.startswith("-") and len(a) > 1:
                    k += 2 if a[-1] in com_valor[nome] else 1
                    continue
                if MARCA in a:
                    return "o nome da variável vem de uma expansão do shell e não dá para conferir; bloqueado por segurança."
                k += 1
        if nome in CASCAS:
            if any(a in ("--rcfile", "--init-file") or a.startswith(("--rcfile=", "--init-file=")) for a in args):
                return "o shell com --rcfile ou --init-file roda um arquivo que o gancho não lê; bloqueado por segurança."
            return self._casca(args, c, ctx, agente, nivel, opaco, anexa)
        if nome == "eval":
            corpo = " ".join(args)
            if _so_expansao(corpo):
                return "o eval executa o conteúdo de uma variável, que não dá para ler; bloqueado por segurança."
            return self.bash(corpo, agente, ctx.cwd, nivel + 1, opaco, ctx)
        if nome in ("source", ".") and not opaco and args:
            return self._script(args[0], ctx, agente, nivel)
        if nome == "enable" and any(a.startswith("-") and "f" in a for a in args):
            return "enable -f carrega um builtin de uma biblioteca que o gancho não lê; bloqueado por segurança."
        if nome == "hash" and any((a.startswith("-") and "p" in a) or "/" in a for a in args):
            return "hash -p troca o programa que roda com um nome; bloqueado por segurança."
        if nome in ("alias", "unalias"):
            for a in args:
                nome_alias, _, corpo = limpar(a).partition("=")
                if nome_alias.lower() in ("gh", "git") or re.search(r"(?<![\w.-])(gh|git)(?![\w.])|git-", corpo):
                    return f"{nome} com gh ou git troca o programa que o gancho confere; bloqueado por segurança."
        if nome == "alias":
            for a in args:
                if "=" in a:
                    motivo = self.bash(a.split("=", 1)[1], agente, ctx.cwd, nivel + 1, True, ctx)
                    if motivo:
                        return motivo
            return None
        if nome in INTERPRETADORES:
            return self._interpretador(nome, args, c, ctx)
        if nome in ("awk", "gawk", "mawk", "nawk", "sed", "gsed"):
            return self._sed_awk(nome, args, ctx)
        if nome == "curl":
            return self._curl(args, ctx)
        if nome == "wget":
            return self._wget(args, ctx)
        if nome in CLIENTES_HTTP and (ctx.host or HOST_API.search(" ".join(limpar(a) for a in args))):
            return f"chamada à API do GitHub pelo {nome} não é conferida pelo gancho; use o gh."
        if nome == "security" and any(re.search(r"github|^gh:", limpar(a)) for a in args):
            return "o token do GitHub guardado nas chaves do sistema não pode ser lido."
        if nome in GRAVAM_TODOS or nome in GRAVAM_DESTINO or nome in ("dd", "tar", "unzip", "bsdtar"):
            return self._grava(nome, args, ctx)
        if nome == "patch":
            arquivos = [alvo for op, alvo in c.redirecoes if op == "<"]
            arquivos += [args[k + 1] for k, a in enumerate(args[:-1]) if a in ("-i", "--input")]
            if not arquivos:
                return "o patch lê da entrada padrão e não dá para conferir; bloqueado por segurança."
            for arquivo in arquivos:
                motivo = self._patch_protegido(arquivo, ctx)
                if motivo:
                    return motivo
            return None
        if "/" in caminho and not opaco:
            return self._executavel(caminho, ctx, agente, nivel)
        return None

    def _executavel(self, caminho, ctx, agente, nivel):
        """Programa rodado pelo caminho (./x.sh): sem shebang ou com um shell no shebang, é script de shell."""
        conteudo = self.ler_arquivo(os.path.normpath(os.path.join(ctx.cwd or "", os.path.expanduser(limpar(caminho)))))
        if conteudo is not None:
            binario = conteudo.startswith("\x7fELF") or "\x00" in conteudo[:1024]
            primeira = conteudo.split("\n", 1)[0]
            outro = primeira.startswith("#!") and not re.search(r"(^#!|[/\s])(ba|z|da|k|fi)?sh(\s|$)", primeira)
            if binario or outro:
                if os.path.normpath(limpar(caminho)) in ctx.escritos:
                    return self._suspeito_ctx(ctx, f"o programa {caminho} é escrito e executado no mesmo comando")
                return None
        return self._script(caminho, ctx, agente, nivel)

    def _cd(self, nome, args, c, ctx):
        destino = next((a for a in args if not a.startswith("-")), None)
        if destino is not None and re.fullmatch(r"(\$HOME|\$\{HOME\})(/.*)?", limpar(destino)):
            destino = _home_como_til(limpar(destino))  # cd $HOME, cd "${HOME}/x": como cd ~
        if ctx.cwd is None:
            return
        if c.profundidade or c.pipeline or c.subst or nome != "cd":
            ctx.cwd = None  # cd dentro de subshell ou pushd/popd: a pasta dos comandos seguintes fica incerta
            return
        if destino is None:
            ctx.cwd = os.path.expanduser("~")
        elif ilegivel(destino) or destino == "-":
            ctx.cwd = None
        else:
            ctx.cwd = os.path.normpath(os.path.join(ctx.cwd, os.path.expanduser(destino)))

    def _grava(self, nome, args, ctx):
        posicionais = [a for a in args if not a.startswith("-")]
        alvos = []
        if nome == "dd":
            alvos = [a[3:] for a in args if a.startswith("of=")]
        elif nome in ("tar", "bsdtar"):
            alvos = [args[k + 1] for k, a in enumerate(args[:-1]) if a in ("-C", "--directory")]
            alvos += [a.split("=", 1)[1] for a in args if a.startswith("--directory=")]
        elif nome == "unzip":
            alvos = [args[k + 1] for k, a in enumerate(args[:-1]) if a == "-d"]
        elif nome in GRAVAM_TODOS or nome == "ln":
            alvos = posicionais
        else:
            alvos = posicionais[-1:]
            for k, a in enumerate(args):
                if a in ("-t", "--target-directory") and k + 1 < len(args):
                    alvos.append(args[k + 1])
                elif a.startswith("--target-directory="):
                    alvos.append(a.split("=", 1)[1])
        if any(self._protegido(a, ctx.cwd) for a in alvos):
            return self.MSG_PROTEGIDO
        if nome in GRAVAM_DESTINO and any(_nome_de_programa(limpar(a)) for a in posicionais):
            return self.MSG_PROTEGIDO  # cp gh ~/.local/bin/: o arquivo novo leva o nome da origem
        return None

    def _script(self, caminho, ctx, agente, nivel):
        if ilegivel(caminho):
            return self._suspeito_ctx(ctx, "o script vem de uma variável e não dá para ler")
        conteudo = self.ler_arquivo(os.path.normpath(os.path.join(ctx.cwd or "", os.path.expanduser(caminho))))
        if conteudo is not None:
            motivo = self.bash(conteudo, agente, ctx.cwd, nivel + 1)
            if motivo:
                return motivo
        self._gastar(len(ctx.limpo))
        escrito = os.path.normpath(limpar(caminho)) in ctx.escritos
        if conteudo is None or escrito or ctx.limpo.count(caminho) > 1:
            return self._suspeito_ctx(ctx, f"o script {caminho} não dá para ler antes de rodar")
        return None

    def _casca(self, args, c, ctx, agente, nivel, opaco, anexa):
        for k, a in enumerate(args):
            if re.match(r"^-[A-Za-z]*c[A-Za-z]*$", a):
                if k + 1 >= len(args):
                    if anexa:
                        return "o shell recebe o comando de fora (xargs) e não dá para conferir; bloqueado por segurança."
                    return None
                script = args[k + 1]
                if _so_expansao(script):
                    return "o shell executa o conteúdo de uma variável, que não dá para ler; bloqueado por segurança."
                return self.bash(script, agente, ctx.cwd, nivel + 1, opaco, ctx)
        if opaco:
            return None
        posicionais = [a for a in args if not a.startswith("-") and not a.startswith("+")]
        if posicionais:
            return self._script(posicionais[0], ctx, agente, nivel)
        entradas = [b for b, _ in c.heredocs] + c.herestrings
        for corpo in entradas:
            motivo = self.bash(corpo, agente, ctx.cwd, nivel + 1, False, ctx)
            if motivo:
                return motivo
        for op, alvo in c.redirecoes:
            if op == "<":
                return self._script(alvo, ctx, agente, nivel)
        if not entradas and c.pipeline:
            return self._suspeito_ctx(ctx, "o shell lê os comandos da entrada padrão")
        return None

    def _interpretador(self, nome, args, c, ctx):
        codigos = []
        posicionais = 0
        k = 0
        while k < len(args):
            a = args[k]
            if re.match(r"^-[A-Za-z]*[ceEr]$", a) or a in ("--eval", "--print", "--command", "-Command", "-p"):
                if k + 1 < len(args):
                    codigos.append(args[k + 1])
                k += 2
                continue
            if a == "eval" and nome == "deno" and k + 1 < len(args):
                codigos.append(args[k + 1])
                k += 2
                continue
            if nome == "perl" and re.match(r"^-[A-Za-z]*i", a):
                if any(self._protegido(x, ctx.cwd) for x in args if not x.startswith("-")):
                    return self.MSG_PROTEGIDO
            if not a.startswith("-"):
                posicionais += 1
                break  # o resto são argumentos do script
            k += 1
        codigos = [limpar(x) for x in codigos] + [b for b, _ in c.heredocs] + [limpar(h) for h in c.herestrings]
        msg_api = "chamada à API do GitHub por um interpretador não é conferida pelo gancho; use o gh."
        for codigo in codigos:
            if HOST_API.search(codigo):
                return msg_api
            motivo = self._suspeito(codigo, f"o código passado ao {nome} não dá para conferir")
            if motivo:
                return motivo
        if not codigos and not posicionais and c.pipeline:
            if ctx.host:
                return msg_api
            return self._suspeito_ctx(ctx, f"o {nome} lê o código da entrada padrão")
        return None

    def _sed_awk(self, nome, args, ctx):
        programas, arquivos = [], []
        k = 0
        em_lugar = False
        while k < len(args):
            a = args[k]
            if a in ("-e", "--expression", "-v") and k + 1 < len(args):
                if a != "-v":
                    programas.append(args[k + 1])
                k += 2
                continue
            if a.startswith("-i") or a.startswith("--in-place"):
                em_lugar = True
            elif not a.startswith("-"):
                if not programas and not any(x in ("-e", "--expression", "-f") for x in args):
                    programas.append(a)
                else:
                    arquivos.append(a)
            k += 1
        if nome in ("sed", "gsed") and em_lugar and any(self._protegido(a, ctx.cwd) for a in arquivos):
            return self.MSG_PROTEGIDO
        for p in programas:
            p = limpar(p)
            if nome.endswith("awk"):
                executa = re.search(r"system\s*\(|\|\s*\"|\"\s*\|", p)
            else:
                executa = re.search(r"(^|[;\n{}])\s*\d*e(\s|;|$)|s(.)(?:(?!\3).|\\.)*\3(?:(?!\3).|\\.)*\3[a-zA-Z0-9]*e",
                                    p)
            if executa:
                motivo = self._suspeito(p, f"o {nome} executa um comando que não dá para conferir")
                if motivo:
                    return motivo
        return None

    # curl e wget ---------------------------------------------------------------

    def _decidir_http(self, programa, escreve, autoriza, alvos, args, ctx):
        if not escreve:
            return None
        lido = " ".join(limpar(a) for a in args)
        if ctx.host or HOST_API.search(lido):
            return f"escrita na API do GitHub pelo {programa} não é conferida pelo gancho; use o gh."
        if re.search(r"graphql", lido, re.I):
            motivo = self._graphql(lido)
            if motivo:
                return motivo
        if autoriza and not any(re.match(r"https?://", a) for a in alvos if not ilegivel(a)):
            return f"escrita autenticada pelo {programa} num endereço que não dá para ler; bloqueada por segurança."
        return None

    def _curl(self, args, ctx):
        com_valor = {"-H", "--header", "-o", "--output", "-u", "--user", "-A", "--user-agent", "-e", "--referer",
                     "-b", "--cookie", "-c", "--cookie-jar", "-w", "--write-out", "-m", "--max-time", "--url",
                     "--connect-timeout", "-x", "--proxy", "--cacert", "-E", "--cert", "--key", "-r", "--range"}
        escreve, autoriza, alvos = False, False, []
        k = 0
        while k < len(args):
            a = limpar(args[k])
            prox = limpar(args[k + 1]) if k + 1 < len(args) else ""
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
                    alvos.append(args[k + 1] if k + 1 < len(args) else "")
                k += 2
                continue
            elif not a.startswith("-"):
                alvos.append(args[k])
            k += 1
        if any(limpar(a) in ("-n", "--netrc", "--oauth2-bearer") or limpar(a).startswith("--netrc") for a in args):
            autoriza = True
        return self._decidir_http("curl", escreve, autoriza, alvos, args, ctx)

    def _wget(self, args, ctx):
        lidos = [limpar(a) for a in args]
        escreve = any(re.match(r"^--(method|post-data|post-file|body-data|body-file|execute)(=|$)", a) or a == "-e"
                      for a in lidos)
        autoriza = any(re.search(r"authorization|token|bearer|--password|--http-password", a, re.I) for a in lidos)
        alvos = [a for a in args if not limpar(a).startswith("-")]
        return self._decidir_http("wget", escreve, autoriza, alvos, args, ctx)

    # git -----------------------------------------------------------------------

    def _git(self, args, ctx, opaco, anexa):
        pasta = ctx.cwd
        incerto = False
        i = 0
        while i < len(args) and args[i].startswith("-"):
            a = args[i]
            if a == "-C" and i + 1 < len(args):
                d = args[i + 1]
                pasta = None if ilegivel(d) else (os.path.join(pasta, d) if pasta else (d if os.path.isabs(d) else None))
                i += 2
            elif a == "-c" or (a.startswith("-c") and len(a) > 2):
                kv = args[i + 1] if a == "-c" and i + 1 < len(args) else a[2:]
                motivo = self._git_chave(kv, ctx, linha_de_comando=True)
                if motivo:
                    return motivo
                i += 2 if a == "-c" else 1
            elif a == "--config-env" or a.startswith("--config-env="):
                kv = a.split("=", 1)[1] if "=" in a else (args[i + 1] if i + 1 < len(args) else "")
                chave = kv.partition("=")[0]
                if ilegivel(kv) or GIT_CHAVES_PERIGOSAS.match(chave) or GIT_CHAVES_EXECUTAM.match(chave):
                    return ("git --config-env tira de uma variável o valor de uma chave que envia ou executa comando, "
                            "e o gancho não confere; bloqueado por segurança.")
                i += 1 if "=" in a else 2
            elif a in ("--git-dir", "--work-tree", "--namespace", "--exec-path") and i + 1 < len(args):
                incerto = incerto or a in ("--git-dir", "--work-tree")
                i += 2
            else:
                incerto = incerto or a.startswith(("--git-dir=", "--work-tree="))
                i += 1
        if i >= len(args):
            return "o git recebe o subcomando de fora (xargs) e não dá para conferir." if anexa else None
        sub, resto = args[i], args[i + 1:]
        if MARCA in sub:
            return "o subcomando do git vem de uma expansão do shell e não dá para conferir; bloqueado por segurança."
        if sub in ("checkout", "switch", "symbolic-ref", "worktree") or (
                sub == "branch" and any(a in ("-m", "-M", "-f", "--force") for a in resto)):
            nova = self._branch_criada(sub, resto)
            if nova is not None and pasta == ctx.cwd and not opaco:
                ctx.branch = nova
            else:
                ctx.git_mudou = True
                ctx.branch = None
        motivo = self._git_executa(sub, resto, ctx)
        if motivo:
            return motivo
        if sub in ("checkout", "restore") or sub == "apply" or sub == "am":
            motivo = self._git_arquivos(sub, resto, ctx)
            if motivo:
                return motivo
        if sub == "push" and ctx.config_incerta:
            return ("HOME ou XDG_CONFIG_HOME mudam a configuração que o git lê, e com ela o destino do envio; "
                    "bloqueado por segurança.")
        if sub == "push":
            if opaco:
                return "envio (git push) de dentro de outro comando não dá para conferir; bloqueado por segurança."
            conhecida = ctx.branch if pasta == ctx.cwd and not incerto else None
            return self._push(resto, pasta, incerto or (ctx.git_mudou and conhecida is None), conhecida)
        if sub == "subtree" and "push" in resto:
            posicionais = [a for a in resto if not a.startswith("-") and a != "push"]
            destino = posicionais[-1] if len(posicionais) >= 2 else None
            if opaco or ilegivel(destino) or self._e_principal(destino.split(":")[-1]):
                return f"git subtree push para a branch principal ({self.principal}) não é permitido."
            return None
        if sub in ("send-pack", "receive-pack"):
            return "git send-pack não é conferido pelo gancho; use git push."
        if (sub == "credential" and any(a in ("fill", "get") for a in resto)) or (
                sub.startswith("credential-") and "get" in resto):
            return "o token do GitHub não pode ser lido pelo git credential."
        if sub == "config":
            return self._git_config(resto, ctx)
        if sub == "remote":
            acao = next((a for a in resto if not a.startswith("-")), None)
            if acao is not None and (ilegivel(acao) or acao in ("add", "set-url", "rename")):
                return ("criar, renomear ou mudar o endereço de um remoto não é permitido: muda o repositório em que o "
                        "gh age.")
        if sub not in GIT_COMUNS and not opaco and not sub.startswith("-") and pasta:
            expansao = self._consultar("alias", self.resolver_alias_git, pasta, sub)
            if expansao and (expansao.startswith("!") or re.search(r"\bpush\b|send-pack|subtree", expansao)):
                return f"o alias do git '{sub}' executa um comando ou envia commits; o gancho não confere."
        return None

    @staticmethod
    def _branch_criada(sub, resto):
        """Nome da branch que o checkout -b/-B, o switch -c/-C ou o switch <nome> deixa como atual."""
        criar = {"checkout": ("-b", "-B"), "switch": ("-c", "-C", "--create", "--force-create")}.get(sub, ())
        for k, a in enumerate(resto):
            if a in criar and k + 1 < len(resto) and not ilegivel(resto[k + 1]):
                return resto[k + 1]
        if sub == "switch" and not any(a in ("-d", "--detach", "-") for a in resto):
            nomes = [a for a in resto if not a.startswith("-")]
            if len(nomes) == 1 and not ilegivel(nomes[0]):
                return nomes[0]
        return None

    def _git_chave(self, kv, ctx, linha_de_comando):
        """Uma chave do git -c ou do git config: alias e envio bloqueiam; as que executam têm o valor conferido."""
        chave, _, valor = kv.partition("=")
        if ilegivel(chave) or GIT_CHAVES_PERIGOSAS.match(chave):
            return "configuração de alias ou de envio do git não é conferida pelo gancho."
        if GIT_CHAVES_EXECUTAM.match(chave):
            return self._valor_executado(valor, ctx, f"git {chave}")
        return None

    def _git_executa(self, sub, resto, ctx):
        """Subcomandos do git que executam um comando passado na linha (rebase -x, bisect run, ...)."""
        comandos = []
        for k, a in enumerate(resto):
            prox = resto[k + 1] if k + 1 < len(resto) else None
            if sub == "rebase" and a in ("-x", "--exec") and prox is not None:
                comandos.append(prox)
            elif sub == "rebase" and a.startswith("--exec="):
                comandos.append(a.split("=", 1)[1])
            elif sub == "difftool" and a in ("-x", "--extcmd") and prox is not None:
                comandos.append(prox)
            elif sub == "difftool" and a.startswith("--extcmd="):
                comandos.append(a.split("=", 1)[1])
            elif sub == "filter-branch" and a.endswith("-filter") and prox is not None:
                comandos.append(prox)
            elif sub == "grep" and (a.startswith("-O") or a.startswith("--open-files-in-pager")):
                comandos.append(a.split("=", 1)[1] if "=" in a else a[2:])
            elif sub in ("ls-remote", "fetch", "clone", "push", "pull") and a.split("=", 1)[0] in (
                    "--upload-pack", "--receive-pack", "--exec"):
                # O git roda esse programa (do outro lado, mas pelo ssh ou localmente) como comando de shell.
                comandos.append(a.split("=", 1)[1] if "=" in a else (prox if prox is not None else ""))
            elif sub in ("ls-remote", "clone") and a == "-u" and prox is not None:
                comandos.append(prox)
        if sub == "bisect" and resto[:1] == ["run"]:
            comandos.append(" ".join(resto[1:]))
        if sub == "submodule" and "foreach" in resto:
            comandos.append(" ".join(resto[resto.index("foreach") + 1:]))
        for comando in comandos:
            motivo = self._valor_executado(comando, ctx, f"git {sub}")
            if motivo:
                return motivo
        return None

    def _git_arquivos(self, sub, resto, ctx):
        """git checkout/restore de outra versão e git apply/am sobre o gancho, o settings.json ou o .git."""
        if sub in ("apply", "am"):
            arquivos = [a for a in resto if not a.startswith("-")]
            if not arquivos:
                return "o patch lê da entrada padrão e não dá para conferir; bloqueado por segurança."
            for arquivo in arquivos:
                motivo = self._patch_protegido(arquivo, ctx)
                if motivo:
                    return motivo
            return None
        if "--" in resto:
            antes, caminhos = resto[:resto.index("--")], resto[resto.index("--") + 1:]
            fonte = [a for a in antes if not a.startswith("-")]
        else:
            posicionais = [a for a in resto if not a.startswith("-")]
            fonte, caminhos = (posicionais[:1], posicionais[1:]) if sub == "checkout" else ([], posicionais)
        if sub == "restore":
            fonte = [a for a in resto if a.startswith(("-s", "--source"))]
        if not fonte:
            return None  # sem outra versão: volta ao que está no índice
        for c in caminhos:
            n = os.path.normpath(limpar(c))
            if ilegivel(c) or n in (".", "..") or n.startswith(":") or self._protegido(c, ctx.cwd):
                return ("trazer de outra versão o gancho, o .claude/settings*.json ou o .git (ou a pasta que os "
                        "contém) não é permitido; peça ao dono do projeto.")
        return None

    def _git_config(self, resto, ctx):
        leitura = any(a in ("--get", "--get-all", "--get-regexp", "--list", "-l", "get", "list") for a in resto)
        for k, a in enumerate(resto):
            arquivo = resto[k + 1] if a in ("-f", "--file") and k + 1 < len(resto) else (
                a.split("=", 1)[1] if a.startswith("--file=") else None)
            if arquivo is not None and not leitura and self._protegido(arquivo, ctx.cwd):
                return self.MSG_PROTEGIDO
        posicionais = [a for a in resto if not a.startswith("-") and a not in ("set", "unset", "add")]
        chave = posicionais[0] if posicionais else ""
        if not leitura and (ilegivel(chave) or GIT_CHAVES_PERIGOSAS.match(chave)):
            return "mudar alias ou configuração de envio do git não é permitido; o gancho não confere o que ela faz."
        if not leitura and len(posicionais) > 1:
            return self._git_chave(f"{chave}={posicionais[1]}", ctx, linha_de_comando=False)
        return None

    def _push(self, args, pasta, incerto, conhecida=None):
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
        atual_incerta = ("a branch atual pode mudar no mesmo comando (checkout, cd, --git-dir); "
                         "informe o destino, como em git push origin <branch>.")
        if not refspecs:
            if conhecida is not None:
                return (f"envio direto para a branch principal ({self.principal}) não é permitido."
                        if self._e_principal(conhecida) else None)
            if incerto or pasta is None:
                return atual_incerta
            atual = self._consultar("branch", self.resolver_branch, pasta)
            if atual is None:
                return "não foi possível saber a branch atual; envio bloqueado por segurança."
            destino = self._consultar("push", self.resolver_push, pasta) or atual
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
            elif destino in ("HEAD", "@"):
                if conhecida is not None:
                    destino = conhecida
                elif incerto or pasta is None:
                    return atual_incerta
                else:
                    destino = self._consultar("branch", self.resolver_branch, pasta)
                if destino is None:
                    return "não foi possível saber a branch atual; envio bloqueado por segurança."
            if "*" in destino:
                return "refspec com curinga pode incluir a branch principal."
            if self._e_principal(destino):
                return f"envio direto para a branch principal ({self.principal}) não é permitido."
        return None

    # gh ------------------------------------------------------------------------

    def _gh(self, args, ctx, agente, opaco, anexa, local):
        repo = None
        posicionais = []
        j = 0
        while j < len(args):
            a = args[j]
            if a in ("-R", "--repo"):
                repo = args[j + 1] if j + 1 < len(args) else ""
                j += 2
                continue
            if a.startswith("--repo="):
                repo = a.split("=", 1)[1]
            elif a.startswith("-R") and len(a) > 2:
                repo = a[2:]
            elif not a.startswith("-") and len(posicionais) < 2:
                posicionais.append(a)
            j += 1
        grupo = posicionais[0] if posicionais else None
        sub = posicionais[1] if len(posicionais) > 1 else None
        if "pr" in args and args[args.index("pr") + 1:args.index("pr") + 2] == ["merge"]:
            grupo, sub = "pr", "merge"
        if grupo is None:
            return "o gh recebe o comando de fora (xargs) e não dá para conferir." if anexa else None
        if MARCA in grupo or (sub is not None and MARCA in sub and grupo in GH_SENSIVEIS):
            return "o subcomando do gh vem de uma expansão do shell e não dá para conferir; bloqueado por segurança."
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
        if (grupo == "pr" and sub == "checkout") or grupo == "co":
            ctx.git_mudou = True
        resto = args[args.index(sub) + 1:] if sub in args else []
        repo_git_incerto = repo is None and ctx.repo_git_incerto
        if repo_git_incerto and grupo != "api":
            leituras = LEITURAS_GH.get(grupo, set())
            if (grupo, sub) == ("pr", "merge") or (leituras is not None and sub not in leituras):
                return (f"com GIT_DIR ou GIT_WORK_TREE o 'gh {grupo}{' ' + sub if sub else ''}' pode agir em outro "
                        "repositório; informe o repositório com -R.")
        if grupo == "pr" and sub == "merge":
            if ctx.outro_host or "GH_HOST" in local:
                return "o merge vai para outro servidor do GitHub (GH_HOST) e não dá para conferir."
            return self._pr_merge(args, agente, ctx, repo)  # sem -R, o merge() nega
        if grupo in ("pr", "issue") and sub == "edit":
            return self._edit(resto, grupo)
        if grupo in ("pr", "issue") and sub == "comment" and any(
                re.match(r"^--(edit|delete)-last", a) for a in resto):
            return "editar ou apagar comentário não é permitido: um veredito publicado não muda."
        if grupo == "label" and sub in ("delete", "edit"):
            nome = next((a for a in resto if not a.startswith("-")), None)
            if ilegivel(nome) or de_risco(nome):
                return f"apagar ou editar a etiqueta '{limpar(nome or '')}' não é permitido: etiqueta que segura o merge é só do dono."
            return None
        if grupo == "auth" and (sub in ("token", "git-credential") or (sub == "status" and any(
                a in ("-t", "--show-token") for a in args))):
            return "o token do GitHub não pode sair do gh; o gancho só confere o que passa pelo gh."
        if grupo == "alias" and sub in ("set", "import"):
            return "criar alias do gh não é permitido: o gancho não confere o que o alias executa."
        if grupo == "repo" and sub == "set-default" and not any(a in ("-v", "--view") for a in resto):
            return "mudar o repositório padrão do gh não é permitido: muda o repositório em que o gh pr merge age."
        if grupo == "repo" and sub == "sync":
            return self._repo_sync(resto)
        if grupo == "repo" and sub in ("edit", "rename") and any(
                re.match(r"^--(enable-auto-merge|default-branch)", a) for a in resto):
            return "mudar o auto-merge ou a branch padrão do repositório não é permitido; é do dono do projeto."
        if grupo == "api":
            return self._api(args[args.index("api") + 1:], ctx, repo_git_incerto)
        return None

    def _pr_merge(self, args, agente, ctx, repo):
        i = args.index("pr")
        com_valor = {"-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--subject", "-A", "--author-email",
                     "--match-head-commit"}
        seletor = None
        resto = args[:i] + args[i + 2:]
        j = 0
        while j < len(resto):
            a = resto[j]
            if a in com_valor:
                j += 2
                continue
            if not a.startswith("-") and seletor is None:
                seletor = a
            j += 1
        return self.merge(agente, seletor, repo, ctx.cwd)

    def _edit(self, args, grupo):
        base = None
        remover = []
        j = 0
        while j < len(args):
            a = args[j]
            prox = args[j + 1] if j + 1 < len(args) else None
            if a in ("--base", "-B"):
                base = prox if prox is not None else MARCA
                j += 2
                continue
            if a.startswith("--base="):
                base = a.split("=", 1)[1]
            elif a.startswith("-B") and len(a) > 2:
                base = a[2:]
            elif a == "--remove-label":
                remover += (prox or MARCA).split(",")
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
                return f"remover a etiqueta '{e.strip()}' não é permitido: etiqueta que segura o merge é só do dono."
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
        if branch is None or ilegivel(branch) or self._e_principal(branch):
            return "gh repo sync num repositório remoto escreve na branch principal; não é permitido."
        return None

    def _api(self, args, ctx, repo_git_incerto=False):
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
        e = re.sub(MARCA + r"\{(owner|repo|branch)\}", r"{\1}", endpoint)  # marcadores do próprio gh
        e = unquote(e)
        e = re.sub(r"^https?://[^/]+/(api/v3/)?", "", e).split("?", 1)[0]
        e = re.sub(r"/+", "/", e).strip("/")
        e = posixpath.normpath(e) if e else e
        if re.fullmatch(r"(.*/)?graphql", e, re.I):
            valores = [v for vs in campos.values() for v in vs]
            if entrada or any(v is None or MARCA in v for v in valores) or any(MARCA in k for k in campos):
                return ("consulta GraphQL lida de arquivo, da entrada padrão ou com expansão do shell não dá para "
                        "conferir; passe a consulta literal com -f query='...'.")
            return self._graphql(" ".join(f"{k}={v}" for k, vs in campos.items() for v in vs))
        if re.search(r"(^|/)merges?($|/|-)", e, re.I):
            return "merge pela API do GitHub não tem a branch de destino conferida; use gh pr merge."
        metodo = limpar(metodo or ("POST" if campos or entrada else "GET")).upper()
        if metodo in ("GET", "HEAD"):
            return None
        if repo_git_incerto and re.search(r"\{(owner|repo)\}|(^|/):(owner|repo)(/|$)", e):
            return ("com GIT_DIR ou GIT_WORK_TREE o {owner}/{repo} do gh api pode ser outro repositório; "
                    "escreva o endereço com o dono e o nome.")
        if "{branch}" in e:
            atual = self._consultar("branch", self.resolver_branch, ctx.cwd) if ctx.cwd and not ctx.git_mudou else None
            if atual is None:
                return "não foi possível saber a branch atual para o {branch} da API; bloqueado por segurança."
            e = e.replace("{branch}", atual)
        if ilegivel(e) or not e:
            return "o endereço da API vem de uma variável e não dá para conferir uma escrita; bloqueado por segurança."

        def campo(nome):
            vs = campos.get(nome)
            return vs[-1] if vs else None

        def algum_principal(nome):
            return any(ilegivel(v) or self._e_principal(v) for v in campos.get(nome, []))

        if re.fullmatch(r"repos/[^/]+/[^/]+", e):
            if entrada or any(k in campos for k in ("allow_auto_merge", "default_branch")):
                return "mudar o auto-merge ou a branch padrão do repositório pela API não é permitido."
            return None
        if re.search(r"(^|/)contents(/|$)", e):
            branch = campo("branch")
            if entrada or ilegivel(branch) or algum_principal("branch") or self._e_principal(branch):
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
            if self._e_principal(m.group(2)) or entrada or algum_principal("new_name") or algum_principal("name"):
                return f"mudar a branch principal ({self.principal}) ou a proteção dela pela API não é permitido."
            return None
        if re.search(r"(^|/)rulesets(/|$)", e):
            return "mudar as regras do repositório (rulesets) pela API não é permitido."
        if re.search(r"(^|/)issues/comments/[^/]+$", e):
            return "editar ou apagar comentário pela API não é permitido: um veredito publicado não muda."
        m = re.search(r"(^|/)issues/[^/]+/labels(/(.+))?$", e)
        if m:
            nome = m.group(3)
            if metodo == "POST":
                return None
            if metodo == "DELETE" and nome and not de_risco(nome):
                return None
            return "remover ou substituir etiquetas pela API pode tirar uma etiqueta que segura o merge, que é só do dono."
        m = re.search(r"(^|/)labels/(.+)$", e)
        if m and not re.search(r"(^|/)issues/", e):
            if de_risco(m.group(2)):
                return f"apagar ou editar a etiqueta '{m.group(2)}' não é permitido: etiqueta que segura o merge é só do dono."
            return None
        if re.search(r"(^|/)issues/[^/]+$", e):
            if entrada or any(k.startswith("labels") for k in campos):
                return "substituir as etiquetas de uma issue pela API pode tirar uma etiqueta que segura o merge, que é só do dono."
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
        nome_min = nome.lower()
        do_github = "github" in servidor.lower() or servidor.lower() in ("gh",) or \
            servidor.lower().startswith("gh_") or servidor.lower().endswith("_gh")
        for chave in ("command", "cmd", "script", "shell_command"):
            if isinstance(entrada.get(chave), str):
                motivo = self.bash(entrada[chave], agente, entrada.get("cwd") or cwd)
                if motivo:
                    return motivo
        if re.search(r"write|edit|create|move|delete|rename|save", nome_min):
            for chave in ("path", "file_path", "filePath", "destination", "source", "target"):
                v = entrada.get(chave)
                if isinstance(v, str) and self._protegido(v, cwd) and not do_github:
                    return self.MSG_PROTEGIDO
        dono, repo = entrada.get("owner"), entrada.get("repo")
        valido = r"[A-Za-z0-9][\w.-]*"
        repo_completo = f"{dono}/{repo}" if dono and repo else None
        if "merge" in nome_min:
            numero = entrada.get("pullNumber", entrada.get("pull_number", entrada.get("number")))
            if numero is None or not re.fullmatch(r"\d+", str(numero)):
                return "a ferramenta de merge sem um número de PR válido não dá para conferir; bloqueada por segurança."
            if not (isinstance(dono, str) and isinstance(repo, str) and re.fullmatch(valido, dono)
                    and re.fullmatch(valido, repo)):
                return "a ferramenta de merge sem dono e repositório válidos não dá para conferir; bloqueada por segurança."
            return self.merge(agente, str(numero), repo_completo, cwd)
        if nome == "update_pull_request":
            for chave, base in entrada.items():
                if "base" in chave.lower() and (not isinstance(base, str) or self._e_principal(base)):
                    return f"trocar a base de um PR para a branch principal ({self.principal}) não é permitido."
            return None
        if nome in ("create_or_update_file", "push_files", "delete_file"):
            branch = entrada.get("branch")
            if not isinstance(branch, str) or not branch or self._e_principal(branch):
                return (f"escrita de arquivo pela ferramenta {nome} na branch principal ({self.principal}) "
                        "ou sem branch não é permitida.")
            return None
        # Editar ou apagar comentário vale para qualquer servidor MCP, com qualquer nome (veredito e registro do plano
        # não mudam depois de publicados): pelo nome da ferramenta e pelos textos da entrada (API genérica, GraphQL).
        if _profundidade(entrada) > PROFUNDIDADE_MCP:
            return "entrada da ferramenta MCP aninhada demais para conferir; bloqueada por segurança."
        if self._mcp_muda_comentario(nome_min, entrada):
            return "editar ou apagar comentário não é permitido: um veredito publicado não muda."
        if not do_github:
            return None
        if nome in ("issue_write", "update_issue") and "labels" in entrada \
                and str(entrada.get("method", "update")).lower() != "create":
            novas = entrada.get("labels")
            if not isinstance(novas, list):
                return "as etiquetas novas não dão para ler; bloqueado por segurança."
            numero = entrada.get("issue_number", entrada.get("issueNumber"))
            atuais = self._consultar("etiquetas", self.resolver_etiquetas, numero, repo_completo, cwd)
            if atuais is None:
                return "não foi possível ler as etiquetas atuais da issue; bloqueado por segurança."
            tiradas = [e for e in atuais if de_risco(e) and e not in novas]
            if tiradas:
                return f"remover a etiqueta '{tiradas[0]}' não é permitido: etiqueta que segura o merge é só do dono."
            return None
        if "label" in nome_min:
            metodo = str(entrada.get("method") or entrada.get("action") or "").lower()
            remove = any(p in nome_min for p in ("remove", "delete", "update", "edit")) or \
                metodo in ("remove", "delete", "update", "edit")
            if not remove:
                return None
            nomes = []
            for chave in ("name", "label", "labels", "label_name", "labelName"):
                v = entrada.get(chave)
                nomes += v if isinstance(v, list) else ([v] if v is not None else [])
            if not nomes or any(not isinstance(n, str) or de_risco(n) for n in nomes):
                return "remover, apagar ou editar etiqueta que segura o merge não é permitido: ela é só do dono."
        return None

    @staticmethod
    def _mcp_muda_comentario(nome_min, entrada):
        textos = []  # chaves e valores, já sem codificação de URL (%2F, %252F), "./" e barras repetidas
        valores = []  # só os valores, na ordem da entrada
        # Criar comentário nunca é bloqueado pelo texto do corpo (que pode citar updateComment ou issues/comments).
        criacao = "comment" in nome_min and re.search(r"add|create|new|post", nome_min) is not None

        def juntar(v, prof=0):
            if prof > PROFUNDIDADE_MCP:
                return  # a entrada funda demais é bloqueada antes, em mcp()
            if isinstance(v, (str, int, float)) and not isinstance(v, bool):
                textos.append(_sem_codificacao(str(v)))
                valores.append(textos[-1])
            elif isinstance(v, dict):
                for k, x in v.items():
                    if criacao and str(k).lower() in CAMPOS_DE_TEXTO_LIVRE:
                        continue
                    textos.append(_sem_codificacao(str(k)))
                    juntar(x, prof + 1)
            elif isinstance(v, list):
                for x in v:
                    juntar(x, prof + 1)

        juntar(entrada)
        modos = {str(entrada.get(k) or "").lower() for k in ("method", "action", "operation", "mode", "verb")}
        muda = bool(modos & {"update", "edit", "delete", "remove", "patch", "put", "post"})
        if "comment" in nome_min and (re.search(r"update|edit|delete|remove|patch", nome_min) or muda):
            return True
        texto = "\n".join(textos)
        # GraphQL e Octokit (github-script e afins, em qualquer campo, como "script" ou "code").
        if re.search(r"\b(updateIssueComment|deleteIssueComment|updateComment|deleteComment)\b", texto, re.I):
            return True
        # Sem diferenciar maiúsculas: pega também requests.delete(...) e requests.patch(...) em código.
        muda = muda or re.search(r"\b(DELETE|PATCH|PUT|POST)\b", texto, re.I) is not None
        if not muda:
            return False
        if re.search(r"issues/comments(/|$|[\s\"'?#])|\bissues?[_-]comments?\b", texto, re.I | re.M):
            return True
        # Caminho dividido em campos ("issues" num, "comments" noutro, em qualquer ordem): os textos com forma de
        # caminho, juntos na ordem da entrada. Criar comentário (issues/<n>/comments) continua permitido; texto livre
        # (com espaço, como o corpo de um comentário) não conta.
        caminho = "/".join(t.strip("/") for t in valores if re.fullmatch(r"[\w{}.:~-]+(/[\w{}.:~-]+)*/?", t))
        caminho = re.sub(r"(^|/)issues/[^/]+/comments(?=/|$)", r"\1", caminho, flags=re.I)
        segmentos = {p.lower() for p in caminho.split("/")}
        return {"issues", "comments"} <= segmentos

    # Evento ------------------------------------------------------------------

    def avaliar(self, evento):
        self._trabalho = 0
        self._varridos = {}
        self._consultas = {}
        self._processos = 0
        self._fim = time.monotonic() + self.prazo_total
        _PRAZO[0] = self._fim
        ferramenta = evento.get("tool_name", "")
        entrada = evento.get("tool_input") or {}
        agente = evento.get("agent_type")
        cwd = evento.get("cwd") or os.getcwd()
        try:
            if ferramenta == "Bash":
                comando = entrada.get("command", "")
                if not isinstance(comando, str):
                    return "comando do Bash que não é texto; bloqueado por segurança."
                if len(comando) > TETO_COMANDO:
                    return (f"comando com mais de {TETO_COMANDO // 1024} KB não é conferido pelo gancho; grave o "
                            "texto num arquivo (Write) e passe o arquivo, por exemplo com --body-file.")
                decisao = self._merge_do_pr_final(comando, agente, cwd)
                if decisao is not SEGUE:
                    return decisao
                return self.bash(comando, agente, cwd)
            if ferramenta in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                caminho = entrada.get("file_path") or entrada.get("notebook_path") or entrada.get("path")
                if self._protegido(caminho, cwd):
                    return self.MSG_PROTEGIDO
                return None
            if ferramenta.startswith("mcp__"):
                return self.mcp(ferramenta, entrada, agente, cwd)
        except (Excesso, RecursionError):
            return ("comando complexo demais para conferir dentro do tempo do gancho (leitura, chamadas ao gh e "
                    "ao git ou prazo total); bloqueado por segurança.")
        return None


# Campos de texto livre de uma ferramenta MCP de criar comentário: a varredura de editar ou apagar não os lê.
CAMPOS_DE_TEXTO_LIVRE = {"body", "comment", "text", "message"}
PROFUNDIDADE_MCP = 8  # níveis de aninhamento da entrada de uma ferramenta MCP que o gancho lê


def _profundidade(v, prof=0):
    """Profundidade de aninhamento de dicionários e listas; para de contar logo depois do limite."""
    if prof > PROFUNDIDADE_MCP or not isinstance(v, (dict, list)):
        return prof
    filhos = v.values() if isinstance(v, dict) else v
    return max((_profundidade(x, prof + 1) for x in filhos), default=prof + 1)


def _sem_codificacao(texto):
    """Texto de uma entrada MCP sem a codificação de URL (repetida, como %252F) e com as barras repetidas juntas."""
    for _ in range(5):
        novo = unquote(texto)
        if novo == texto:
            break
        texto = novo
    texto = re.sub(r"/{2,}", "/", texto)
    for _ in range(5):
        novo = re.sub(r"(^|/)\./", r"\1", texto)
        if novo == texto:
            break
        texto = novo
    return texto


CONFERIDOS = ({"git", "gh", "eval", "source", ".", "alias", "curl", "wget", "security", "dd", "awk", "gawk",
               "mawk", "nawk", "sed", "gsed"}
              | CASCAS | INTERPRETADORES | CLIENTES_HTTP | GRAVAM_TODOS | GRAVAM_DESTINO)
PALAVRAS_DA_EXCECAO = re.compile(
    r"gh|git|mcp__|curl|wget|api|merge|push|label|risco|segurar|sens[ií]vel|graphql|token|\.claude|eval|bash|python|node|"
    r"perl|ruby|\bsh\b|base|contents|refs", re.I)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--branch-principal", required=True)
    p.add_argument("--podem-mesclar", default="")
    p.add_argument("--podem-mesclar-pr-final", default="")
    args = p.parse_args(argv)
    podem = [a for a in args.podem_mesclar.split(",") if a and a != "-"]
    podem_pr_final = [a for a in args.podem_mesclar_pr_final.split(",") if a and a != "-"]
    texto = ""
    try:
        texto = sys.stdin.read()
        evento = json.loads(texto)
        motivo = Avaliador(args.branch_principal, podem, podem_mesclar_pr_final=podem_pr_final).avaliar(evento)
    except Exception as erro:  # na dúvida, bloqueia o que parece merge, envio, etiqueta ou arquivo protegido
        if not texto or PALAVRAS_DA_EXCECAO.search(texto):
            motivo = f"erro no gancho ({erro.__class__.__name__}); bloqueado por segurança."
        else:
            return 0
    if motivo:
        print(f"Bloqueado pelo agent-core: {motivo}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
