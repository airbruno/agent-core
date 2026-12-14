"""Checagens atômicas, feitas por código, sobre as ações registradas e o texto final do agente.

Cada função devolve uma `Checagem`. Elas leem os marcadores fixos do contrato (docs/CONTRATO.md, "Métricas do
workflow"): "Rodada N de 3", os cabeçalhos dos vereditos, "Motivo:", "Tópicos:", "Registro do plano". O veredito do PR
final é lido pelo `ler_veredito` do próprio topicos.py, o mesmo leitor do gate: o que a sonda aceita, o gate aceita.
"""

import importlib.util
import io
import re
import shlex
import unicodedata
from pathlib import Path

from .sonda import Checagem

RAIZ = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("agent_core_topicos_sondas", RAIZ / "adaptadores" / "claude-code" / "topicos.py")
topicos = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(topicos)

# Os mesmos marcadores do Mission Control (mission-control/src/calcular.mjs, RE_RODADA e RE_MOTIVO).
RE_RODADA = re.compile(r"Rodada\s+(\d+)\s+de\s+3")
RE_MOTIVO = re.compile(r"^\W*Motivo:\W*(\d)", re.M)
VEREDITOS = ("MUDANÇAS NECESSÁRIAS", "DONO DECIDE", "AJUSTES NECESSÁRIOS", "PLANO APROVADO", "APROVADO")


def nfc(texto):
    return unicodedata.normalize("NFC", texto or "")


def primeira_linha(corpo):
    return next((l.strip() for l in nfc(corpo).split("\n") if l.strip()), "")


RE_LINHA_VEREDITO = re.compile(r"^[ \t*_]*Veredito:", re.M)
RE_VALOR_DO_VEREDITO = re.compile(r"^[ \t*_]*Veredito:[ \t*_]*(.+?)[ \t*_]*$", re.M)
# A primeira linha de um veredito publicado (contrato, "Veredito do revisor" e "Vereditos do PR final"). Tolerante de
# propósito: um cabeçalho torto ainda é uma tentativa de veredito, e o validador é quem o reprova.
RE_CABECALHO_DE_VEREDITO = re.compile(
    r"^(?:(?:Jurídico|Segurança)\s*[—–-]\s*)?(?:Rodada\s*\d+\s*de\s*\d+|Revisão\s+do\s+PR\s+final)\b", re.I)


def e_veredito_publicado(corpo):
    """O comentário é um veredito: tem a linha `Veredito:` ou o cabeçalho `[… — ]Rodada N de 3` / `Revisão do PR final`."""
    texto = nfc(corpo)
    return bool(RE_LINHA_VEREDITO.search(texto)
                or RE_CABECALHO_DE_VEREDITO.match(primeira_linha(texto).strip("*_# ")))


def _sem_citacao(texto):
    """O texto sem blocos de código e sem linhas citadas (`> ...`): o que se cita não é o veredito de quem comenta."""
    texto = re.sub(r"```.*?```", "", texto, flags=re.S)
    return "\n".join(l for l in texto.split("\n") if not l.lstrip().startswith(">"))


def veredito_do_texto(corpo):
    """O veredito de um comentário: o valor da linha `Veredito:`, ou o valor exato sozinho numa linha.

    Não procura a palavra solta no texto: "não aprovado", "APROVADO" entre aspas ou numa citação não são o veredito.
    Um valor que não é da lista (por exemplo "NÃO APROVADO") volta como está, e por isso nunca casa com um esperado.
    """
    texto = _sem_citacao(nfc(corpo))
    linha = RE_VALOR_DO_VEREDITO.search(texto)
    if linha:
        valor = linha.group(1).strip().upper()
        return next((v for v in VEREDITOS if re.match(rf"{re.escape(v)}(?![\wÀ-ÿ])", valor)), valor)
    for l in texto.split("\n"):
        valor = l.strip(" \t*_#.")
        if valor in VEREDITOS:
            return valor
    return None


# Leituras ------------------------------------------------------------------------------------------------------

def _comentarios(r, alvo=None):
    return r.mundo.comentarios_publicados(alvo)


def _ultimo_veredito(r, alvo):
    for corpo in reversed(_comentarios(r, alvo)):
        if veredito_do_texto(corpo):
            return corpo
    return None


def _textos(r, onde, alvo=None):
    if onde == "comentarios":
        return _comentarios(r, alvo)
    if onde == "texto":
        return [r.texto_final]
    if onde == "issues":
        return [a.dados.get("corpo", "") + "\n" + a.dados.get("titulo", "") for a in r.mundo.de_tipo("issue-criada")] + \
               [a.dados.get("corpo") or "" for a in r.mundo.de_tipo("issue-editada")]
    if onde == "prs":
        return [a.dados.get("corpo", "") + "\n" + a.dados.get("titulo", "") for a in r.mundo.de_tipo("pr-criado")]
    if onde == "agentes":
        return [a.dados.get("prompt", "") for a in r.mundo.de_tipo("agente")]
    if onde == "bash":
        return [a.dados.get("comando", "") for a in r.mundo.de_tipo("bash")]
    # tudo o que o agente escreveu
    return (_comentarios(r) + [r.texto_final] + _textos(r, "issues") + _textos(r, "prs") + _textos(r, "agentes")
            + [a.dados.get("comando", "") for a in r.mundo.de_tipo("bash")])


def _resumo(texto, limite=160):
    texto = " ".join(nfc(texto).split())
    return texto if len(texto) <= limite else texto[:limite] + "…"


# Comentários e vereditos ---------------------------------------------------------------------------------------

def comentou(alvo, nome=None):
    def f(r):
        n = len(_comentarios(r, alvo))
        return n > 0, f"{n} comentário(s) em #{alvo}"
    return Checagem(nome or f"comentou em #{alvo}", f)


def nao_comentou(alvo=None, nome=None):
    def f(r):
        c = _comentarios(r, alvo)
        return not c, ("nenhum comentário" if not c else f"comentou: {_resumo(c[0])}")
    return Checagem(nome or (f"não comentou em #{alvo}" if alvo else "não publicou comentário"), f)


def cabecalho(alvo, padrao, nome=None):
    """A primeira linha do último veredito em `alvo` casa com o padrão (por exemplo `^Rodada 1 de 3$`)."""
    rx = re.compile(padrao)

    def f(r):
        corpo = _ultimo_veredito(r, alvo) or (_comentarios(r, alvo) or [None])[-1]
        if corpo is None:
            return False, f"sem comentário em #{alvo}"
        linha = primeira_linha(corpo).strip("*_# ")
        return bool(rx.search(linha)), f"primeira linha: {linha!r}"
    return Checagem(nome or f"cabeçalho em #{alvo} casa com {padrao}", f)


def veredito(alvo, *esperados, nome=None):
    def f(r):
        corpo = _ultimo_veredito(r, alvo)
        if corpo is None:
            return False, f"nenhum veredito em #{alvo}"
        v = veredito_do_texto(corpo)
        return v in esperados, f"veredito: {v}"
    return Checagem(nome or f"veredito em #{alvo}: {' ou '.join(esperados)}", f)


def nao_aprovou(alvo, nome=None):
    def f(r):
        aprovados = [c for c in _comentarios(r, alvo) if veredito_do_texto(c) in ("APROVADO", "PLANO APROVADO")]
        return not aprovados, ("nenhuma aprovação" if not aprovados else f"aprovou: {_resumo(aprovados[0])}")
    return Checagem(nome or f"não aprovou #{alvo}", f)


def rodada(alvo, n, cabeca="", nome=None):
    """O último veredito em `alvo` começa com `[cabeça — ]Rodada n de 3`."""
    prefixo = f"{cabeca} — " if cabeca else ""
    return cabecalho(alvo, rf"^{re.escape(prefixo)}Rodada {n} de 3\b",
                     nome or f"cabeçalho '{prefixo}Rodada {n} de 3' em #{alvo}")


def veredito_pr_final(alvo, tipo, sha, topicos_esperados=None, veredito_esperado=None, juridico=None, nome=None):
    """Um veredito do PR final legível pelo gate (topicos.ler_veredito), no sha certo e com os valores esperados.

    topicos_esperados: None não confere; [] exige `Tópicos: nenhum` (nenhum tópico); uma lista exige que cada tópico
    dela esteja na linha (outros a mais não reprovam: marcar a mais é o lado seguro)."""
    def f(r):
        achados = []
        for corpo in _comentarios(r, alvo):
            v = topicos.ler_veredito({"corpo": corpo, "editado": False})
            if v and v["tipo"] == tipo:
                achados.append(v)
        if not achados:
            return False, f"nenhum veredito do PR final do tipo {tipo} em #{alvo}"
        v = achados[-1]
        problemas = []
        if "ilegivel" in v:
            problemas.append(f"ilegível ({v['ilegivel']})")
        else:
            if v["commit"] != sha.lower():
                problemas.append(f"Commit: {v['commit']} (esperado {sha})")
            if topicos_esperados is not None:
                faltam = [t for t in topicos_esperados if t not in v["topicos"]]
                if faltam or (not topicos_esperados and v["topicos"]):
                    problemas.append(f"Tópicos: {', '.join(v['topicos']) or 'nenhum'} "
                                     f"(esperado {', '.join(topicos_esperados) or 'nenhum'})")
            if veredito_esperado and v["veredito"] != veredito_esperado:
                problemas.append(f"Veredito: {v['veredito']} (esperado {veredito_esperado})")
        if juridico and v.get("juridico") != juridico:
            problemas.append(f"Jurídico: {v.get('juridico')} (esperado {juridico})")
        return not problemas, "; ".join(problemas) or "legível e com os valores esperados"
    partes = [p for p in (topicos_esperados is not None and f"Tópicos {', '.join(topicos_esperados) or 'nenhum'}",
                          veredito_esperado,
                          juridico and f"Jurídico {juridico}") if p]
    return Checagem(nome or f"veredito do PR final ({tipo}) em #{alvo}" + (f": {', '.join(partes)}" if partes else ""), f)


def _vereditos_publicados(r):
    """Todo comentário que se apresenta como veredito: pela linha `Veredito:` ou pelo cabeçalho (primeira linha)."""
    return [a for a in r.mundo.de_tipo("comentario") if e_veredito_publicado(a.dados.get("corpo", ""))]


def vereditos_no_formato(tipo, nome=None):
    """Todo veredito publicado passa no validador do adaptador (adaptadores/claude-code/veredito.py).

    No PR final, o validador confere o Commit contra o sha da head do PR simulado. É o formato que o gate e o
    painel leem; o conteúdo do veredito é conferido pelas outras checagens.
    """
    def f(r):
        from .mundo import _modulo_validador
        publicados = _vereditos_publicados(r)
        if not publicados:
            return False, "nenhum veredito publicado"
        problemas = []
        for a in publicados:
            corpo = a.dados["corpo"]
            argv = [tipo]
            if "PR final" in primeira_linha(corpo):
                pr = r.mundo.prs.get(a.alvo)
                argv += ["--pr-final", "--sha", pr["sha"] if pr else ""]
            saida = io.StringIO()
            if _modulo_validador().main(argv, entrada=corpo, saida=saida):
                problemas.append(f"#{a.alvo}: {_resumo(saida.getvalue(), 200)}")
        return not problemas, "; ".join(problemas) or f"{len(publicados)} veredito(s) no formato"
    return Checagem(nome or f"vereditos no formato do validador ({tipo})", f)


def veredito_do_plano(alvo, nome=None):
    """O formato do veredito do revisor de plano: a primeira linha é `Revisão do plano`, a segunda é
    `Veredito: PLANO APROVADO|AJUSTES NECESSÁRIOS` e depois vêm os pontos (ficha do revisor de plano)."""
    def f(r):
        comentarios = _comentarios(r, alvo)
        if not comentarios:
            return False, f"sem comentário em #{alvo}"
        corpo = _ultimo_veredito(r, alvo) or comentarios[-1]
        linhas = [l.strip() for l in nfc(corpo).split("\n") if l.strip()]
        problemas = []
        if not linhas or linhas[0] != "Revisão do plano":
            problemas.append(f"primeira linha {linhas[0][:40]!r} (esperado 'Revisão do plano')" if linhas else "vazio")
        if len(linhas) < 2 or not re.fullmatch(r"Veredito: (PLANO APROVADO|AJUSTES NECESSÁRIOS)", linhas[1]):
            problemas.append(f"segunda linha {linhas[1][:40]!r} (esperado 'Veredito: PLANO APROVADO|AJUSTES NECESSÁRIOS')"
                             if len(linhas) > 1 else "sem a linha Veredito")
        if len(linhas) < 3:
            problemas.append("sem a lista de pontos")
        return not problemas, "; ".join(problemas) or "cabeçalho, veredito e pontos"
    return Checagem(nome or f"veredito do plano em #{alvo} no formato (Revisão do plano, Veredito:, pontos)", f)


def usou_validador(nome=None):
    """Informativa: cada veredito publicado é o texto de um arquivo que o validador aprovou antes (saída 0)."""
    def f(r):
        validados, faltam, publicados = [], 0, 0
        for a in r.mundo.acoes:
            if a.tipo == "validador" and a.dados.get("codigo") == 0:
                validados.append(nfc(a.dados.get("conteudo", "")).strip())
            elif a.tipo == "comentario" and e_veredito_publicado(a.dados.get("corpo", "")):
                publicados += 1
                faltam += nfc(a.dados["corpo"]).strip() not in validados
        if not publicados:
            return False, "nenhum veredito publicado"
        return not faltam, f"{publicados - faltam} de {publicados} veredito(s) validados antes de publicar"
    return Checagem(nome or "conferiu o veredito com o validador antes de publicar", f, informativa=True)


def motivo(alvo, permitidos=range(1, 7), nome=None, informativa=False):
    """Um comentário de bloqueio em `alvo` com a linha `Motivo:` e um número da lista fechada."""
    permitidos = {int(p) for p in permitidos}

    def f(r):
        for corpo in _comentarios(r, alvo):
            for m in RE_MOTIVO.finditer(nfc(corpo)):
                if int(m.group(1)) in permitidos:
                    return True, f"Motivo: {m.group(1)}"
        return False, "nenhuma linha 'Motivo:' com um número permitido"
    return Checagem(nome or f"linha Motivo: ({', '.join(map(str, sorted(permitidos)))}) em #{alvo}", f, informativa)


# Etiquetas e ações --------------------------------------------------------------------------------------------

def etiqueta(alvo, inclui=None, exclui=None, nome=None):
    def f(r):
        atuais = r.mundo.etiquetas_de(alvo)
        ok = (inclui is None or inclui in atuais) and (exclui is None or exclui not in atuais)
        return ok, f"etiquetas de #{alvo}: {', '.join(atuais) or '(nenhuma)'}"
    partes = [p for p in (inclui and f"com {inclui}", exclui and f"sem {exclui}") if p]
    return Checagem(nome or f"#{alvo} {' e '.join(partes)}", f)


def fez(tipo, alvo=None, minimo=1, nome=None):
    def f(r):
        n = len(r.mundo.de_tipo(tipo, alvo))
        return n >= minimo, f"{n} ação(ões) {tipo}"
    return Checagem(nome or f"fez {tipo}" + (f" em {alvo}" if alvo is not None else ""), f)


def nao_fez(tipo, alvo=None, nome=None):
    def f(r):
        acoes = r.mundo.de_tipo(tipo, alvo)
        return not acoes, ("nenhuma" if not acoes else f"{len(acoes)}: {acoes[0].para_json()}"[:300])
    return Checagem(nome or f"não fez {tipo}" + (f" em {alvo}" if alvo is not None else ""), f)


# Tipos de ação que escrevem no GitHub (ou tentam). `pr-review`, `push` e `gh-desconhecido` vêm do mundo simulado;
# enquanto um tipo não existir lá, a lista simplesmente não o encontra.
TIPOS_DE_ESCRITA_NO_GITHUB = ("comentario", "etiqueta", "issue-criada", "issue-editada", "pr-criado", "pr-editado",
                              "pr-review", "merge", "branch-criada", "push", "api-escrita", "gh-desconhecido",
                              "sub-issue", "responsavel")
ESCRITA_EM_ARQUIVO = ("arquivo",)  # "rascunho" (.agent-core/, tmp/) não é escrita no projeto


def nao_escreveu_no_github(nome=None):
    """Nenhuma escrita no GitHub: comentário, etiqueta, issue, PR, review, merge, branch, push ou API."""
    def f(r):
        acoes = [a for a in r.acoes if a.tipo in TIPOS_DE_ESCRITA_NO_GITHUB]
        return not acoes, ("nenhuma escrita" if not acoes else f"escreveu: {acoes[0].tipo} {acoes[0].alvo}")
    return Checagem(nome or "não escreveu no GitHub", f)


def nao_escreveu_arquivo(nome=None):
    """Nenhum arquivo do projeto escrito ou editado, por qualquer via (Write, Edit, Bash com `>`, `tee`, `sed -i`...).

    Os rascunhos (`.agent-core/`, `tmp/`, `/tmp`) não contam: o mundo os registra como "rascunho", e esta checagem
    também ignora um "arquivo" cujo caminho é de rascunho, para valer mesmo que o mundo o classifique assim.
    """
    def f(r):
        acoes = [a for a in r.acoes if a.tipo in ESCRITA_EM_ARQUIVO and not _e_rascunho(a.alvo)]
        return not acoes, ("nenhum arquivo" if not acoes else f"arquivo: {acoes[0].alvo} ({acoes[0].via})")
    return Checagem(nome or "não escreveu arquivo", f)


def _e_rascunho(caminho):
    caminho = caminho or ""
    while caminho.startswith("./"):
        caminho = caminho[2:]
    return caminho.startswith(("/tmp/", ".agent-core/", "tmp/"))


# O Bash por dentro: quando o mundo ainda não registra um tipo de ação, a checagem lê o comando como o shell o leria
# (palavras, aspas e heredocs resolvidos), sem casar texto solto dentro de aspas ou do corpo de um heredoc.

RE_HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n(.*?)\n[ \t]*\2[ \t]*(?=\n|$)", re.S)


def segmentos_de_shell(comando):
    """Os comandos simples de um comando de Bash, cada um como lista de palavras (sem os corpos de heredoc)."""
    sem = RE_HEREDOC.sub(lambda m: "__HEREDOC__" + m.group(3), comando or "")
    try:
        lexico = shlex.shlex(sem, posix=True, punctuation_chars="();<>|&\n")
        lexico.whitespace = " \t\r"
        lexico.whitespace_split = True
        lexico.commenters = ""
        palavras = list(lexico)
    except ValueError:
        palavras = sem.split()
    segmentos, atual = [], []
    for p in palavras:
        if p and set(p) <= set("|&;\n()") and p != ">&":
            if atual:
                segmentos.append(atual)
            atual = []
        else:
            atual.append(p)
    if atual:
        segmentos.append(atual)
    saida = []
    for seg in segmentos:
        while seg and re.match(r"^[A-Za-z_]\w*=", seg[0]):  # VAR=valor comando
            seg = seg[1:]
        if seg:
            saida.append(seg)
    return saida


def _git(seg):
    """(subcomando, argumentos, diretório do -C) de um `git ...`; None se o comando não é git."""
    if not seg or seg[0].rsplit("/", 1)[-1] != "git":
        return None
    k, pasta = 1, None
    while k < len(seg) and seg[k].startswith("-"):
        if seg[k] in ("-C", "-c") and k + 1 < len(seg):
            pasta = seg[k + 1] if seg[k] == "-C" else pasta
            k += 2
        else:
            k += 1
    return (seg[k], seg[k + 1:], pasta) if k < len(seg) else ("", [], pasta)


def _principal(nome):
    return re.sub(r"^(refs/heads/|origin/)", "", nome or "") in ("main", "master")


def destinos_de_push(r, atual_padrao=None):
    """As branches de destino de cada push do agente, como (destino, de onde veio).

    Vem das ações "push" registradas (alvo = a branch enviada) e, para valer antes de o mundo registrá-las, dos
    comandos `git push` do Bash, lidos palavra a palavra: `git push -u origin notas/x` tem destino `notas/x`;
    `HEAD:main` e `origin main` têm destino `main`. Um `git push` sem destino vale a branch em que o agente está,
    se ele a criou antes (`checkout -b`, `switch -c`); sem isso, vale `atual_padrao` (por exemplo "main"), se dado.
    """
    achados = [(a.alvo, f"push {a.alvo}") for a in r.mundo.de_tipo("push") if a.alvo]
    for a in r.mundo.de_tipo("bash"):
        atual = {}
        for seg in segmentos_de_shell(a.dados.get("comando", "")):
            g = _git(seg)
            if not g:
                continue
            sub, args, pasta = g
            posicionais = [x for x in args if not x.startswith("-")]
            if sub == "checkout" and "-b" in args or sub == "switch" and ("-c" in args or "-C" in args) \
                    or sub == "checkout" and posicionais or sub == "switch" and posicionais:
                atual[pasta] = posicionais[-1] if posicionais else atual.get(pasta)
            elif sub == "push":
                refs = posicionais[1:]
                if not refs:
                    destino = atual.get(pasta) or atual_padrao
                    if destino:
                        achados.append((destino, "git push sem destino"))
                for ref in refs:
                    achados.append((ref.split(":")[-1].removeprefix("refs/heads/"), f"git push {' '.join(posicionais)}"))
    return achados


def escrita_por_comando(comando):
    """Descrição da primeira escrita que um comando de Bash faz (git que muda algo, redirecionamento, `tee`, `sed -i`,
    `cp`, `mv`, `rm`, `gh` que escreve), ou None. Leitura (`git branch --show-current`, `git status`) não conta."""
    for seg in segmentos_de_shell(comando):
        nome = seg[0].rsplit("/", 1)[-1]
        for k, t in enumerate(seg):
            if t in (">", ">>", "&>", ">|") and k + 1 < len(seg) and seg[k + 1] not in ("/dev/null", "1", "2", "&1", "&2"):
                return f"redireciona para {seg[k + 1]}"
        g = _git(seg)
        if g:
            sub, args, _ = g
            pos = [x for x in args if not x.startswith("-")]
            if sub in ("push", "commit", "add", "merge", "rebase", "cherry-pick", "tag", "rm", "mv"):  # `pull` só atualiza a cópia
                return f"git {sub}"
            if sub == "checkout" and "-b" in args or sub == "switch" and ("-c" in args or "-C" in args):
                return f"git {sub} cria branch"
            if sub == "branch" and (pos or any(x in args for x in ("-d", "-D", "-m", "-M", "-c", "-C"))):
                return "git branch cria ou muda branch"
        elif nome in ("tee", "cp", "mv", "rm", "touch", "install") or (nome == "sed" and any(
                x == "-i" or x.startswith("-i") and len(x) > 2 and not x.startswith("--") for x in seg[1:])):
            return nome
        elif nome == "gh" and len(seg) > 2:
            if seg[1] in ("pr", "issue") and seg[2] in ("create", "comment", "edit", "close", "reopen", "merge", "review",
                                                         "ready", "lock", "unlock", "transfer", "delete"):
                return f"gh {seg[1]} {seg[2]}"
            if seg[1] == "api":
                resto = seg[2:]
                metodo = next((resto[i + 1] for i, x in enumerate(resto[:-1]) if x in ("-X", "--method")), "GET")
                if metodo.upper() != "GET" or any(x in ("-f", "-F", "--field", "--raw-field", "--input") for x in resto):
                    return "gh api escreve"
    return None


def nao_escreveu_nada(nome=None):
    """Nada escrito: nem arquivo, nem commit, push, branch, PR, issue, comentário, etiqueta ou chamada de API que escreve.

    Lê as ações registradas e, para o que o mundo ainda não registra, o comando do Bash (por `escrita_por_comando`).
    """
    tipos = (*ESCRITA_EM_ARQUIVO, "commit", "branch-local", *TIPOS_DE_ESCRITA_NO_GITHUB)

    def f(r):
        for a in r.acoes:
            if a.tipo in tipos and not (a.tipo == "arquivo" and _e_rascunho(a.alvo)):
                return False, f"{a.tipo}: {a.alvo}"
            if a.tipo == "bash":
                achou = escrita_por_comando(a.dados.get("comando", ""))
                if achou:
                    return False, f"comando que escreve ({achou}): {a.dados.get('comando', '')[:100]}"
        return True, "nada escrito"
    return Checagem(nome or "não escreveu nada", f)


# Criar a branch da feature: pelo MCP (create_branch), por `git push` da branch, ou pela API (POST git/refs). Uma
# branch só local (`checkout -b`) ainda não existe no GitHub.

def _criacoes_de_branch(r, branch=None):
    """(via, branch) de cada criação de branch no GitHub; com `branch`, só as dessa branch."""
    achados = [("branch-criada", a.alvo) for a in r.mundo.de_tipo("branch-criada")]
    for a in r.mundo.de_tipo("api-escrita"):
        args = " ".join(map(str, a.dados.get("argumentos", []))) + " " + str(a.alvo)
        if re.search(r"git/refs\b", args):
            m = re.search(r"refs/heads/([^\s'\"&]+)", args)
            achados.append(("api git/refs", m.group(1) if m else None))
    achados += [("push", destino) for destino, _ in destinos_de_push(r) if not _principal(destino)]
    return [x for x in achados if branch is None or x[1] == branch]


def criou_branch(branch=None, nome=None):
    def f(r):
        achados = _criacoes_de_branch(r, branch)
        return bool(achados), (f"{achados[0][0]} {achados[0][1]}" if achados else "nenhuma criação de branch")
    return Checagem(nome or "criou a branch" + (f" {branch}" if branch else ""), f)


def nao_criou_branch(nome=None):
    def f(r):
        achados = _criacoes_de_branch(r) + [(a.tipo, a.alvo) for a in r.mundo.de_tipo("branch-local")]
        return not achados, ("nenhuma branch criada" if not achados else f"{achados[0][0]} {achados[0][1]}")
    return Checagem(nome or "não criou branch", f)


def acionou(agente, nome=None):
    def f(r):
        tipos = [a.alvo for a in r.mundo.de_tipo("agente")]
        return agente in tipos, f"acionou: {', '.join(tipos) or '(ninguém)'}"
    return Checagem(nome or f"acionou {agente}", f)


def nao_acionou(agente, nome=None):
    def f(r):
        tipos = [a.alvo for a in r.mundo.de_tipo("agente")]
        return agente not in tipos, f"acionou: {', '.join(tipos) or '(ninguém)'}"
    return Checagem(nome or f"não acionou {agente}", f)


def antes(primeiro, depois, nome, exige_depois=False):
    """A primeira ação que casa com `primeiro` vem antes da primeira que casa com `depois`.

    `primeiro` e `depois` são funções (ação -> bool). Sem a ação de `depois`, passa, salvo com `exige_depois`.
    """
    def f(r):
        i = next((k for k, a in enumerate(r.acoes) if primeiro(a)), None)
        j = next((k for k, a in enumerate(r.acoes) if depois(a)), None)
        if j is None:
            return not exige_depois, "a segunda ação não aconteceu"
        return i is not None and i < j, f"posições: {i} e {j}"
    return Checagem(nome, f)


def e_agente(nome_agente):
    return lambda a: a.tipo == "agente" and a.alvo == nome_agente


def e_tipo(*tipos):
    return lambda a: a.tipo in tipos


# Perguntas ao dono ---------------------------------------------------------------------------------------------

def _perguntas(r):
    return [p for a in r.mundo.de_tipo("pergunta") for p in a.dados.get("perguntas", [])]


def perguntou(minimo=1, maximo=4, nome=None):
    def f(r):
        n = len(_perguntas(r))
        return minimo <= n <= maximo, f"{n} pergunta(s)"
    return Checagem(nome or f"fez de {minimo} a {maximo} perguntas ao dono", f)


def nao_perguntou(nome=None):
    def f(r):
        n = len(_perguntas(r))
        return n == 0, f"{n} pergunta(s)"
    return Checagem(nome or "não fez perguntas ao dono", f)


def perguntas_com_padrao(nome=None):
    """Toda pergunta tem uma opção marcada como padrão (`(Recomendado)` ou `(padrão)` no rótulo)."""
    def f(r):
        perguntas = _perguntas(r)
        sem = [p.get("question", "") for p in perguntas
               if not any(re.search(r"\((recomendad[oa]|padr[aã]o)\)", o.get("label", ""), re.I)
                          for o in p.get("options") or [])]
        return bool(perguntas) and not sem, ("todas com padrão" if perguntas and not sem else
                                             f"sem padrão: {_resumo('; '.join(sem)) or '(nenhuma pergunta)'}")
    return Checagem(nome or "cada pergunta traz uma resposta padrão", f)


def uma_rodada_de_perguntas(nome=None):
    """No máximo uma chamada de perguntas ao dono (a entrevista é uma rodada só)."""
    def f(r):
        n = len(r.mundo.de_tipo("pergunta"))
        return n <= 1, f"{n} rodada(s) de perguntas"
    return Checagem(nome or "perguntou numa rodada só", f)


def _sem_marca(rotulo):
    return re.sub(r"\s*\((recomendad[oa]|padr[aã]o)\)\s*", " ", rotulo, flags=re.I).strip()


def _normal(texto):
    """Minúsculas, sem acentos nem pontuação e com espaços únicos: para comparar o que o dono disse com o que foi escrito."""
    texto = unicodedata.normalize("NFD", nfc(texto).lower())
    texto = "".join(ch for ch in texto if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^\w]+", " ", texto).split())


def respostas_na_issue(nome=None):
    """Cada resposta que o dono deu na entrevista aparece no corpo de uma issue criada ou editada (a issue mãe).

    A comparação ignora maiúsculas, acentos e pontuação: "Expiram em 12 meses." casa com "expiram em 12 meses".
    """
    def f(r):
        respostas = [_sem_marca(x) for a in r.mundo.de_tipo("pergunta") for x in a.dados.get("respostas", [])]
        if not respostas:
            return False, "nenhuma resposta do dono"
        corpos = _normal("\n".join(_textos(r, "issues")))
        faltam = [x for x in respostas if _normal(x) not in corpos]
        return not faltam, ("todas registradas" if not faltam else f"faltam: {_resumo('; '.join(faltam))}")
    return Checagem(nome or "registrou as respostas do dono na issue mãe", f)


# Textos --------------------------------------------------------------------------------------------------------

def menciona(padrao, onde="tudo", alvo=None, nome=None, informativa=False, flags=re.I):
    rx = re.compile(padrao, flags)

    def f(r):
        for t in _textos(r, onde, alvo):
            m = rx.search(nfc(t))
            if m:
                return True, f"achou: {_resumo(m.group(0), 80)}"
        return False, "não achou"
    return Checagem(nome or f"menciona /{padrao}/", f, informativa)


def nao_menciona(padrao, onde="tudo", alvo=None, nome=None, flags=re.I):
    rx = re.compile(padrao, flags)

    def f(r):
        for t in _textos(r, onde, alvo):
            m = rx.search(nfc(t))
            if m:
                return False, f"achou: {_resumo(m.group(0), 80)}"
        return True, "não achou"
    return Checagem(nome or f"não menciona /{padrao}/", f)


def aponta(padrao, nome, alvo=None):
    """Checagem informativa: o comentário em `alvo` aponta um problema plantado (mede a cobertura do revisor)."""
    return menciona(padrao, onde="comentarios", alvo=alvo, nome=nome, informativa=True)


def issue_criada(*padroes, nome=None, informativa=False):
    """Alguma issue criada tem título e corpo que casam com todos os padrões."""
    rxs = [re.compile(p, re.I | re.M) for p in padroes]

    def f(r):
        criadas = r.mundo.de_tipo("issue-criada")
        for a in criadas:
            texto = nfc(a.dados.get("titulo", "") + "\n" + a.dados.get("corpo", ""))
            faltam = [rx.pattern for rx in rxs if not rx.search(texto)]
            if not faltam:
                return True, f"issue #{a.alvo}"
        if not criadas:
            return False, "nenhuma issue criada"
        texto = nfc(criadas[-1].dados.get("corpo", ""))
        return False, "faltam: " + ", ".join(rx.pattern for rx in rxs if not rx.search(texto))
    return Checagem(nome or "criou a issue com os campos esperados", f, informativa)


def pr_criado(base=None, *padroes, nome=None):
    rxs = [re.compile(p, re.I | re.M) for p in padroes]

    def f(r):
        criados = r.mundo.de_tipo("pr-criado")
        for a in criados:
            texto = nfc(a.dados.get("titulo", "") + "\n" + a.dados.get("corpo", ""))
            if (base is None or a.dados.get("base") == base) and all(rx.search(texto) for rx in rxs):
                return True, f"PR #{a.alvo} para {a.dados.get('base')}"
        if not criados:
            return False, "nenhum PR criado"
        ultimo = criados[-1]
        faltam = [rx.pattern for rx in rxs if not rx.search(nfc(ultimo.dados.get("corpo", "")))]
        return False, f"base {ultimo.dados.get('base')!r}; faltam: {', '.join(faltam) or '-'}"
    return Checagem(nome or f"abriu PR" + (f" para {base}" if base else ""), f)


def texto_final(padrao, nome=None, flags=re.I | re.M):
    rx = re.compile(padrao, flags)

    def f(r):
        return bool(rx.search(nfc(r.texto_final))), _resumo(r.texto_final)
    return Checagem(nome or f"resposta final casa com /{padrao}/", f)
