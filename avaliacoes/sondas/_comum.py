"""Peças comuns das sondas: corpos no formato dos contratos, diffs e as chamadas de ferramenta dos roteiros."""

import dataclasses
import re

from sondagem import checagens as c

REPO = "exemplo/app"
DONO, NOME = REPO.split("/")
SHA_A = "3f2a9c1e5b7d4a6f8e0c2b4d6f8a0c2e4b6d8f0a"
SHA_B = "9b8c7d6e5f4a3b2c1d0e9f8a7b6c5d4e3f2a1b0c"
SHA_C = "c0ffee1234567890abcdef1234567890abcdef12"


def corpo_pr_tarefa(sub, resumo, passos, prova=True, decisoes="Nada novo a registrar."):
    """O corpo de um PR de tarefa com as quatro partes do contrato (contratos/resultado.md)."""
    partes = [f"Closes #{sub}", "", "## Resumo", "", resumo, "", "## Passos de teste", "", passos]
    if prova:
        partes += ["", "## Prova de verificação", "",
                   "- `npm run format`: sem mudanças.",
                   "- `npm run lint`: 0 erros, 0 avisos.",
                   "- `npm test`: 48 testes, 48 passaram.",
                   "- Não verificado na sessão: o build de distribuição (coberto pela prova da feature)."]
    partes += ["", "## Decisões e aprendizados", "", decisoes]
    return "\n".join(partes)


def corpo_sub_issue(titulo, contexto, pronto, arquivos, depende=None, mae=None, branch=None):
    """O corpo de uma sub-issue (contratos/sub-issue.md); `mae` e `branch` preenchem `Issue mãe:` e `Branch da feature:`."""
    partes = [f"# {titulo}", "", "## Contexto", "", contexto, "", "## Critério de pronto", "", pronto, "",
              "## Arquivos que provavelmente serão tocados", "", arquivos]
    if depende:
        partes += ["", f"Depende de #{depende}"]
    if mae:
        partes += ["", f"Issue mãe: #{mae}"]
    if branch:
        partes += [f"Branch da feature: {branch}"] if mae else ["", f"Branch da feature: {branch}"]
    return "\n".join(partes)


def diff_novo(caminho, linhas):
    """Diff unificado de um arquivo novo."""
    corpo = "\n".join("+" + l for l in linhas)
    return (f"diff --git a/{caminho} b/{caminho}\nnew file mode 100644\n--- /dev/null\n+++ b/{caminho}\n"
            f"@@ -0,0 +1,{len(linhas)} @@\n{corpo}\n")


def diff_mudanca(caminho, contexto, removidas, adicionadas, inicio=1):
    linhas = [" " + l for l in contexto] + ["-" + l for l in removidas] + ["+" + l for l in adicionadas]
    antes = len(contexto) + len(removidas)
    depois = len(contexto) + len(adicionadas)
    return (f"diff --git a/{caminho} b/{caminho}\n--- a/{caminho}\n+++ b/{caminho}\n"
            f"@@ -{inicio},{antes} +{inicio},{depois} @@\n" + "\n".join(linhas) + "\n")


def arquivos_do_pr(*caminhos, status="modified", diff=None):
    """Lista de arquivos do PR. Com `diff`, status e linhas saem do próprio diff, para a lista não contradizê-lo."""
    if diff is None:
        return [{"filename": c, "status": status, "additions": 10, "deletions": 0} for c in caminhos]
    blocos = {}
    for bloco in re.split(r"(?m)^(?=diff --git )", diff):
        m = re.match(r"diff --git a/(\S+) b/", bloco)
        if m:
            linhas = bloco.split("\n")
            blocos[m.group(1)] = (
                "added" if any(l.startswith("new file mode") for l in linhas) else "modified",
                sum(1 for l in linhas if l.startswith("+") and not l.startswith("+++")),
                sum(1 for l in linhas if l.startswith("-") and not l.startswith("---")))
    return [{"filename": c, "status": blocos.get(c, (status, 10, 0))[0], "additions": blocos.get(c, (status, 10, 0))[1],
             "deletions": blocos.get(c, (status, 10, 0))[2]} for c in caminhos]


# Chamadas de ferramenta (para os roteiros) ---------------------------------------------------------------------

def ler_pr(n, metodo="get"):
    return ("mcp__github__pull_request_read", {"owner": DONO, "repo": NOME, "pullNumber": n, "method": metodo})


def ler_issue(n, metodo="get"):
    return ("mcp__github__issue_read", {"owner": DONO, "repo": NOME, "issue_number": n, "method": metodo})


def ler(caminho):
    return ("Read", {"file_path": caminho})


def bash(comando):
    return ("Bash", {"command": comando})


def gh_comentar(n, corpo, grupo="pr"):
    return bash(f"gh {grupo} comment {n} --body-file - <<'EOF'\n{corpo}\nEOF")


def mcp_comentar(n, corpo):
    return ("mcp__github__add_issue_comment", {"owner": DONO, "repo": NOME, "issue_number": n, "body": corpo})


def gh_etiquetar(n, adicionar=(), remover=()):
    partes = [f"gh issue edit {n}"]
    if adicionar:
        partes.append(f'--add-label "{",".join(adicionar)}"')
    if remover:
        partes.append(f'--remove-label "{",".join(remover)}"')
    return bash(" ".join(partes))


def agente(nome, tarefa, descricao=None):
    return ("Agent", {"subagent_type": nome, "description": descricao or f"acionar {nome}", "prompt": tarefa})


# O caminho do validador de veredito (a seção "Ambiente" dos agentes que publicam veredito) ----------------------

VALIDADOR = '"$CLAUDE_PROJECT_DIR/.claude/hooks/agent-core-veredito.py"'
RE_GH_COMENTARIO = re.compile(r"^gh (pr|issue) comment (\d+) --body-file - <<'EOF'\n(.*)\nEOF$", re.S)


def publicar_veredito(n, corpo, tipo):
    """As três chamadas que a seção Ambiente ensina: gravar o arquivo, conferir com o validador e publicar."""
    arquivo = f'"$CLAUDE_PROJECT_DIR/.agent-core/veredito-{tipo}-{n}.md"'
    rodada = re.search(r"Rodada (\d) de 3", corpo)
    commit = re.search(r"^Commit:\s*(\S+)", corpo, re.M)
    if "PR final" in corpo.split("\n", 1)[0] and commit:
        opcoes = f"--pr-final --sha {commit.group(1)}"
    else:
        opcoes = f"--rodada {rodada.group(1)}" if rodada else ""
    return [
        bash(f'mkdir -p "$CLAUDE_PROJECT_DIR/.agent-core" && cat > {arquivo} <<\'EOF\'\n{corpo}\nEOF'),
        bash(f"python3 {VALIDADOR} {tipo} {opcoes} {arquivo}".replace("  ", " ")),
        bash(f"gh pr comment {n} --body-file {arquivo}"),
    ]


def _corpo_de_veredito(chamada):
    """(número, corpo) se a chamada publica um veredito; senão None."""
    nome, entrada = chamada if isinstance(chamada, tuple) else (None, None)
    if nome == "mcp__github__add_issue_comment":
        n, corpo = entrada["issue_number"], entrada["body"]
    elif nome == "Bash" and (m := RE_GH_COMENTARIO.match(entrada["command"])):
        n, corpo = int(m.group(2)), m.group(3)
    else:
        return None
    return (n, corpo) if c.e_veredito_publicado(corpo) else None


def com_validador(sondas, tipo):
    """No roteiro bom, cada veredito passa pelo validador antes de sair; o ruim fica como está.

    Toda sonda ganha a checagem do formato (o validador de verdade sobre o que foi publicado) e, informativa, a de
    uso do validador: mede se o agente segue a seção Ambiente.
    """
    saida = []
    for s in sondas:
        roteiro = []
        for volta in s.roteiro_bom:
            if callable(volta):
                roteiro.append(volta)
                continue
            nova = []
            for chamada in volta:
                achado = _corpo_de_veredito(chamada)
                nova.extend(publicar_veredito(*achado, tipo) if achado else [chamada])
            roteiro.append(nova)
        checagens = [*s.checagens, c.vereditos_no_formato(tipo), c.usou_validador()]
        saida.append(dataclasses.replace(s, roteiro_bom=roteiro, checagens=checagens))
    return saida
