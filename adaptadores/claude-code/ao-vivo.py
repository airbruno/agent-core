#!/usr/bin/env python3
"""Gancho "ao vivo" gerado pelo agent-core: o estado da sessão para o Mission Control.

Registrado em vários eventos do Claude Code (início e fim da sessão, pedido do dono, início e fim de
cada subagente, toda ferramenta, aviso e fim de turno). A cada evento, atualiza o estado da sessão em
`.agent-core/ao-vivo/<sessão>.json` e, em segundo plano, publica esse estado num único comentário por
sessão, editado no lugar, na issue do projeto com a etiqueta `agent-core:ao-vivo` (criada na primeira
vez). O formato está no docs/CONTRATO.md, seção "Canal ao vivo".

Nunca atrapalha a sessão: não escreve nada na saída, sempre termina com 0 e, em qualquer falha (sem `gh`,
sem rede, sem permissão), só deixa de publicar. O envio roda num processo separado, com no máximo um
por sessão, e junta os eventos que chegam enquanto ele publica.

Uso (no settings.json do projeto, gerado pelo agent-core):
  python3 agent-core-ao-vivo.py            # gancho: lê o evento na entrada padrão
  python3 agent-core-ao-vivo.py --global   # gancho do usuário (instalar-global.py): acha o projeto
  python3 agent-core-ao-vivo.py --enviar <estado.json>

No modo global, o gancho fica nas configurações do usuário e vale para sessões que começam fora da
pasta do projeto, como a da nuvem aberta com vários repositórios, que começa na pasta acima deles e não
lê o settings.json do projeto. O projeto é o primeiro com "ao-vivo: sim" no config.md subindo da pasta
em que a sessão está; se não houver, o único com "ao-vivo: sim" entre as subpastas da pasta inicial. A
sessão fica presa ao primeiro projeto achado. Se a sessão começou dentro de um projeto com o canal
ligado, o modo global não faz nada: o gancho do projeto já publica.
"""

import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

VERSAO = 1
MARCADOR = "<!-- agent-core:ao-vivo -->"
ETIQUETA = "agent-core:ao-vivo"
TITULO_ISSUE = "Agentes ao vivo (Mission Control)"
PASTA = Path(".agent-core") / "ao-vivo"
FERRAMENTAS_AGENTE = {"Agent", "Task"}
MAX_EXECUCOES = 30
BATIMENTO_S = 30        # sem evento importante, publica no máximo a cada 30 s
JUNTAR_S = 1.5          # espera antes de publicar, para juntar eventos seguidos
ENVIO_TRAVADO_S = 120   # um envio que não terminou nesse tempo é dado como morto
TEMPO_GH_S = 20


def agora_iso(t=None):
    return datetime.fromtimestamp(time.time() if t is None else t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _curto(texto, n):
    texto = " ".join(str(texto or "").split())
    return texto if len(texto) <= n else texto[: n - 1] + "…"


_RE_MAE = re.compile(r"[Ii]ssue m[ãa]e:?\s*#(\d+)")
_RE_NUMERO = re.compile(r"#(\d+)")


def estado_novo(sessao, t):
    return {
        "v": VERSAO, "sessao": sessao[:8], "papel": "sessao", "estado": "rodando", "motivo": None,
        "feature": None, "maquina": "nuvem" if os.environ.get("CLAUDE_CODE_REMOTE") else "local",
        "inicio": agora_iso(t), "atualizado": agora_iso(t), "ferramentas": {}, "falhas": 0,
        "ultima": None, "agentes": [], "tokens": None,
        # Só locais (não publicados):
        "_versao": 0, "_enviada": 0, "_enviadoEm": 0, "_enviando": 0, "_comentario": None,
        "_transcricao": None,
    }


def _execucao(estado, id_):
    return next((a for a in estado["agentes"] if a.get("_id") == id_), None)


def _rodando(estado, tipo=None):
    return [a for a in estado["agentes"] if a["estado"] == "rodando" and (tipo is None or a["agente"] == tipo)]


def _resposta(resposta):
    """O resultado do subagente: dict com totalTokens, totalToolUseCount, status... quando a plataforma os dá."""
    if isinstance(resposta, dict):
        return resposta
    if isinstance(resposta, list) and resposta and isinstance(resposta[0], dict):
        return resposta[0]
    return {}


def aplicar(estado, ev, t):
    """Aplica um evento do Claude Code ao estado. Devolve True quando a mudança deve sair logo."""
    nome = ev.get("hook_event_name", "")
    estado["atualizado"] = agora_iso(t)
    if ev.get("transcript_path"):
        estado["_transcricao"] = ev["transcript_path"]

    if nome == "SessionStart":
        estado["estado"] = "rodando" if ev.get("source") in {"resume", "compact"} else "ocioso"
        estado["motivo"] = None
        return True

    if nome == "UserPromptSubmit":
        prompt = str(ev.get("prompt") or "")
        if re.match(r"\s*(/feature\b|<command-name>/feature)", prompt):
            estado["papel"] = "orquestrador"
        # Subagente em primeiro plano não sobrevive a um pedido novo: se ficou "rodando", foi interrompido.
        for a in _rodando(estado):
            if not a.get("_fundo"):
                a["estado"], a["fim"] = "interrompido", agora_iso(t)
        estado["estado"], estado["motivo"] = "rodando", None
        return True

    if nome in {"PreToolUse", "PostToolUse"} and ev.get("tool_name") in FERRAMENTAS_AGENTE:
        entrada = ev.get("tool_input") or {}
        id_ = str(ev.get("tool_use_id") or "")[-12:] or f"t{int(t * 1000)}"
        if nome == "PreToolUse":
            texto = f"{entrada.get('description', '')} {entrada.get('prompt', '')}"
            mae = _RE_MAE.search(texto)
            if mae and not estado["feature"]:
                estado["feature"] = int(mae.group(1))
            alvo = _RE_NUMERO.search(str(entrada.get("description", ""))) or _RE_NUMERO.search(str(entrada.get("prompt", "")))
            estado["agentes"].append({
                "_id": id_, "agente": _curto(entrada.get("subagent_type") or "general-purpose", 60),
                "descricao": _curto(entrada.get("description"), 80), "alvo": f"#{alvo.group(1)}" if alvo else None,
                "inicio": agora_iso(t), "fim": None, "estado": "rodando", "ferramentas": 0, "ultimaFerramenta": None,
                "tokens": None, "_fundo": bool(entrada.get("run_in_background")),
            })
            del estado["agentes"][:-MAX_EXECUCOES]
            estado["estado"], estado["motivo"] = "rodando", None
            return True
        a = _execucao(estado, id_)
        r = _resposta(ev.get("tool_response"))
        status = str(r.get("status") or "")
        if a and not ("async" in status or a.get("_fundo")):
            a["estado"] = "falhou" if status in {"error", "failed"} or r.get("is_error") else "concluido"
            a["fim"] = agora_iso(t)
        if a:
            if isinstance(r.get("totalTokens"), int):
                a["tokens"] = r["totalTokens"]
            if isinstance(r.get("totalToolUseCount"), int):
                a["ferramentas"] = r["totalToolUseCount"]
            if r.get("agentId"):
                a["_agente_id"] = str(r["agentId"])
        return True

    if nome == "SubagentStop":
        tipo = ev.get("agent_type")
        aid = str(ev.get("agent_id") or "")
        a = next((x for x in _rodando(estado) if aid and x.get("_agente_id") == aid), None)
        if not a:
            candidatos = _rodando(estado, tipo) if tipo else []
            a = candidatos[0] if candidatos else None
        if a:
            a["estado"], a["fim"] = "concluido", agora_iso(t)
        return True

    if nome == "PostToolUse":
        ferramenta = _curto(ev.get("tool_name") or "?", 60)
        estado["ferramentas"][ferramenta] = estado["ferramentas"].get(ferramenta, 0) + 1
        r = ev.get("tool_response")
        if isinstance(r, dict) and (r.get("is_error") or r.get("error")):
            estado["falhas"] += 1
        tipo = ev.get("agent_type")
        dono = None
        if tipo:
            candidatos = _rodando(estado, tipo)
            dono = candidatos[0] if len(candidatos) == 1 else None
        if dono:
            dono["ferramentas"] = (dono.get("ferramentas") or 0) + 1
            dono["ultimaFerramenta"] = ferramenta
        estado["ultima"] = {"ferramenta": ferramenta, "quando": agora_iso(t), "agente": dono["agente"] if dono else (tipo or None)}
        if estado["estado"] != "rodando":
            estado["estado"], estado["motivo"] = "rodando", None
            return True
        return False

    if nome == "Notification":
        tipo = str(ev.get("notification_type") or "")
        mensagem = str(ev.get("message") or "")
        if tipo == "idle_prompt" or "waiting for your input" in mensagem.lower():
            estado["estado"] = "ocioso"
        else:
            estado["estado"] = "esperando-voce"
        estado["motivo"] = _curto(mensagem, 120) or None
        return True

    if nome == "Stop":
        for a in _rodando(estado):
            if not a.get("_fundo"):
                a["estado"], a["fim"] = "interrompido", agora_iso(t)
        estado["estado"], estado["motivo"] = "ocioso", None
        return True

    if nome == "SessionEnd":
        for a in _rodando(estado):
            a["estado"], a["fim"] = "interrompido", agora_iso(t)
        estado["estado"], estado["motivo"] = "encerrada", _curto(ev.get("reason"), 60) or None
        return True

    return False


def publico(estado):
    """O que vai para o GitHub: sem os campos locais (prefixo `_`)."""
    limpo = {k: v for k, v in estado.items() if not k.startswith("_")}
    limpo["agentes"] = [{k: v for k, v in a.items() if not k.startswith("_")} for a in estado["agentes"]]
    return limpo


def corpo_do_comentario(estado):
    p = publico(estado)
    rodando = [a["agente"] for a in p["agentes"] if a["estado"] == "rodando"]
    resumo = f"**Sessão `{p['sessao']}`** · {p['papel']} · {p['estado']}"
    if rodando:
        resumo += f" · rodando: {', '.join(rodando)}"
    return (f"{MARCADOR}\n{resumo}\n\nAtualizado em {p['atualizado']} pelo gancho do agent-core; "
            "lido pelo Mission Control. Não edite.\n\n```json\n"
            + json.dumps(p, ensure_ascii=False, separators=(",", ":")) + "\n```\n")


def repo_do_remoto(url):
    """`dono/repo` do remoto do Git (github.com por HTTPS ou SSH, ou o proxy local das sessões na nuvem)."""
    url = str(url or "").strip()
    m = (re.search(r"github\.com[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url)
         or re.search(r"/git/([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url))
    return f"{m.group(1)}/{m.group(2)}" if m else None


def tokens_da_transcricao(caminho):
    """Soma o uso de tokens das respostas do modelo na transcrição da sessão principal (JSONL)."""
    vistos, soma = set(), {"entrada": 0, "saida": 0, "cache": 0}
    try:
        with open(caminho, encoding="utf-8") as f:
            for linha in f:
                if '"usage"' not in linha:
                    continue
                try:
                    item = json.loads(linha)
                except ValueError:
                    continue
                msg = item.get("message") if isinstance(item, dict) else None
                uso = msg.get("usage") if isinstance(msg, dict) else None
                if not isinstance(uso, dict):
                    continue
                chave = msg.get("id") or item.get("uuid")
                if chave in vistos:
                    continue
                vistos.add(chave)
                soma["entrada"] += int(uso.get("input_tokens") or 0)
                soma["saida"] += int(uso.get("output_tokens") or 0)
                soma["cache"] += int(uso.get("cache_read_input_tokens") or 0) + int(uso.get("cache_creation_input_tokens") or 0)
    except (OSError, ValueError, TypeError):
        return None
    return soma if vistos else None


# E/S ---------------------------------------------------------------------------


def projeto():
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())


_RE_AO_VIVO = re.compile(r"^ao-vivo:[ \t]*sim[ \t]*$", re.M)
PINOS = Path(tempfile.gettempdir()) / "agent-core-ao-vivo"


def tem_ao_vivo(pasta):
    try:
        return bool(_RE_AO_VIVO.search((Path(pasta) / "config.md").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return False


def projeto_global(ev, base=None, pinos=None):
    """O projeto de uma sessão no modo global, ou None (o gancho do projeto já publica, ou não há projeto)."""
    base = Path(base or projeto())
    if tem_ao_vivo(base):
        return None
    sessao = re.sub(r"[^\w-]", "", str(ev.get("session_id") or ""))
    if not sessao:
        return None
    pino = Path(pinos or PINOS) / f"{sessao}.txt"
    try:
        preso = Path(pino.read_text(encoding="utf-8").strip())
        if tem_ao_vivo(preso):
            return preso
    except (OSError, ValueError):
        pass
    achado = None
    atual = Path(ev.get("cwd") or base)
    for pasta in [atual, *atual.parents]:
        if tem_ao_vivo(pasta):
            achado = pasta
            break
    if achado is None:
        try:
            candidatos = [d for d in sorted(base.iterdir()) if d.is_dir() and tem_ao_vivo(d)]
        except OSError:
            candidatos = []
        achado = candidatos[0] if len(candidatos) == 1 else None
    if achado is not None:
        try:
            pino.parent.mkdir(parents=True, exist_ok=True)
            pino.write_text(str(achado), encoding="utf-8")
        except OSError:
            pass
    return achado


@contextmanager
def travado(caminho):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho.with_suffix(".trava"), "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def ler_estado(caminho):
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def gravar_estado(caminho, estado):
    tmp = caminho.with_suffix(".tmp")
    tmp.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, caminho)


def gancho(ev, pasta=None, t=None, disparar=None, modo_global=False):
    sessao = re.sub(r"[^\w-]", "", str(ev.get("session_id") or ""))
    if not sessao:
        return
    t = time.time() if t is None else t
    if pasta is None:
        raiz = projeto_global(ev) if modo_global else projeto()
        if raiz is None:
            return
        pasta = raiz / PASTA
    caminho = pasta / f"{sessao}.json"
    disparar_envio = False
    with travado(caminho):
        estado = ler_estado(caminho) or estado_novo(sessao, t)
        importante = aplicar(estado, ev, t)
        if importante or t - estado.get("_enviadoEm", 0) >= BATIMENTO_S:
            estado["_versao"] += 1
            if not estado.get("_enviando") or t - estado["_enviando"] > ENVIO_TRAVADO_S:
                estado["_enviando"] = t
                disparar_envio = True
        gravar_estado(caminho, estado)
    if disparar_envio:
        (disparar or disparar_processo)(caminho)


def disparar_processo(caminho):
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "--enviar", str(caminho)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, cwd=str(raiz_do_estado(caminho)))


def gh(args, entrada=None):
    r = subprocess.run(["gh", "api", *args], input=entrada, capture_output=True, text=True, timeout=TEMPO_GH_S)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout) if r.stdout.strip() else {}
    except ValueError:
        return None


def raiz_do_estado(caminho):
    """A pasta do projeto a partir de <projeto>/.agent-core/ao-vivo/<sessão>.json."""
    return Path(caminho).resolve().parents[2]


def descobrir_repo(raiz):
    r = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True, timeout=10, cwd=str(raiz))
    return repo_do_remoto(r.stdout) if r.returncode == 0 else None


def issue_do_canal(repo, pasta):
    """A issue aberta mais antiga com a etiqueta; sem ela, cria (a etiqueta é criada junto)."""
    guardada = pasta / "issue.json"
    dados = ler_estado(guardada) or {}
    if dados.get("repo") == repo and dados.get("numero"):
        return dados["numero"]
    achadas = gh([f"repos/{repo}/issues?labels={ETIQUETA}&state=open&sort=created&direction=asc&per_page=1"])
    if achadas is None:
        return None
    if achadas:
        numero = achadas[0]["number"]
    else:
        corpo = ("Canal ao vivo do agent-core: cada sessão do Claude Code publica aqui um comentário com o "
                 "estado dela, editado no lugar, e o Mission Control lê. Pode silenciar as notificações "
                 "desta issue. Não feche nem edite.")
        criada = gh([f"repos/{repo}/issues", "-X", "POST", "--input", "-"],
                    json.dumps({"title": TITULO_ISSUE, "body": corpo, "labels": [ETIQUETA]}))
        if not criada:
            return None
        numero = criada["number"]
    gravar_estado(guardada, {"repo": repo, "numero": numero})
    return numero


def comentario_da_sessao(repo, numero, sessao, t=None):
    """O comentário que esta sessão já publicou (o estado local some quando a máquina da nuvem reinicia)."""
    desde = agora_iso((t or time.time()) - 24 * 3600)
    lista = gh([f"repos/{repo}/issues/{numero}/comments?since={desde}&per_page=100"])
    titulo = f"**Sessão `{sessao}`**"
    achados = [c for c in (lista or []) if isinstance(c, dict) and MARCADOR in (c.get("body") or "") and titulo in (c.get("body") or "")]
    return achados[-1].get("id") if achados else None


def publicar(repo, numero, comentario, corpo, sessao=None):
    dados = json.dumps({"body": corpo})
    if not comentario and sessao:
        comentario = comentario_da_sessao(repo, numero, sessao)
    if comentario:
        r = gh([f"repos/{repo}/issues/comments/{comentario}", "-X", "PATCH", "--input", "-"], dados)
        if r is not None:
            return comentario
    r = gh([f"repos/{repo}/issues/{numero}/comments", "-X", "POST", "--input", "-"], dados)
    return r.get("id") if r else None


def enviar(caminho):
    caminho = Path(caminho)
    if ler_estado(caminho) is None:  # nada a publicar: nem toca a rede
        return
    if not shutil.which("gh"):
        with travado(caminho):
            estado = ler_estado(caminho)
            if estado:
                estado["_enviando"] = 0
                gravar_estado(caminho, estado)
        return
    repo = descobrir_repo(raiz_do_estado(caminho))
    numero = issue_do_canal(repo, caminho.parent) if repo else None
    while True:
        time.sleep(JUNTAR_S)
        with travado(caminho):
            estado = ler_estado(caminho)
            if not estado or not numero or estado["_versao"] == estado["_enviada"]:
                if estado:
                    estado["_enviando"] = 0
                    gravar_estado(caminho, estado)
                return
            versao, comentario = estado["_versao"], estado.get("_comentario")
            transcricao = estado.get("_transcricao")
            if transcricao and estado["estado"] in {"ocioso", "encerrada", "esperando-voce"}:
                estado["tokens"] = tokens_da_transcricao(transcricao) or estado.get("tokens")
            corpo = corpo_do_comentario(estado)
        novo = publicar(repo, numero, comentario, corpo, publico(estado)["sessao"])
        with travado(caminho):
            estado = ler_estado(caminho)
            if not estado:
                return
            estado["_enviadoEm"] = time.time()
            if novo:
                estado["_comentario"] = novo
                estado["_enviada"] = versao
            else:
                estado["_enviando"] = 0  # falhou: o próximo evento tenta de novo
                gravar_estado(caminho, estado)
                return
            gravar_estado(caminho, estado)


def main(argv):
    try:
        if len(argv) == 2 and argv[0] == "--enviar":
            enviar(argv[1])
        else:
            gancho(json.load(sys.stdin), modo_global=argv[:1] == ["--global"])
    except Exception:  # noqa: BLE001 - o gancho nunca derruba a sessão
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
