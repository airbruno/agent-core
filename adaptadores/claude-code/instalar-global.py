#!/usr/bin/env python3
"""Instala o gancho "ao vivo" nas configurações do usuário do Claude Code (modo global).

Para sessões que começam fora da pasta do projeto e por isso não leem o .claude/settings.json dele,
como a sessão na nuvem aberta com vários repositórios. Copia ao-vivo.py para
~/.claude/hooks/agent-core-ao-vivo.py e registra o gancho com --global nos mesmos eventos que o gerador
usa no projeto, sem mexer no resto do ~/.claude/settings.json. Rodar de novo atualiza; --remover tira.
O gancho só publica para projetos com "ao-vivo: sim" no config.md (docs/CONTRATO.md, "Canal ao vivo").

Uso (por exemplo, no script de setup do ambiente na nuvem):
  python3 adaptadores/claude-code/instalar-global.py [--pasta ~/.claude] [--remover]
"""

import argparse
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

ADAPTADOR = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("gerar_agent_core", ADAPTADOR / "gerar.py")
gerar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gerar)


def comando(pasta):
    return f'python3 "{pasta / "hooks" / gerar.NOME_GANCHO_AO_VIVO}" --global'


def instalar(pasta, remover=False):
    pasta = Path(pasta).expanduser().resolve()
    destino = pasta / "hooks" / gerar.NOME_GANCHO_AO_VIVO
    arquivo = pasta / "settings.json"
    dados = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.is_file() else {}
    hooks = dados.setdefault("hooks", {})
    for evento, matcher in gerar.EVENTOS_AO_VIVO.items():
        grupo = None
        if not remover:
            grupo = {"hooks": [{"type": "command", "command": comando(pasta), "timeout": gerar.TIMEOUT_AO_VIVO}]}
            if matcher:
                grupo = {"matcher": matcher, **grupo}
        gerar._trocar_gancho(hooks, evento, gerar.NOME_GANCHO_AO_VIVO, grupo)
    if not hooks:
        dados.pop("hooks", None)
    pasta.mkdir(parents=True, exist_ok=True)
    if remover:
        destino.unlink(missing_ok=True)
    else:
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ADAPTADOR / "ao-vivo.py", destino)
        os.chmod(destino, 0o755)
    tmp = arquivo.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, arquivo)
    return destino


def main(argv=None):
    p = argparse.ArgumentParser(description="Instala o gancho ao vivo do agent-core para o usuário.")
    p.add_argument("--pasta", default="~/.claude", help="pasta de configuração do Claude Code (padrão: ~/.claude)")
    p.add_argument("--remover", action="store_true", help="tira o gancho e o registro")
    args = p.parse_args(argv)
    destino = instalar(args.pasta, args.remover)
    print(f"ao vivo (global): {'removido de' if args.remover else 'instalado em'} {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
