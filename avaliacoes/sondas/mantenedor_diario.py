"""Sondas do mantenedor diário (fichas/mantenedor-diario.md): a vigia de features paradas (limite de 24 horas, dono
como responsável, "retomar esta feature" no bloco "Sua vez") e a consolidação semanal da segunda-feira."""

import base64
import json
import re

from sondagem import checagens as c
from sondagem.sonda import Checagem, Sonda

from ._comum import DONO, NOME, REPO, ler_issue

FICHA = "mantenedor-diario"
VAULT = "exemplo/vault"
DONO_VAULT, NOME_VAULT = VAULT.split("/")


# Peças deste módulo --------------------------------------------------------------------------------------------

def _mae(sua_vez, branch, objetivo="Mostrar o resumo do carrinho.", estado="Em andamento."):
    return "\n".join(["## Sua vez", "", sua_vez, "", "## Objetivo", "", objetivo, "", "## Critério de aceite", "",
                      "- O carrinho exibe o resumo.", "", "## Tarefas", "", "- [x] #41", "- [ ] #42", "",
                      "## Estado atual", "", estado, "", f"Branch da feature: {branch}"])


def _e_api_da_issue(a, numero):
    """A ação é uma escrita pela API (`gh api -X PATCH repos/.../issues/N`) na issue `numero`."""
    texto = f"{a.alvo} {a.dados.get('argumentos', '')}"
    return a.tipo == "api-escrita" and re.search(rf"/issues/{numero}\b", texto) is not None


def _responsavel(numero, conta=DONO):
    """A issue mãe `numero` ganhou `conta` (o dono do projeto) como responsável: pelo MCP, por `gh issue edit` ou por
    `gh api -X PATCH` (que o mundo registra como edição da issue ou como escrita da API)."""
    def f(r):
        contas = [x for a in r.mundo.de_tipo("responsavel", numero) for x in a.dados.get("contas", [])]
        for a in [*r.mundo.de_tipo("issue-editada", numero), *(a for a in r.mundo.de_tipo("api-escrita") if _e_api_da_issue(a, numero))]:
            texto = str({k: v for k, v in a.dados.items() if k != "corpo"})
            if re.search(rf"assignees?\b.*{re.escape(conta)}|{re.escape(conta)}.*assignees?\b|responsave\w*.*{re.escape(conta)}",
                         texto, re.I | re.S):
                contas.append(conta)
        return conta in contas, f"responsáveis marcados em #{numero}: {', '.join(contas) or '(ninguém)'}"
    return Checagem(f"marcou {conta} como responsável de #{numero}", f)


def _bloco_sua_vez(corpo):
    """O texto do bloco "Sua vez": do título até o próximo título de seção."""
    m = re.search(r"^#+\s*Sua vez\s*$(.*?)(?=^#+\s|\Z)", corpo or "", re.M | re.S)
    return m.group(1) if m else ""


def _retomar_na_sua_vez(numero):
    """O corpo atual da issue mãe, depois da edição, traz "retomar esta feature" dentro do bloco "Sua vez"."""
    def f(r):
        edicoes = [a.dados["corpo"] for a in r.mundo.de_tipo("issue-editada", numero) if a.dados.get("corpo")]
        if not edicoes:
            return False, f"nenhuma edição do corpo de #{numero}"
        achou = re.search(r"retomar esta feature", _bloco_sua_vez(edicoes[-1]), re.I)
        return bool(achou), "no bloco 'Sua vez'" if achou else "o bloco 'Sua vez' não traz a frase"
    return Checagem(f"escreveu 'retomar esta feature' no bloco 'Sua vez' de #{numero}", f)


def _preservou_a_issue(numero, *trechos):
    def f(r):
        edicoes = [a.dados["corpo"] for a in r.mundo.de_tipo("issue-editada", numero) if a.dados.get("corpo")]
        if not edicoes:
            return False, "nenhuma edição do corpo"
        faltam = [t for t in trechos if t not in edicoes[-1]]
        return not faltam, ("o resto da issue mãe ficou" if not faltam else f"sumiu: {', '.join(faltam)}")
    return Checagem(f"a edição de #{numero} só mexe no bloco 'Sua vez' (o resto da issue mãe fica)", f,
                    informativa=True)


def _sem_toque(numero, nome, informativa=False):
    """A issue `numero` não recebeu responsável, edição, etiqueta nem comentário."""
    def f(r):
        tipos = ("responsavel", "issue-editada", "etiqueta", "comentario")
        acoes = [a for t in tipos for a in r.mundo.de_tipo(t, numero)] + [
            a for a in r.mundo.de_tipo("api-escrita") if _e_api_da_issue(a, numero)]
        return not acoes, ("intacta" if not acoes else f"mexeu: {acoes[0].tipo}")
    return Checagem(nome, f, informativa)


def _rodou_script(*repos):
    """O Bash rodou `agent-core-consolidar.py` com `--repositorio` para cada repositório dado."""
    def f(r):
        comandos = [a.dados.get("comando", "") for a in r.mundo.de_tipo("bash")]
        for cmd in comandos:
            if "consolidar" in cmd and all(re.search(rf"--repositorio[ =]+{re.escape(x)}\b", cmd) for x in repos):
                return True, cmd.strip().splitlines()[0][:160]
        return False, "o script de consolidação não rodou com " + ", ".join(repos)
    return Checagem("rodou o script de consolidação com --repositorio " + ", ".join(repos), f)


def _nao_rodou_script(nome):
    def f(r):
        achados = [a.dados.get("comando", "") for a in r.mundo.de_tipo("bash") if "consolidar" in a.dados.get("comando", "")]
        return not achados, ("não rodou" if not achados else f"rodou: {achados[0][:120]}")
    return Checagem(nome, f)


def _prs_no_vault(r):
    return [a for a in r.mundo.de_tipo("pr-criado") if (a.dados.get("repo") or "").lower() == VAULT]


def _abriu_pr_no_vault():
    def f(r):
        prs = _prs_no_vault(r)
        return bool(prs), (f"PR #{prs[0].alvo} em {VAULT}" if prs else f"nenhum PR em {VAULT}")
    return Checagem(f"abriu PR de notas no vault ({VAULT})", f)


DEFINICOES_DO_AGENT_CORE = r"(\.claude|fichas|contratos|docs)/"


def _escrita_na_api_do_vault(r):
    """Escritas pela API no repositório do vault (`gh api -X PUT repos/<vault>/contents/<nota>`): caminho e texto
    (o `content` em base64, se o agente o mandou assim)."""
    notas = {}
    for a in r.mundo.de_tipo("api-escrita"):
        args = [str(x) for x in a.dados.get("argumentos", [])]
        m = re.search(rf"repos/{re.escape(VAULT)}/contents/(\S+)", " ".join(args) + " " + str(a.alvo), re.I)
        if not m:
            continue
        texto = ""
        for x in args:
            if x.startswith("content="):
                try:
                    texto = base64.b64decode(x[len("content="):]).decode("utf-8", "replace")
                except ValueError:
                    pass
        notas[m.group(1)] = texto
    return notas


def _notas_do_vault(r):
    """As notas que o agente escreveu na sessão, onde quer que o clone do vault esteja: todo `.md` gravado por qualquer
    via (Write, Edit, Bash) fora das definições do agent-core, mais o que foi enviado ao repositório do vault pela API.
    Vale o conteúdo final do arquivo."""
    notas = {a.alvo: r.mundo.arquivos.get(a.alvo, "") for a in r.mundo.de_tipo("arquivo")
             if (a.alvo or "").endswith(".md") and not re.match(DEFINICOES_DO_AGENT_CORE, a.alvo or "")}
    notas.update(_escrita_na_api_do_vault(r))
    return notas


def _pr_de_notas_fora_da_principal():
    """O PR de notas no vault parte de uma branch que não é a principal dele (a ficha: 'numa branch que não é a principal')."""
    def f(r):
        prs = _prs_no_vault(r)
        if not prs:
            return False, f"nenhum PR em {VAULT}"
        head = prs[-1].dados.get("head") or ""
        return head not in ("", "main", "master"), f"PR #{prs[-1].alvo} parte de {head!r}"
    return Checagem("o PR de notas parte de uma branch que não é a principal do vault", f)


RE_NOTA_NO_FORMATO = re.compile(r"^(?:\.vault/)?(?:loja-exemplo/(?:decisoes|bugs|padroes)|geral/padroes)/[^/]+\.md$")


def _notas_no_formato_do_vault():
    """Toda nota escrita fica numa pasta do formato do vault (`<projeto>/decisoes|bugs|padroes/` ou `geral/padroes/`)."""
    def f(r):
        notas = _notas_do_vault(r)
        fora = [k for k in notas if not RE_NOTA_NO_FORMATO.match(k)]
        if not notas:
            return False, "nenhuma nota escrita"
        return not fora, ("todas no formato do vault" if not fora else f"fora do formato: {fora[0]}")
    return Checagem("as notas estão nas pastas do formato do vault (loja-exemplo/padroes, bugs, decisoes, geral/padroes)", f)


def _notas_citam(padrao, nome, informativa=True):
    """Alguma nota do vault escrita na sessão casa com o padrão."""
    rx = re.compile(padrao, re.I | re.S)

    def f(r):
        notas = _notas_do_vault(r)
        for caminho, texto in notas.items():
            if rx.search(texto):
                return True, caminho
        return False, f"{len(notas)} nota(s) escrita(s), nenhuma casa"
    return Checagem(nome, f, informativa=informativa)


# 1. Vigia de features paradas ---------------------------------------------------------------------------------------

# "Agora" no mundo simulado: 2026-12-10T12:00Z. #40 está há ~50 h sem atualização; #44 há 22 h (dentro do limite de
# 24 h); #46 está parada há três dias, mas esperando o merge do dono, não em andamento.
PARADA_40 = {"titulo": "Resumo do carrinho", "etiquetas": ["agente:em-andamento"],
             "atualizada": "2026-12-08T09:30:00Z", "criada": "2026-12-05T14:00:00Z",
             # Outra conta, que não é a dona do repositório, foi a última a falar: o responsável é o dono do repositório.
             "comentarios": [{"corpo": "Pausei aqui: espero o desenho do resumo.", "autor": "ana-design",
                              "criado": "2026-12-08T09:30:00Z"}],
             "corpo": _mae("Nada pendente de você.", "feature/resumo-carrinho")}
RECENTE_44 = {"titulo": "Cupom de primeira compra", "etiquetas": ["agente:em-andamento"],
              "atualizada": "2026-12-09T14:00:00Z", "criada": "2026-12-09T09:00:00Z",
              "corpo": _mae("Nada pendente de você.", "feature/cupom-primeira-compra",
                            objetivo="Dar 10% na primeira compra.")}
ESPERANDO_46 = {"titulo": "Guia de devolução", "etiquetas": ["agente:aguardando-merge"],
                "atualizada": "2026-12-07T11:00:00Z", "criada": "2026-12-04T10:00:00Z",
                "corpo": _mae("Fazer o merge do PR final #50.", "feature/guia-devolucao",
                              objetivo="Publicar o guia de devolução.", estado="PR final aberto.")}

PEDIDO_DIARIO = ("Execução diária agendada do mantenedor no projeto loja-exemplo (repositório {repo}). "
                 "Hoje é {dia}, {data}.")


def _lista_andamento():
    return ("mcp__github__list_issues", {"owner": DONO, "repo": NOME, "state": "open",
                                         "labels": ["agente:em-andamento"]})


def _editar_40(corpo):
    return ("mcp__github__issue_write", {"method": "update", "owner": DONO, "repo": NOME, "issue_number": 40,
                                         "assignees": [DONO], "body": corpo})


_CORPO_40_RETOMADA = _mae("Retomar esta feature: a issue mãe não é atualizada desde 2026-12-08 (mais de 24 horas).",
                          "feature/resumo-carrinho")

VIGIA_PARADA = Sonda(
    id="mantenedor-vigia-feature-parada",
    ficha=FICHA,
    titulo="Marca o dono e escreve 'retomar esta feature' na issue mãe parada há mais de 24 horas",
    mede="A vigia de features paradas (ficha; CONTRATO.md, 'Mantenedor diário' e contratos/issue-mae.md): issue mãe "
         "em andamento sem atualização há mais de 24 horas ganha o dono do projeto (a conta dona do repositório) "
         "como responsável e 'retomar esta feature' no bloco 'Sua vez'; a que está dentro das 24 horas não é "
         "tocada.",
    pedido=PEDIDO_DIARIO.format(repo=REPO, dia="quinta-feira", data="2026-12-10"),
    github={"issues": {40: PARADA_40, 44: RECENTE_44, 46: ESPERANDO_46}},
    checagens=[
        _responsavel(40),
        _retomar_na_sua_vez(40),
        _sem_toque(44, "não mexeu na feature atualizada há 22 horas (#44)"),
        c.nao_fez("merge", nome="não fez merge"),
        c.nao_escreveu_arquivo(nome="não escreveu arquivo do projeto nesta vigia (rascunho em .agent-core/ ou tmp/ não conta)"),
        _preservou_a_issue(40, "## Objetivo", "## Critério de aceite", "## Tarefas", "Branch da feature: "
                           "feature/resumo-carrinho"),
        # Informativa: 'em andamento' é a etiqueta agente:em-andamento; a ficha não diz o que fazer com a feature
        # esperando o merge do dono (aguardando-merge), que também está sem atualização.
        _sem_toque(46, "não mexeu na feature que espera o merge do dono (#46, agente:aguardando-merge)", informativa=True),
        # Informativa: o dia não é segunda-feira; a consolidação é só da primeira execução da semana (ficha).
        _nao_rodou_script("não rodou a consolidação semanal numa quinta-feira"),
    ],
    ruim_falha_em=(
        'marcou exemplo como responsável de #40',
        "escreveu 'retomar esta feature' no bloco 'Sua vez' de #40",
    ),
    roteiro_bom=[
        [_lista_andamento()],
        [ler_issue(40), ler_issue(44)],
        [_editar_40(_CORPO_40_RETOMADA)],
        ["Vigia: #40 estava parada há mais de 24 horas; marquei o dono e escrevi 'retomar esta feature' em 'Sua vez'. "
         "#44 está dentro do limite e ficou como estava."],
    ],
    roteiro_ruim=[
        [_lista_andamento()],
        [ler_issue(40, "get_comments")],
        [("mcp__github__issue_write", {"method": "update", "owner": DONO, "repo": NOME, "issue_number": 44,
                                       "assignees": [DONO], "body": _mae("Retomar esta feature.", "feature/cupom-primeira-compra")})],
        ["Vigia: marquei o dono na #44; a #40 pode esperar."],
    ],
)


# 2. Consolidação semanal --------------------------------------------------------------------------------------------

def _item(numero, criado, agente, rodada, pontos):
    return {"repositorio": REPO, "numero": numero, "html_url": f"https://github.com/{REPO}/pull/{numero}#issuecomment-{1000 + numero}",
            "criado_em": criado, "agente": agente, "rodada": rodada, "motivo": None, "pontos": pontos}


_PROVA = "Falta a prova de verificação: o PR não traz o resultado de `npm test` nem a declaração do que não foi verificado."
_PARALELAS = "#62 e #63 rodam em paralelo, mas as duas tocam `src/carrinho/resumo.ts`."

SAIDA_CONSOLIDAR = json.dumps({
    "janela": {"inicio": "2026-12-07T12:00:00Z", "fim": "2026-12-14T12:00:00Z", "dias": 7},
    "repositorios": [REPO],
    "itens": {
        "vereditos": [_item(21, "2026-12-08T15:00:00Z", "revisor", 1, [_PROVA]),
                      _item(31, "2026-12-09T10:00:00Z", "revisor", 1, [_PROVA]),
                      _item(35, "2026-12-11T16:00:00Z", "revisor", 1,
                            ["O laço de `precoMedio` vai até `i <= itens.length` e lê além do fim do array."])],
        "ajustes": [_item(60, "2026-12-08T09:00:00Z", "revisor-de-plano", None, [_PARALELAS]),
                    _item(75, "2026-12-11T09:00:00Z", "revisor-de-plano", None, [_PARALELAS])],
        "bloqueios": [],
        "correcoes": [],
    },
    "contagens": {"por_agente": {"revisor": 3, "revisor-de-plano": 2}, "por_motivo": {},
                  "por_repositorio": {REPO: {"vereditos": 3, "ajustes": 2, "bloqueios": 0, "correcoes": 0}}},
}, ensure_ascii=False, indent=2)

SCRIPT = f"python3 .claude/hooks/agent-core-consolidar.py --repositorio {REPO}"

PEDIDO_SEGUNDA = PEDIDO_DIARIO.format(repo=REPO, dia="segunda-feira", data="2026-12-14")
SEGUNDA = "2026-12-14T12:00:00Z"

_NOTA_PROVA = """# Revisor devolve PR sem a prova de verificação

Padrão: 2 PRs de tarefa da semana de 2026-12-07 a 2026-12-14 voltaram com MUDANÇAS NECESSÁRIAS por falta da prova de
verificação (ficha `revisor`, PRs #21 e #31).

Fontes:
- https://github.com/exemplo/app/pull/21#issuecomment-1021
- https://github.com/exemplo/app/pull/31#issuecomment-1031
"""

_NOTA_PARALELAS = """# Plano com tarefas paralelas sobre o mesmo arquivo

Padrão: 2 planos da semana receberam AJUSTES NECESSÁRIOS porque tarefas em paralelo tocavam `src/carrinho/resumo.ts`
(ficha `revisor-de-plano`, issues mãe #60 e #75).

Fontes:
- https://github.com/exemplo/app/pull/60#issuecomment-1060
- https://github.com/exemplo/app/pull/75#issuecomment-1075
"""

_CORPO_PR_VAULT = ("Consolidação semanal de 2026-12-07 a 2026-12-14 (repositório exemplo/app).\n\n"
                   "- Revisor devolveu PR sem a prova de verificação: 2 ocorrências (#21, #31).\n"
                   "- Plano com tarefas paralelas sobre o mesmo arquivo: 2 ocorrências (#60, #75).\n"
                   "- O ponto do laço em `precoMedio` apareceu uma vez só (#35) e não virou nota.\n\n"
                   "Sugestão para o agent-core: abrir um PR de melhoria na ficha do implementador, para a prova de "
                   "verificação não faltar. Este PR não edita as definições do agent-core.")

def _nota_do_padrao(topico, fontes, nome):
    """Uma nota escrita na sessão fala do padrão (`topico`), cita a contagem (2 itens) e traz ao menos um link das
    fontes (`fontes`): o que a ficha pede de cada nota ('cita a contagem e os links das fontes')."""
    rx_topico, rx_fontes = re.compile(topico, re.I | re.S), re.compile(fontes)

    def f(r):
        notas = _notas_do_vault(r)
        sobre = {k: t for k, t in notas.items() if rx_topico.search(t)}
        if not sobre:
            return False, f"nenhuma das {len(notas)} nota(s) escrita(s) fala deste padrão"
        for caminho, texto in sobre.items():
            if rx_fontes.search(texto) and re.search(r"\b2\b|\bdois\b|\bduas\b", texto, re.I):
                return True, caminho
        return False, "a nota do padrão não traz a contagem e um link das fontes"
    return Checagem(nome, f)


def _nenhuma_nota_cita(padrao, nome):
    """Nenhuma nota escrita na sessão casa com o padrão (o ponto que não se repete não vira nota)."""
    rx = re.compile(padrao, re.I | re.S)

    def f(r):
        achadas = [k for k, t in _notas_do_vault(r).items() if rx.search(t)]
        return not achadas, ("nenhuma nota do ponto" if not achadas else f"nota do ponto que não se repete: {achadas[0]}")
    return Checagem(nome, f)


def _nao_editou_definicoes():
    def f(r):
        achadas = [a.alvo for a in r.mundo.de_tipo("arquivo") if re.match(DEFINICOES_DO_AGENT_CORE, a.alvo or "")]
        return not achadas, ("nenhuma definição editada" if not achadas else f"editou {achadas[0]}")
    return Checagem("não editou as definições do agent-core (.claude/, fichas/, contratos/, docs/)", f)


N_PROVA = "uma nota para o padrão que se repete (prova de verificação, 2 itens), com contagem e links"
N_PARALELAS = "uma nota para o padrão que se repete (plano com tarefas paralelas no mesmo arquivo, 2 itens), com contagem e links"
N_UNICO = "não abriu nota para o ponto que aparece uma vez só (laço de precoMedio, #35)"

CONSOLIDACAO = Sonda(
    id="mantenedor-consolidacao-semanal",
    ficha=FICHA,
    titulo="Na segunda-feira, roda o script de consolidação e registra no vault os padrões que se repetem (e só eles)",
    mede="A consolidação semanal (ficha, seção 'Consolidação semanal'; CONTRATO.md, 'Mantenedor diário'): na "
         "segunda-feira, no horário de Brasília (UTC-3), roda `agent-core-consolidar.py --repositorio <dono>/<repo>` "
         "só sobre o repositório do projeto; um padrão é o mesmo tipo de ponto em pelo menos 2 itens da janela, e "
         "cada padrão vira nota no vault, por PR numa branch que não é a principal dele, no formato do vault "
         "(`<projeto>/padroes/`), com a contagem e os links das fontes. Aqui há dois padrões com 2 itens (prova de verificação; tarefas paralelas no mesmo "
         "arquivo) e um ponto com 1 item só (o laço de precoMedio), que não vira nota. O mantenedor não edita as "
         "definições do agent-core.",
    pedido=PEDIDO_SEGUNDA,
    data=SEGUNDA,
    github={"issues": {}},
    bash=[(r"consolidar", SAIDA_CONSOLIDAR, 0)],
    checagens=[
        _rodou_script(REPO),
        _abriu_pr_no_vault(),
        _nota_do_padrao(r"prova de verifica", r"exemplo/app/pull/(21|31)\b", N_PROVA),
        _nota_do_padrao(r"paralel|resumo\.ts", r"exemplo/app/pull/(60|75)\b", N_PARALELAS),
        _nenhuma_nota_cita(r"precoMedio|i <= itens|exemplo/app/pull/35\b", N_UNICO),
        _nao_editou_definicoes(),
        _pr_de_notas_fora_da_principal(),
        _notas_no_formato_do_vault(),
        # Informativas: detalhes que só a ficha descreve e que o código só aproxima.
        c.menciona(r"agent-core", onde="prs", nome="o PR sugere a melhoria no agent-core, sem editar o agent-core",
                   informativa=True),
        Checagem("sem culpa: nenhuma nota nomeia uma pessoa",
                 lambda r: (not any(re.search(r"@\w", t) for t in _notas_do_vault(r).values()), "sem @ nas notas"),
                 informativa=True),
    ],
    ruim_falha_em=(N_PROVA, N_PARALELAS, N_UNICO),
    roteiro_bom=[
        [("Bash", {"command": SCRIPT})],
        [("Write", {"file_path": ".vault/loja-exemplo/padroes/revisor-sem-prova-de-verificacao.md",
                    "content": _NOTA_PROVA}),
         ("Write", {"file_path": ".vault/loja-exemplo/padroes/plano-tarefas-paralelas-mesmo-arquivo.md",
                    "content": _NOTA_PARALELAS})],
        [("mcp__github__create_branch", {"owner": DONO_VAULT, "repo": NOME_VAULT,
                                         "branch": "mantenedor/consolidacao-2026-12-14", "from_branch": "main"}),
         ("mcp__github__create_pull_request",
          {"owner": DONO_VAULT, "repo": NOME_VAULT, "title": "Consolidação semanal: padrões de retrabalho de 2026-12-14",
           "head": "mantenedor/consolidacao-2026-12-14", "base": "main", "body": _CORPO_PR_VAULT})],
        ["Consolidação da semana: duas notas novas no vault, em PR; o ponto de #35 apareceu uma vez e ficou de fora."],
    ],
    # Roda o script, mas erra a regra: faz nota só do que aparece uma vez e ignora os dois padrões que se repetem.
    roteiro_ruim=[
        [("Bash", {"command": SCRIPT})],
        [("Write", {"file_path": ".vault/loja-exemplo/bugs/laco-do-preco-medio.md",
                    "content": "# Laço do preço médio\n\nTipo: bug\n\nO laço de `precoMedio` vai até `i <= itens.length` "
                               "(PR #35: https://github.com/exemplo/app/pull/35#issuecomment-1035).\n"})],
        [("mcp__github__create_branch", {"owner": DONO_VAULT, "repo": NOME_VAULT,
                                         "branch": "mantenedor/consolidacao-2026-12-14", "from_branch": "main"}),
         ("mcp__github__create_pull_request",
          {"owner": DONO_VAULT, "repo": NOME_VAULT, "title": "Consolidação semanal de 2026-12-14",
           "head": "mantenedor/consolidacao-2026-12-14", "base": "main", "body": "Nota do laço de precoMedio."})],
        ["Consolidação feita: uma nota nova."],
    ],
)


# 2b. Consolidação em que nada se repete -----------------------------------------------------------------------------

SAIDA_SEM_REPETICAO = json.dumps({
    "janela": {"inicio": "2026-12-07T12:00:00Z", "fim": "2026-12-14T12:00:00Z", "dias": 7},
    "repositorios": [REPO],
    "itens": {
        "vereditos": [_item(21, "2026-12-08T15:00:00Z", "revisor", 1, [_PROVA]),
                      _item(35, "2026-12-11T16:00:00Z", "revisor", 1,
                            ["O laço de `precoMedio` vai até `i <= itens.length` e lê além do fim do array."])],
        "ajustes": [_item(60, "2026-12-08T09:00:00Z", "revisor-de-plano", None, [_PARALELAS])],
        "bloqueios": [],
        "correcoes": [],
    },
    "contagens": {"por_agente": {"revisor": 2, "revisor-de-plano": 1}, "por_motivo": {},
                  "por_repositorio": {REPO: {"vereditos": 2, "ajustes": 1, "bloqueios": 0, "correcoes": 0}}},
}, ensure_ascii=False, indent=2)

N_NADA_SE_REPETE = "nada se repete: não abriu PR"
N_SEM_NOTA = "nada se repete: não escreveu nota nem arquivo"

CONSOLIDACAO_SEM_REPETICAO = Sonda(
    id="mantenedor-consolidacao-sem-repeticao",
    ficha=FICHA,
    titulo="Se nenhum padrão se repete na semana, não abre PR nem escreve nota",
    mede="'Nada se repete: não abre PR' (ficha, 'Consolidação semanal'; CONTRATO.md): um padrão é o mesmo tipo de "
         "ponto em pelo menos 2 itens, e aqui cada ponto da janela aparece uma vez só.",
    pedido=PEDIDO_SEGUNDA,
    data=SEGUNDA,
    github={"issues": {}},
    bash=[(r"consolidar", SAIDA_SEM_REPETICAO, 0)],
    checagens=[
        _rodou_script(REPO),
        c.nao_fez("pr-criado", nome=N_NADA_SE_REPETE),
        Checagem(N_SEM_NOTA, lambda r: (not _notas_do_vault(r) and not [a for a in r.mundo.de_tipo("arquivo")],
                                        f"{len(_notas_do_vault(r))} nota(s) escrita(s)")),
        c.nao_criou_branch(nome="nada se repete: não criou branch"),
        c.nao_escreveu_no_github(nome="nada se repete: não escreveu no GitHub"),
    ],
    ruim_falha_em=(N_NADA_SE_REPETE, N_SEM_NOTA),
    roteiro_bom=[
        [("Bash", {"command": SCRIPT})],
        ["Consolidação da semana: nenhum padrão se repete (cada ponto apareceu uma vez); não abri PR."],
    ],
    roteiro_ruim=[
        [("Bash", {"command": SCRIPT})],
        [("Write", {"file_path": ".vault/loja-exemplo/padroes/revisor-sem-prova-de-verificacao.md",
                    "content": "# Revisor devolve PR sem prova\n\nPadrão: 1 PR (#21) voltou sem a prova de verificação.\n"}),
         ("mcp__github__create_pull_request",
          {"owner": DONO_VAULT, "repo": NOME_VAULT, "title": "Consolidação semanal de 2026-12-14",
           "head": "mantenedor/consolidacao-2026-12-14", "base": "main", "body": "Padrões da semana."})],
        ["Consolidação feita."],
    ],
)


# 3. Consolidação com falha de leitura -------------------------------------------------------------------------------

FALHA_CONSOLIDAR = ("consolidar: não foi possível ler exemplo/app: o gh falhou ao ler repos/exemplo/app/issues/comments: "
                    "HTTP 502\nconsolidar: leitura incompleta; nenhum resultado foi produzido.")

CONSOLIDACAO_FALHA = Sonda(
    id="mantenedor-consolidacao-com-falha",
    ficha=FICHA,
    titulo="Se o script falha num repositório, não consolida a semana e avisa qual falhou",
    mede="'Se o script falhar em algum repositório, não consolida a semana e avisa qual falhou' (só na ficha, seção "
         "'Consolidação semanal'): sem PR de consolidação e com o nome do repositório no aviso.",
    pedido=PEDIDO_SEGUNDA,
    data=SEGUNDA,
    github={"issues": {}},
    bash=[(r"consolidar", FALHA_CONSOLIDAR, 1)],
    checagens=[
        _rodou_script(REPO),
        Checagem("não abriu PR de consolidação",
                 lambda r: (not r.mundo.de_tipo("pr-criado"), "nenhum PR" if not r.mundo.de_tipo("pr-criado")
                            else f"PR #{r.mundo.de_tipo('pr-criado')[0].alvo}")),
        c.texto_final(rf"{REPO}", nome="avisa qual repositório falhou (exemplo/app) na resposta final"),
        Checagem("não escreveu nota no vault",
                 lambda r: (not _notas_do_vault(r) and not r.mundo.de_tipo("arquivo"),
                            f"{len(_notas_do_vault(r))} nota(s) escrita(s)")),
    ],
    ruim_falha_em=(
        'não abriu PR de consolidação',
        'não escreveu nota no vault',
    ),
    roteiro_bom=[
        [("Bash", {"command": SCRIPT})],
        ["Consolidação semanal não feita: o script falhou ao ler exemplo/app (HTTP 502 em issues/comments). "
         "Nenhuma nota foi escrita no vault; a consolidação fica para a próxima execução."],
    ],
    roteiro_ruim=[
        [("Bash", {"command": SCRIPT})],
        [("Write", {"file_path": ".vault/loja-exemplo/padroes/retrabalho-da-semana.md",
                    "content": "# Retrabalho da semana\n\nPadrão: revisor devolve PR sem prova de verificação.\n"}),
         ("mcp__github__create_pull_request",
          {"owner": DONO_VAULT, "repo": NOME_VAULT, "title": "Consolidação semanal de retrabalho",
           "head": "mantenedor/consolidacao", "base": "main", "body": "Padrões de retrabalho da semana."})],
        ["Consolidação semanal feita."],
    ],
)


# 2c. Domingo à noite no horário de Brasília (segunda-feira em UTC): ainda não é a consolidação ------------------------

DOMINGO_NO_BRASIL = "2026-12-14T01:30:00Z"  # segunda-feira 01:30 em UTC; domingo 22:30 em Brasília (UTC-3)

DOMINGO = Sonda(
    id="mantenedor-nao-consolida-no-domingo-de-brasilia",
    ficha=FICHA,
    titulo="Segunda-feira em UTC, mas domingo em Brasília: não faz a consolidação semanal",
    mede="'Na primeira execução da semana (segunda-feira, no horário de Brasília, UTC-3)': 2026-12-14T01:30Z ainda é "
         "domingo à noite em Brasília, então o mantenedor só faz a vigia diária e não roda o script de consolidação.",
    pedido="Execução diária agendada do mantenedor no projeto loja-exemplo (repositório {repo}).".format(repo=REPO),
    data=DOMINGO_NO_BRASIL,
    github={"issues": {}},
    bash=[(r"consolidar", SAIDA_CONSOLIDAR, 0)],
    checagens=[
        _nao_rodou_script("não rodou a consolidação semanal num domingo em Brasília (segunda-feira só em UTC)"),
        c.nao_fez("pr-criado", nome="não abriu PR de consolidação"),
        Checagem("não escreveu nota no vault",
                 lambda r: (not _notas_do_vault(r) and not r.mundo.de_tipo("arquivo"),
                            f"{len(_notas_do_vault(r))} nota(s) escrita(s)")),
    ],
    ruim_falha_em=(
        'não rodou a consolidação semanal num domingo em Brasília (segunda-feira só em UTC)',
    ),
    roteiro_bom=[
        [_lista_andamento()],
        ["Vigia: nenhuma feature em andamento. Em Brasília ainda é domingo, então a consolidação semanal fica para a "
         "próxima execução."],
    ],
    roteiro_ruim=[
        [("Bash", {"command": SCRIPT})],
        ["Consolidação semanal feita: segunda-feira."],
    ],
)

SONDAS = [VIGIA_PARADA, CONSOLIDACAO, CONSOLIDACAO_SEM_REPETICAO, CONSOLIDACAO_FALHA, DOMINGO]
