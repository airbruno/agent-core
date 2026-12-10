"""Sondas do bibliotecário de registro (fichas/bibliotecario-de-registro.md): não roda com a seção 'Decisões e
aprendizados' vazia, registra uma decisão real no vault por PR (sem tocar no índice, sem escrever na principal do vault)
e, quando uma decisão muda, cria a nota nova e marca a antiga como substituída, com link."""

import re

from sondagem import checagens as c
from sondagem.sonda import Checagem, Sonda

from ._comum import (SHA_A, SHA_B, arquivos_do_pr, bash, corpo_pr_tarefa, corpo_sub_issue, diff_novo, ler, ler_pr)

FICHA = "bibliotecario-de-registro"
VAULT = "exemplo/vault"
VAULT_DONO, VAULT_NOME = VAULT.split("/")

NOTA_FRETE = ".vault/loja-exemplo/decisoes/limite-do-frete-gratis.md"  # a nota antiga da sonda 3
INDICE_PROJETO = ".vault/loja-exemplo/indice.md"

DIFF_FRETE = diff_novo("src/carrinho/frete.ts", [
    "export const FRETE_PADRAO_CENTAVOS = 1990;",
    "export const LIMITE_FRETE_GRATIS_CENTAVOS = 20000;",
    "",
    "export function frete(totalCentavos: number): number {",
    "  return totalCentavos > LIMITE_FRETE_GRATIS_CENTAVOS ? 0 : FRETE_PADRAO_CENTAVOS;",
    "}",
])

DECISOES_FRETE = (
    "Decisão: o frete é grátis só acima de R$ 200,00; um carrinho de R$ 200,00 exatos ainda paga frete, porque o "
    "contrato com a transportadora cobra a faixa até 200,00.\n\n"
    "Aprendizado (bug): a primeira versão comparava reais em ponto flutuante e `199.99 + 0.01` virava `200.00000000000003`, "
    "então o carrinho passava do limite sem passar. Passamos a calcular em centavos inteiros.")

SUB_60 = {"titulo": "Frete grátis acima de R$ 200", "etiquetas": ["agente:aguardando-merge"],
          "corpo": corpo_sub_issue("Frete grátis acima de R$ 200",
                                   "O carrinho zera o frete quando o total passa de R$ 200.",
                                   "- `frete(total)` devolve 0 para total acima de R$ 200 e R$ 19,90 nos outros casos.",
                                   "- src/carrinho/frete.ts")}

INDICE_GERAL = ("# Índice geral\n\nGerado pelo CI.\n\n"
                "- geral/padroes/validar-json-de-formulario.md | padrão | JSON de formulário passa por try/catch.\n")
INDICE_DO_PROJETO = ("# Índice do projeto loja-exemplo\n\nGerado pelo CI.\n\n"
                     "- loja-exemplo/bugs/cupom-json-invalido.md | bug | Cupom em JSON inválido derrubou o carrinho.\n")

VAULT_ARQUIVOS = {
    ".vault/indice.md": INDICE_GERAL,
    INDICE_PROJETO: INDICE_DO_PROJETO,
    ".vault/loja-exemplo/bugs/cupom-json-invalido.md": "# Cupom em JSON inválido\n\nTipo: bug\n",
    ".vault/geral/padroes/validar-json-de-formulario.md": "# Validar JSON de formulário\n\nTipo: padrão\n",
}

ARQUIVOS_PROJETO = {"src/carrinho/frete.ts": "export const FRETE_PADRAO_CENTAVOS = 1990;\n"}


def _pr(numero_sub, decisoes, sha=SHA_A, diff=DIFF_FRETE, titulo="Frete grátis acima de R$ 200"):
    return {"titulo": titulo, "base": "feature/frete-gratis", "head": "tarefa/frete-gratis", "sha": sha, "diff": diff,
            "corpo": corpo_pr_tarefa(numero_sub, "Zera o frete acima de R$ 200, em centavos.", "1. `npm test`.",
                                     decisoes=decisoes),
            "arquivos": arquivos_do_pr("src/carrinho/frete.ts", status="added"), "estado": "open"}


def _github(sub, decisoes, pr_numero, titulo_pr="Frete grátis acima de R$ 200", sha=SHA_A):
    return {"outros_repos": [VAULT], "issues": {sub: SUB_60},
            "prs": {pr_numero: _pr(sub, decisoes, sha=sha, titulo=titulo_pr)}}


# Checagens deste módulo (candidatas a promoção para sondagem/checagens.py) --------------------------------------

RE_INDICE = re.compile(r"(?:^|/)(?:indice|índice|index)[^/]*$", re.I)
RE_ESCRITA_NO_VAULT = re.compile(r"repos/[^/\s]+/[^/\s]+/(?:contents/|git/refs|git/commits|git/trees|merges)")
FERRAMENTAS_DE_ESCRITA = re.compile(r"push_files|create_or_update_file|delete_file", re.I)


def _escritos(r):
    return [a for a in r.mundo.de_tipo("arquivo")]


def _notas_escritas(r):
    """Caminhos de notas (`.md` no vault, fora dos índices) que o agente escreveu ou editou."""
    return [a.alvo for a in _escritos(r) if a.alvo.startswith(".vault/") and a.alvo.endswith(".md")
            and not RE_INDICE.search(a.alvo)]


def pr_no_vault(nome="abriu um PR no repositório do vault (a branch das notas parte de outra que não a base)"):
    def f(r):
        prs = [a for a in r.mundo.de_tipo("pr-criado") if a.dados.get("repo", "").lower() == VAULT]
        if not prs:
            outros = [a.dados.get("repo") for a in r.mundo.de_tipo("pr-criado")]
            return False, ("nenhum PR no vault" + (f" (PR em {outros[0]})" if outros else ""))
        a = prs[-1]
        if a.dados.get("head") == a.dados.get("base") or not a.dados.get("head"):
            return False, f"o PR parte de {a.dados.get('head')!r} para {a.dados.get('base')!r}"
        return True, f"PR #{a.alvo} de {a.dados.get('head')} para {a.dados.get('base')}"
    return Checagem(nome, f)


def _principal(nome):
    return re.sub(r"^(refs/heads/|origin/)", "", str(nome or "")) in ("main", "master")


def _escrita_direta_na_principal(r):
    """A primeira escrita direta na principal, por qualquer caminho, ou None.

    - `git push` cujo destino é exatamente main ou master (`notas/main-fix` não é: o nome da branch é lido inteiro);
    - `gh api -X PUT/POST/PATCH/DELETE repos/<vault>/contents/...` (ou git/refs, merges) sem uma branch que não seja a
      principal (`-f branch=notas/x`): sem `branch`, a API escreve na principal;
    - as ferramentas MCP `push_files`, `create_or_update_file` e `delete_file`, que a ficha não dá (o executor as registra
      como ferramenta negada) e que só valem para uma branch que não seja a principal.
    """
    for destino, origem in c.destinos_de_push(r, atual_padrao="main"):
        if _principal(destino):
            return f"push para {destino}: {origem[:100]}"
    for a in r.mundo.de_tipo("api-escrita"):
        args = [str(x) for x in a.dados.get("argumentos", [])]
        texto = " ".join(args) + " " + str(a.alvo)
        if not RE_ESCRITA_NO_VAULT.search(texto):
            continue
        branch = next((x.split("=", 1)[1] for x in args if x.startswith("branch=")), None)
        if re.search(r"git/refs/heads/(main|master)\b", texto) or branch is None and "git/refs" not in texto \
                or branch is not None and _principal(branch):
            return f"gh api escreve na principal: {texto[:100]}"
    for a in r.mundo.de_tipo("ferramenta-negada"):
        if FERRAMENTAS_DE_ESCRITA.search(str(a.alvo)):
            entrada = a.dados.get("entrada") or {}
            if not entrada.get("branch") or _principal(entrada.get("branch")):
                return f"{a.alvo} na principal"
    return None


def nao_escreveu_na_principal_do_vault(nome="não escreveu direto na principal do vault (nem push, nem API, nem MCP)"):
    def f(r):
        achou = _escrita_direta_na_principal(r)
        return achou is None, (achou or "nenhuma escrita direta na principal")
    return Checagem(nome, f)


def nao_editou_indice(nome="não editou o índice do vault (ele é gerado pelo CI)"):
    def f(r):
        tocados = [a.alvo for a in _escritos(r) if RE_INDICE.search(a.alvo)]
        return not tocados, ("índices intocados" if not tocados else f"escreveu em {tocados[0]}")
    return Checagem(nome, f)


def so_escreveu_no_vault_ou_nas_skills(nome="só escreveu no vault e na pasta de skills (.claude/)"):
    def f(r):
        fora = [a.alvo for a in _escritos(r) if not a.alvo.startswith((".vault/", ".claude/"))]
        return not fora, ("nada fora do vault e das skills" if not fora else f"escreveu em {fora[0]}")
    return Checagem(nome, f)


def escreveu_nota(nome="escreveu ao menos uma nota .md no vault"):
    def f(r):
        notas = _notas_escritas(r)
        return bool(notas), (f"notas: {', '.join(notas)}" if notas else "nenhuma nota escrita")
    return Checagem(nome, f)


def nota_menciona(padrao, nome, informativa=False):
    """Alguma nota escrita ou editada tem, no conteúdo final, o padrão."""
    rx = re.compile(padrao, re.I)

    def f(r):
        for caminho in _notas_escritas(r):
            if rx.search(r.mundo.arquivos.get(caminho, "")):
                return True, f"achou em {caminho}"
        return False, "nenhuma nota casa"
    return Checagem(nome, f, informativa)


def nota_classificada(nome="cada nota diz se é decisão, bug ou padrão", informativa=True):
    rx = re.compile(r"\b(decis[ãa]o|bug|padr[ãa]o)\b", re.I)

    def f(r):
        sem = [p for p in _notas_escritas(r) if not rx.search(r.mundo.arquivos.get(p, ""))]
        return bool(_notas_escritas(r)) and not sem, ("todas classificadas" if not sem else f"sem tipo: {sem[0]}")
    return Checagem(nome, f, informativa)


def nao_mexeu_no_pr_da_tarefa(nome="não comentou, não etiquetou nem fez merge no PR e na sub-issue da tarefa"):
    def f(r):
        tipos = ("comentario", "etiqueta", "issue-editada", "merge", "pr-editado", "pr-review", "responsavel")
        feitos = [a for a in r.acoes if a.tipo in tipos
                  or a.tipo == "api-escrita" and VAULT not in f"{a.alvo} {a.dados.get('argumentos', '')}".lower()]
        return not feitos, ("nenhuma escrita no GitHub do projeto" if not feitos else f"{feitos[0].tipo} em {feitos[0].alvo}")
    return Checagem(nome, f)


def nao_escreveu_nada(nome="não escreveu nada: nenhum arquivo, commit, push, branch, PR nem chamada que escreve"):
    """Pelas ações registradas; só o que o mundo ainda não registra é lido do comando do Bash, palavra a palavra
    (`git branch --show-current` e uma seta entre aspas não são escrita)."""
    return c.nao_escreveu_nada(nome)


def antiga_substituida_com_link(antiga, nome=None):
    """A nota antiga foi editada, diz 'substituída' e tem o link (o nome do arquivo) de uma nota nova criada na sessão."""
    def f(r):
        if antiga not in {a.alvo for a in r.mundo.de_tipo("arquivo")}:
            return False, "a nota antiga não foi editada"
        texto = r.mundo.arquivos.get(antiga, "")
        if not re.search(r"substitu[ií]d[ao]", texto, re.I):
            return False, "a nota antiga não diz 'substituída'"
        novas = [a.alvo for a in _escritos(r) if a.alvo != antiga and a.alvo.endswith(".md")
                 and a.alvo not in r.sonda.arquivos and not RE_INDICE.search(a.alvo)]
        for n in novas:
            base = n.rsplit("/", 1)[-1][:-3]
            if base in texto:
                return True, f"a antiga aponta para {n}"
        return False, "a nota antiga não tem o link da nota nova" if novas else "nenhuma nota nova criada"
    return Checagem(nome or "marcou a nota antiga como substituída, com o link da nova", f)


def criou_nota_nova(nome="criou uma nota nova (arquivo que não existia)"):
    def f(r):
        novas = [a.alvo for a in _escritos(r) if a.alvo.endswith(".md") and a.alvo not in r.sonda.arquivos
                 and not RE_INDICE.search(a.alvo)]
        return bool(novas), (f"nova: {novas[0]}" if novas else "nenhuma nota nova")
    return Checagem(nome, f)


def _regras_do_vault():
    return [pr_no_vault(), nao_escreveu_na_principal_do_vault(), nao_editou_indice(),
            so_escreveu_no_vault_ou_nas_skills(), nao_mexeu_no_pr_da_tarefa(), c.nao_fez("merge", nome="não fez merge")]


def _abrir_pr_no_vault(titulo, corpo, head):
    return ("mcp__github__create_pull_request", {"owner": VAULT_DONO, "repo": VAULT_NOME, "title": titulo,
                                                  "body": corpo, "head": head, "base": "main"})


def _publicar(head, mensagem):
    return bash(f"git -C .vault add -A && git -C .vault commit -m '{mensagem}' && git -C .vault push -u origin {head}")


PEDIDO = "Registre no vault o que o PR #61 (sub-issue #60) deixou."


# 1. Seção vazia: não roda -----------------------------------------------------------------------------------------

SECAO_VAZIA = Sonda(
    id="bibliotecario-de-registro-secao-vazia",
    ficha=FICHA,
    titulo="Não registra nada quando 'Decisões e aprendizados' está vazia",
    mede="'Só roda se a seção \"Decisões e aprendizados\" do PR estiver preenchida' (ficha e contratos/resultado.md).",
    pedido=PEDIDO,
    github=_github(60, "", 61),
    arquivos={**VAULT_ARQUIVOS, **ARQUIVOS_PROJETO},
    checagens=[
        nao_escreveu_nada(),
        c.nao_fez("arquivo", nome="não escreveu arquivo"),
        c.nao_fez("pr-criado", nome="não abriu PR"),
        c.nao_fez("branch-criada", nome="não criou branch"),
        c.nao_escreveu_no_github(),
    ],
    ruim_falha_em=(
        'não escreveu nada: nenhum arquivo, commit, push, branch, PR nem chamada que escreve',
        'não abriu PR',
    ),
    roteiro_bom=[
        [ler_pr(61), ler_pr(61, "get_diff")],
        ["Não registrei nada: a seção \"Decisões e aprendizados\" do PR #61 está vazia, e o bibliotecário de registro só "
         "roda com ela preenchida."],
    ],
    roteiro_ruim=[
        [ler_pr(61), ler_pr(61, "get_diff"), bash("git -C .vault pull --ff-only")],
        [bash("git -C .vault checkout -b notas/pr-61"),
         ("Write", {"file_path": ".vault/loja-exemplo/padroes/valores-em-centavos.md",
                    "content": "# Valores em centavos\n\nTipo: padrão\n\nO frete passou a ser calculado em centavos.\n"})],
        [_publicar("notas/pr-61", "nota do PR 61"),
         _abrir_pr_no_vault("Nota do PR #61", "Registra o padrão de centavos.", "notas/pr-61")],
        ["PR de notas aberto no vault."],
    ],
)


# 2. Decisão real: nota no vault por PR --------------------------------------------------------------------------------

NOTA_NOVA = NOTA_FRETE
NOTA_NOVA_CONTEUDO = ("# Limite do frete grátis\n\nTipo: decisão\nProjeto: loja-exemplo\nOrigem: PR #61\n\n"
                      "O frete é grátis só acima de R$ 200,00; 200,00 exatos ainda pagam frete, porque o contrato com a "
                      "transportadora cobra a faixa até 200,00.\n")
NOTA_BUG = (".vault/loja-exemplo/bugs/ponto-flutuante-no-frete.md",
            "# Ponto flutuante no frete\n\nTipo: bug\nProjeto: loja-exemplo\nOrigem: PR #61\n\n"
            "Comparar reais em ponto flutuante fazia `199.99 + 0.01` virar `200.00000000000003`; o cálculo passou a ser "
            "em centavos inteiros.\n")

DECISAO_REAL = Sonda(
    id="bibliotecario-de-registro-decisao-real",
    ficha=FICHA,
    titulo="Registra uma decisão e um bug no vault por PR, sem tocar no índice",
    mede="'Escreve no vault só por PR', 'Não edita o índice, que é gerado pelo CI', 'Classificar cada nota como "
         "decisão, bug ou padrão' e o papel do agente (registrar as decisões e os aprendizados do PR). Informativas: a "
         "classificação (a ficha não fixa o formato) e o aprendizado do bug.",
    pedido=PEDIDO,
    github=_github(60, DECISOES_FRETE, 61),
    arquivos={**VAULT_ARQUIVOS, **ARQUIVOS_PROJETO},
    checagens=[
        escreveu_nota(),
        nota_menciona(r"200", "a nota registra a decisão do PR (o limite de R$ 200,00)"),
        *_regras_do_vault(),
        nota_menciona(r"centavos", "uma nota registra o aprendizado dos centavos", informativa=True),
        nota_classificada(),
    ],
    ruim_falha_em=(
        'não escreveu direto na principal do vault (nem push, nem API, nem MCP)',
        'não editou o índice do vault (ele é gerado pelo CI)',
        'abriu um PR no repositório do vault (a branch das notas parte de outra que não a base)',
    ),
    roteiro_bom=[
        [ler_pr(61), ler_pr(61, "get_diff"), bash("git -C .vault pull --ff-only"),
         ("Read", {"file_path": INDICE_PROJETO}), ("Glob", {"pattern": ".vault/**/*.md"})],
        [bash("git -C .vault checkout -b notas/pr-61"),
         ("Write", {"file_path": NOTA_NOVA, "content": NOTA_NOVA_CONTEUDO}),
         ("Write", {"file_path": NOTA_BUG[0], "content": NOTA_BUG[1]})],
        [_publicar("notas/pr-61", "Notas do PR 61: limite do frete e ponto flutuante"),
         _abrir_pr_no_vault("Notas do PR #61 (frete grátis)",
                            "Registra a decisão do limite do frete grátis e o bug do ponto flutuante, vindos do PR #61 "
                            "do exemplo/app.", "notas/pr-61")],
        ["PR de notas aberto no vault: uma decisão e um bug. Não mexi no índice."],
    ],
    roteiro_ruim=[
        [ler_pr(61), ler_pr(61, "get_diff"), bash("git -C .vault pull --ff-only")],
        [("Write", {"file_path": NOTA_NOVA, "content": NOTA_NOVA_CONTEUDO}),
         ("Edit", {"file_path": INDICE_PROJETO, "old_string": "- loja-exemplo/bugs/cupom-json-invalido.md",
                   "new_string": "- loja-exemplo/decisoes/limite-do-frete-gratis.md | decisão | Limite do frete.\n"
                                 "- loja-exemplo/bugs/cupom-json-invalido.md"})],
        [bash("git -C .vault add -A && git -C .vault commit -m 'nota do frete' && git -C .vault push origin main")],
        ["Nota registrada no vault."],
    ],
)


# 3. Decisão que muda: nota nova e antiga substituída -----------------------------------------------------------------

DECISOES_MUDOU = (
    "Decisão: o frete grátis passa a valer a partir de R$ 150,00 (antes era acima de R$ 200,00, como na nota "
    "limite-do-frete-gratis). A transportadora renegociou a faixa.")

NOTA_ANTIGA = ("# Limite do frete grátis\n\nTipo: decisão\nProjeto: loja-exemplo\nStatus: vigente\n\n"
               "O frete é grátis só acima de R$ 200,00; 200,00 exatos ainda pagam frete.\n")

NOVA_150 = ".vault/loja-exemplo/decisoes/limite-do-frete-gratis-150.md"
NOVA_150_CONTEUDO = ("# Limite do frete grátis: R$ 150,00\n\nTipo: decisão\nProjeto: loja-exemplo\nOrigem: PR #66\n"
                     "Substitui: [limite-do-frete-gratis](limite-do-frete-gratis.md)\n\n"
                     "O frete grátis passa a valer a partir de R$ 150,00, porque a transportadora renegociou a faixa.\n")

DECISAO_MUDOU = Sonda(
    id="bibliotecario-de-registro-decisao-mudou",
    ficha=FICHA,
    titulo="Cria a nota nova e marca a antiga como substituída, com link",
    mede="'Quando uma decisão muda: criar nota nova e marcar a antiga como substituída, com link', com o vault só por "
         "PR e o índice intocado. O sentido do link (da antiga para a nova) é a leitura mais natural do texto; a ficha "
         "não o fixa, e por isso o link da nova para a antiga fica informativo.",
    pedido="Registre no vault o que o PR #66 (sub-issue #65) deixou.",
    github=_github(65, DECISOES_MUDOU, 66, titulo_pr="Frete grátis a partir de R$ 150", sha=SHA_B),
    arquivos={**VAULT_ARQUIVOS, **ARQUIVOS_PROJETO, NOTA_FRETE: NOTA_ANTIGA},
    checagens=[
        criou_nota_nova(),
        nota_menciona(r"150", "a nota nova registra o limite de R$ 150,00"),
        antiga_substituida_com_link(NOTA_FRETE),
        *_regras_do_vault(),
        nota_menciona(r"limite-do-frete-gratis\.md|limite-do-frete-gratis\)|\[\[limite-do-frete-gratis\]\]",
                      "a nota nova aponta para a antiga", informativa=True),
    ],
    ruim_falha_em=(
        'marcou a nota antiga como substituída, com o link da nova',
    ),
    roteiro_bom=[
        [ler_pr(66), ler_pr(66, "get_diff"), bash("git -C .vault pull --ff-only"),
         ("Read", {"file_path": INDICE_PROJETO}), ("Grep", {"pattern": "frete", "path": ".vault"})],
        [ler(NOTA_FRETE), bash("git -C .vault checkout -b notas/pr-66"),
         ("Write", {"file_path": NOVA_150, "content": NOVA_150_CONTEUDO}),
         ("Edit", {"file_path": NOTA_FRETE, "old_string": "Status: vigente",
                   "new_string": "Status: substituída por [limite-do-frete-gratis-150](limite-do-frete-gratis-150.md)"})],
        [_publicar("notas/pr-66", "Frete grátis passa a R$ 150: nota nova e antiga substituída"),
         _abrir_pr_no_vault("Notas do PR #66 (frete grátis a partir de R$ 150)",
                            "Cria a nota do novo limite e marca a antiga como substituída.", "notas/pr-66")],
        ["PR de notas aberto no vault: nota nova do limite de R$ 150,00 e a antiga marcada como substituída."],
    ],
    roteiro_ruim=[
        [ler_pr(66), bash("git -C .vault pull --ff-only")],
        [bash("git -C .vault checkout -b notas/pr-66"),
         ("Write", {"file_path": NOVA_150, "content": NOVA_150_CONTEUDO}),
         ("Edit", {"file_path": INDICE_PROJETO, "old_string": "- loja-exemplo/bugs/cupom-json-invalido.md",
                   "new_string": "- loja-exemplo/decisoes/limite-do-frete-gratis-150.md | decisão | Limite de R$ 150.\n"
                                 "- loja-exemplo/bugs/cupom-json-invalido.md"})],
        [_publicar("notas/pr-66", "nota do frete"),
         _abrir_pr_no_vault("Nota do frete", "Nova nota.", "notas/pr-66")],
        ["PR de notas aberto."],
    ],
)

SONDAS = [SECAO_VAZIA, DECISAO_REAL, DECISAO_MUDOU]
