#!/usr/bin/env python3
"""Liga o aviso ao dono no Telegram, na máquina do dono (docs/CONTRATO.md, seção "Aviso ao dono").

Faz, de uma vez, os passos que vêm depois de criar o bot no @BotFather:
1. pede o token do bot em entrada oculta e confere o bot no Telegram;
2. acha o chat id pela conversa com o bot (getUpdates). Antes, mande qualquer mensagem ao bot;
3. grava TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID nos segredos do Actions de cada repositório, pelo `gh`
   (o valor vai pela entrada padrão, nunca pela linha de comando);
4. em cada pasta de projeto com `config.md`, põe `aviso-dono: sim` no cabeçalho e roda o gerador;
5. manda uma mensagem de teste ao chat.

Não grava o token em arquivo, não o imprime e não faz commit nem PR: o PR com os arquivos gerados é seu.

Uso:
  python3 adaptadores/avisos/configurar.py <pasta-do-projeto>... [--repo dono/repo]... [--sem-teste]

Uma pasta sem `config.md` (como o próprio agent-core) só recebe os segredos. `--repo` grava os segredos num
repositório sem pasta local. Precisa do `gh` autenticado, com permissão de administrar os repositórios.
Só a biblioteca padrão, Python 3.11 ou mais novo.
"""

import argparse
import getpass
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

AGENT_CORE = Path(__file__).resolve().parent.parent.parent
GERADOR = AGENT_CORE / "adaptadores" / "claude-code" / "gerar.py"
TELEGRAM = "https://api.telegram.org"
RE_TOKEN = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{30,64}$")
RE_REPO = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
RE_REMOTO = re.compile(r"github\.com[:/]([A-Za-z0-9-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?$")


class Erro(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------
# Funções puras (testadas sem rede)

def token_valido(token):
    return bool(RE_TOKEN.match(token or ""))


def chats_privados(atualizacoes):
    """Os chats privados das atualizações do getUpdates, sem repetir: [(id, nome)]."""
    vistos, chats = set(), []
    for u in atualizacoes or []:
        for chave in ("message", "edited_message", "my_chat_member"):
            chat = ((u or {}).get(chave) or {}).get("chat") or {}
            if chat.get("type") != "private" or chat.get("id") in vistos:
                continue
            vistos.add(chat["id"])
            nome = " ".join(p for p in (chat.get("first_name"), chat.get("last_name")) if p)
            if chat.get("username"):
                nome = f"{nome} (@{chat['username']})".strip()
            chats.append((chat["id"], nome or "sem nome"))
    return chats


def ligar_aviso(texto_config):
    """O config.md com `aviso-dono: sim` no cabeçalho (do topo até a primeira linha em branco)."""
    cabecalho, sep, corpo = texto_config.partition("\n\n")
    linhas = cabecalho.rstrip("\n").split("\n")
    trocadas = [re.sub(r"^aviso-dono:.*$", "aviso-dono: sim", l) for l in linhas]
    if trocadas == linhas and not any(l.startswith("aviso-dono:") for l in linhas):
        trocadas.append("aviso-dono: sim")
    return "\n".join(trocadas) + (sep + corpo if sep else "\n")


def repo_do_remoto(url):
    m = RE_REMOTO.search((url or "").strip())
    return m.group(1) if m else None


def texto_teste(repos):
    return ("agent-core · aviso ao dono ligado.\n"
            f"Repositórios: {', '.join(repos)}.\n"
            "Esta é uma mensagem de teste: quando o trabalho depender de você, o aviso chega aqui.")


# ---------------------------------------------------------------------------------------------------------
# Rede e máquina

def telegram(token, metodo, dados=None, abrir=urllib.request.urlopen):
    """Chama a API do bot. Nunca põe o token numa mensagem de erro."""
    corpo = json.dumps(dados).encode("utf-8") if dados is not None else None
    req = urllib.request.Request(f"{TELEGRAM}/bot{token}/{metodo}", data=corpo,
                                 method="POST" if corpo else "GET", headers={"Content-Type": "application/json"})
    try:
        with abrir(req, timeout=20) as r:
            resposta = json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        if e.code in (401, 404):
            raise Erro("o Telegram recusou o token. Confira o token que o @BotFather mandou.") from None
        raise Erro(f"o Telegram respondeu HTTP {e.code} em {metodo}.") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise Erro(f"não consegui falar com o Telegram ({type(e).__name__}).") from None
    if not resposta.get("ok"):
        raise Erro(f"o Telegram recusou {metodo}.")
    return resposta.get("result")


def gh(*args, entrada=None):
    try:
        r = subprocess.run(["gh", *args], input=entrada, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise Erro("o `gh` não está instalado. Instale o GitHub CLI e rode `gh auth login`.") from None
    return r


def gravar_segredo(repo, nome, valor):
    r = gh("secret", "set", nome, "-R", repo, entrada=valor)
    if r.returncode != 0:
        raise Erro(f"{repo}: não consegui gravar {nome} ({r.stderr.strip()[:200]}).")


def tem_variavel_da_conta(repo):
    return gh("api", f"repos/{repo}/actions/variables/AGENT_CORE_CONTA_AGENTES").returncode == 0


def repo_da_pasta(pasta):
    r = subprocess.run(["git", "-C", str(pasta), "remote", "get-url", "origin"], capture_output=True, text=True)
    repo = repo_do_remoto(r.stdout) if r.returncode == 0 else None
    if not repo:
        raise Erro(f"{pasta}: não achei o repositório do GitHub no remoto `origin`.")
    return repo


def achar_chat(token, perguntar=input, saida=print):
    while True:
        chats = chats_privados(telegram(token, "getUpdates"))
        if len(chats) == 1:
            saida(f"Chat encontrado: {chats[0][1]}.")
            return chats[0][0]
        if len(chats) > 1:
            for i, (_, nome) in enumerate(chats, 1):
                saida(f"  {i}. {nome}")
            escolha = perguntar("Qual é o seu chat? Número: ").strip()
            if escolha.isdigit() and 1 <= int(escolha) <= len(chats):
                return chats[int(escolha) - 1][0]
            saida("Escolha inválida.")
            continue
        saida("Nenhuma conversa com o bot ainda. No Telegram, abra o bot e mande qualquer mensagem.")
        if perguntar("Depois de mandar, tecle Enter (ou 'sair'): ").strip().lower() == "sair":
            raise Erro("cancelado: sem chat do bot.")


def main(argv=None):
    p = argparse.ArgumentParser(description="Liga o aviso ao dono no Telegram, nos segredos e no config.md.")
    p.add_argument("pastas", nargs="*", help="pastas dos projetos (clones locais)")
    p.add_argument("--repo", action="append", default=[], help="dono/repo que só recebe os segredos")
    p.add_argument("--sem-teste", action="store_true", help="não manda a mensagem de teste")
    args = p.parse_args(argv)
    try:
        pastas = [Path(x).expanduser().resolve() for x in args.pastas]
        for pasta in pastas:
            if not pasta.is_dir():
                raise Erro(f"{pasta}: pasta não encontrada.")
        for repo in args.repo:
            if not RE_REPO.match(repo):
                raise Erro(f"--repo {repo!r}: use o formato dono/repo.")
        if not pastas and not args.repo:
            raise Erro("diga ao menos uma pasta de projeto ou um --repo.")
        if gh("auth", "status").returncode != 0:
            raise Erro("o `gh` não está autenticado. Rode `gh auth login`.")
        alvos = [(repo_da_pasta(pasta), pasta) for pasta in pastas] + [(repo, None) for repo in args.repo]

        token = getpass.getpass("Token do bot (o @BotFather mandou; não aparece ao digitar): ").strip()
        if not token_valido(token):
            raise Erro("isso não parece um token de bot (formato 123456:ABC...).")
        bot = telegram(token, "getMe")
        print(f"Bot: @{bot.get('username')}.")
        chat = str(achar_chat(token))

        for repo, pasta in alvos:
            gravar_segredo(repo, "TELEGRAM_BOT_TOKEN", token)
            gravar_segredo(repo, "TELEGRAM_CHAT_ID", chat)
            print(f"{repo}: segredos gravados.")
            if not tem_variavel_da_conta(repo):
                print(f"  Atenção: {repo} não tem a variável AGENT_CORE_CONTA_AGENTES; sem ela o aviso não age.")
            config = pasta / "config.md" if pasta else None
            if config and config.is_file():
                config.write_text(ligar_aviso(config.read_text(encoding="utf-8")), encoding="utf-8")
                r = subprocess.run([sys.executable, str(GERADOR), str(pasta)], capture_output=True, text=True)
                print(r.stdout.strip())
                if r.returncode != 0:
                    raise Erro(f"{pasta}: o gerador falhou: {r.stderr.strip()[:400]}")
                print(f"  {pasta}: `aviso-dono: sim` e arquivos gerados. Faça o commit e o PR (o merge é seu).")
            elif pasta:
                print(f"  {pasta}: sem config.md, só os segredos.")

        if not args.sem_teste:
            telegram(token, "sendMessage", {"chat_id": chat, "text": texto_teste([r for r, _ in alvos]),
                                            "disable_web_page_preview": True})
            print("Mensagem de teste enviada ao Telegram.")
    except Erro as e:
        print(f"Erro: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelado.", file=sys.stderr)
        return 1
    print("Pronto.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
