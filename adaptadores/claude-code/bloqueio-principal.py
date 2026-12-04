#!/usr/bin/env python3
"""Gancho PreToolUse gerado pelo agent-core (adaptador do Claude Code).

Bloqueia, em qualquer sessão ou subagente do projeto:
- o merge de PR cuja branch de destino é a principal;
- o merge feito por um agente que não tem a permissão fazer-merge na ficha;
- o envio direto (git push) para a branch principal.

Na dúvida, bloqueia. Não é uma fronteira de segurança: a proteção de branch
no GitHub continua sendo a barreira definitiva.

Uso (no settings.json do projeto):
  python3 bloqueio-principal.py --branch-principal main --podem-mesclar orquestrador
Lê o evento do Claude Code na entrada padrão. Sai com 2 e o motivo na saída de
erro para bloquear; sai com 0 para deixar passar.
"""

import argparse
import json
import os
import re
import shlex
import subprocess
import sys

FERRAMENTA_MERGE_MCP = "mcp__github__merge_pull_request"
CASCAS = {"bash", "sh", "zsh"}
PREFIXOS = {"env", "command", "exec", "sudo", "nohup", "time"}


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


class Avaliador:
    def __init__(self, principal, podem_mesclar, resolver_base=base_do_pr, resolver_branch=branch_atual):
        self.principal = principal
        self.podem_mesclar = set(podem_mesclar)
        self.resolver_base = resolver_base
        self.resolver_branch = resolver_branch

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

    # Bash --------------------------------------------------------------------

    def bash(self, comando, agente, cwd):
        for trecho in re.split(r"&&|\|\||[;|\n]", comando):
            motivo = self._trecho(trecho.strip(), agente, cwd, 0)
            if motivo:
                return motivo
        return None

    def _trecho(self, trecho, agente, cwd, nivel):
        if not trecho:
            return None
        try:
            t = shlex.split(trecho)
        except ValueError:
            return self._heuristica(trecho)
        while t and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", t[0]) or t[0] in PREFIXOS):
            t = t[1:]
        if not t:
            return None
        nome = os.path.basename(t[0])
        if nome in CASCAS and "-c" in t:
            i = t.index("-c")
            if i + 1 < len(t):
                return self.bash(t[i + 1], agente, cwd)
        if nome == "git":
            return self._git(t[1:], cwd)
        if nome == "gh":
            return self._gh(t[1:], agente, cwd)
        return None

    def _heuristica(self, trecho):
        if re.search(r"\bgit\b.*\bpush\b", trecho) and re.search(rf"(^|[\s:/+]){re.escape(self.principal)}(\s|$)", trecho):
            return "não foi possível ler o comando, e ele parece enviar para a branch principal."
        if re.search(r"\bgh\b.*\bmerge\b", trecho):
            return "não foi possível ler o comando, e ele parece fazer merge."
        return None

    def _git(self, args, cwd):
        pasta = cwd
        i = 0
        while i < len(args) and args[i].startswith("-"):
            if args[i] == "-C" and i + 1 < len(args):
                pasta = os.path.join(pasta, args[i + 1])
                i += 2
            elif args[i] == "-c":
                i += 2
            else:
                i += 1
        if i >= len(args) or args[i] != "push":
            return None
        return self._push(args[i + 1:], pasta)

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
        refspecs = posicionais[1:]
        if not refspecs:
            atual = self.resolver_branch(pasta)
            if atual is None:
                return "não foi possível saber a branch atual; envio bloqueado por segurança."
            if atual == self.principal:
                return f"envio direto para a branch principal ({self.principal}) não é permitido."
            return None
        for r in refspecs:
            destino = r.lstrip("+")
            if ":" in destino:
                destino = destino.split(":", 1)[1]
            elif destino == "HEAD":
                destino = self.resolver_branch(pasta)
                if destino is None:
                    return "não foi possível saber a branch atual; envio bloqueado por segurança."
            if destino.startswith("refs/heads/"):
                destino = destino[len("refs/heads/"):]
            if destino == self.principal:
                return f"envio direto para a branch principal ({self.principal}) não é permitido."
        return None

    def _gh(self, args, agente, cwd):
        if args[:1] == ["api"] and any("/merge" in a for a in args):
            return "merge pela API do GitHub não tem a branch de destino conferida; use gh pr merge."
        if "pr" not in args:
            return None
        i = args.index("pr")
        if args[i + 1:i + 2] != ["merge"]:
            return None
        com_valor = {"-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--subject", "-A", "--author-email", "--match-head-commit"}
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

    # Evento ------------------------------------------------------------------

    def avaliar(self, evento):
        ferramenta = evento.get("tool_name", "")
        entrada = evento.get("tool_input") or {}
        agente = evento.get("agent_type")
        cwd = evento.get("cwd") or os.getcwd()
        if ferramenta == FERRAMENTA_MERGE_MCP:
            dono, repo, numero = entrada.get("owner"), entrada.get("repo"), entrada.get("pullNumber")
            repo_completo = f"{dono}/{repo}" if dono and repo else None
            return self.merge(agente, str(numero) if numero is not None else None, repo_completo, cwd)
        if ferramenta == "Bash":
            return self.bash(entrada.get("command", ""), agente, cwd)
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
    except Exception as erro:  # na dúvida, bloqueia o que parece merge ou envio
        if re.search(r"merge|push", texto):
            motivo = f"erro no gancho ({erro.__class__.__name__}); bloqueado por segurança."
        else:
            return 0
    if motivo:
        print(f"Bloqueado pelo agent-core: {motivo}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
