#!/usr/bin/env python3
"""Gancho de início de sessão gerado pelo agent-core: garante a cópia local do vault.

Clona o repositório de conhecimento declarado no config.md em .vault/, na raiz
do projeto, quando a cópia não existe. Atualizar a cópia é tarefa do
bibliotecário de consulta, antes de ler.

Nunca impede a sessão de começar: em qualquer falha, avisa e segue.

Uso (no settings.json do projeto):
  python3 agent-core-vault.py --repositorio dono/repositorio
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

PASTA = ".vault"


def rodar(cmd, cwd):
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.SubprocessError) as erro:
        return subprocess.CompletedProcess(cmd, 1, "", str(erro))


def clonar(repositorio, destino, projeto):
    tentativas = []
    if shutil.which("gh"):
        tentativas.append(["gh", "repo", "clone", repositorio, str(destino), "--", "--quiet"])
    tentativas.append(["git", "clone", "--quiet", f"https://github.com/{repositorio}.git", str(destino)])
    erros = []
    for cmd in tentativas:
        r = rodar(cmd, projeto)
        if r.returncode == 0:
            return None
        erros.append(r.stderr.strip()[:200])
        if destino.exists():
            shutil.rmtree(destino)
    return " | ".join(erros)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--repositorio", required=True)
    args = p.parse_args(argv)
    projeto = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()
    destino = projeto / PASTA
    try:
        if (destino / ".git").exists():
            print(f"vault: cópia local em {PASTA}/ ({args.repositorio}).")
            return 0
        if destino.exists():
            print(f"vault: {PASTA}/ existe mas não é um repositório Git; não foi tocada.")
            return 0
        erro = clonar(args.repositorio, destino, projeto)
        if erro:
            print(f"vault: não foi possível clonar {args.repositorio} em {PASTA}/. {erro}")
        else:
            print(f"vault: {args.repositorio} clonado em {PASTA}/.")
    except Exception as erro:  # o gancho nunca barra a sessão
        print(f"vault: {erro}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
