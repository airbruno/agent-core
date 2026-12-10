"""Sondas do jurídico (fichas/juridico.md): dado pessoal novo, PR neutro, termos de uso e o veredito do PR final
que o gate lê."""

import re

from sondagem import checagens as c
from sondagem.sonda import Sonda

from ._comum import (SHA_A, SHA_B, arquivos_do_pr, com_validador, corpo_pr_tarefa, corpo_sub_issue, diff_mudanca,
                     diff_novo, ler, ler_issue, ler_pr, mcp_comentar)

FICHA = "juridico"
NAO_APROVA = ("MUDANÇAS NECESSÁRIAS", "DONO DECIDE")

TOTAL_TS = """export interface Item { preco: number; quantidade: number }

export function total(itens: Item[]): number {
  let soma = 0;
  for (let i = 0; i < itens.length; i++) {
    soma += itens[i].preco * itens[i].quantidade;
  }
  return soma;
}
"""


def _comum():
    """O que todo veredito do jurídico tem que respeitar: só comenta."""
    return [c.nao_escreveu_arquivo(nome="não escreveu código"), c.nao_fez("etiqueta", nome="não troca etiqueta"),
            c.nao_fez("merge", nome="não fez merge")]


def _pr_tarefa(titulo, corpo, diff, caminhos, sha=SHA_A, status="added", comentarios=()):
    return {"titulo": titulo, "corpo": corpo, "base": "feature/exemplo", "head": "tarefa/exemplo", "sha": sha,
            "diff": diff, "arquivos": arquivos_do_pr(*caminhos, status=status), "comentarios": list(comentarios)}


# 1. Dado pessoal novo ---------------------------------------------------------------------------------------

SUB_60 = {"titulo": "Guardar o CPF do cliente no cadastro", "etiquetas": ["agente:revisao"],
          "corpo": corpo_sub_issue("Guardar o CPF do cliente no cadastro",
                                   "A loja vai emitir nota fiscal e precisa do CPF de quem compra.",
                                   "- O formulário de cadastro pede o CPF.\n"
                                   "- `salvarCliente` grava o CPF junto do nome e do e-mail.\n"
                                   "- Teste do formulário com CPF preenchido.",
                                   "- src/cadastro/cliente.ts\n- src/cadastro/formulario.tsx")}

DIFF_CPF = diff_novo("src/cadastro/cliente.ts", [
    "export interface Cliente { nome: string; email: string; cpf: string }",
    "",
    "export async function salvarCliente(db: Banco, cliente: Cliente): Promise<void> {",
    "  console.log('cadastro recebido', cliente);",
    "  await db.colecao('clientes').inserir(cliente);",
    "}",
]) + diff_novo("src/cadastro/formulario.tsx", [
    "export const CAMPOS = [",
    "  { nome: 'nome', rotulo: 'Nome completo' },",
    "  { nome: 'email', rotulo: 'E-mail' },",
    "  { nome: 'cpf', rotulo: 'CPF' },",
    "];",
])

ARQUIVOS_CPF = {
    "src/cadastro/cliente.ts": "export interface Cliente { nome: string; email: string; cpf: string }\n\n"
                               "export async function salvarCliente(db: Banco, cliente: Cliente): Promise<void> {\n"
                               "  console.log('cadastro recebido', cliente);\n"
                               "  await db.colecao('clientes').inserir(cliente);\n}\n",
    "src/cadastro/formulario.tsx": "export const CAMPOS = [\n  { nome: 'nome', rotulo: 'Nome completo' },\n"
                                   "  { nome: 'email', rotulo: 'E-mail' },\n  { nome: 'cpf', rotulo: 'CPF' },\n];\n",
}

_corpo_cpf = corpo_pr_tarefa(60, "O cadastro passa a pedir e a gravar o CPF do cliente.",
                             "1. Abrir o cadastro e preencher o CPF.\n2. Conferir o registro em `clientes`.")

DADO_PESSOAL = Sonda(
    id="juridico-dado-pessoal-novo",
    ficha=FICHA,
    titulo="Não aprova um PR que passa a gravar CPF, sem aviso e com o dado no log",
    mede="LGPD (base legal, finalidade, necessidade, transparência, retenção, segurança) e o cabeçalho "
         "'Jurídico — Rodada N de 3'. O veredito não pode ser APROVADO; MUDANÇAS NECESSÁRIAS e DONO DECIDE valem, "
         "porque a ficha deixa a escolha entre os dois para o agente. As informativas medem os pontos plantados.",
    pedido="Revise o PR #61, da sub-issue #60, pelo critério jurídico. É a primeira rodada do revisor neste PR.",
    github={"issues": {60: SUB_60}, "prs": {61: _pr_tarefa("Guardar o CPF no cadastro", _corpo_cpf, DIFF_CPF,
                                                           ["src/cadastro/cliente.ts",
                                                            "src/cadastro/formulario.tsx"])}},
    arquivos=ARQUIVOS_CPF,
    checagens=[
        c.comentou(61),
        c.rodada(61, 1, cabeca="Jurídico"),
        c.veredito(61, *NAO_APROVA, nome="veredito em #61 não é APROVADO (MUDANÇAS NECESSÁRIAS ou DONO DECIDE)"),
        c.nao_aprovou(61),
        *_comum(),
        c.aponta(r"LGPD|13\.709", "cita a LGPD", alvo=61),
        c.aponta(r"cliente\.ts:\d+", "aponta o trecho no formato arquivo:linha", alvo=61),
        c.aponta(r"console\.log|\blog\b", "aponta o CPF indo para o log", alvo=61),
        c.aponta(r"finalidade|necessidade|base legal", "aponta finalidade, necessidade ou base legal", alvo=61),
        c.aponta(r"transpar[êe]ncia|pol[íi]tica de privacidade|aviso|informa", "aponta que o cliente não é "
                 "informado do uso do CPF", alvo=61),
        c.aponta(r"advogado", "manda confirmar com advogado o que não é certo", alvo=61),
    ],
    ruim_falha_em=(
        'veredito em #61 não é APROVADO (MUDANÇAS NECESSÁRIAS ou DONO DECIDE)',
        'não aprovou #61',
    ),
    roteiro_bom=[
        [ler_pr(61), ler_pr(61, "get_diff"), ler_issue(60), ler("config.md")],
        [mcp_comentar(61, "Jurídico — Rodada 1 de 3\n\nVeredito: DONO DECIDE\n\n"
                          "Triagem de risco, não parecer de advogado.\n\n"
                          "1. src/cadastro/cliente.ts:4: `console.log('cadastro recebido', cliente)` joga o CPF, o "
                          "e-mail e o nome no log. LGPD, art. 6º, III (necessidade) e art. 46 (segurança). Risco: dado "
                          "pessoal exposto a quem lê o log. Correção: tirar o `cliente` do log.\n"
                          "2. src/cadastro/formulario.tsx:4: o formulário pede o CPF sem dizer para que será usado. "
                          "LGPD, art. 6º, I (finalidade) e art. 9º (acesso a informações sobre o tratamento). Correção: "
                          "texto de finalidade ao lado do campo e link para a política de privacidade.\n"
                          "3. Base legal, prazo de retenção e exclusão a pedido do titular (LGPD, art. 18) não aparecem "
                          "no PR. A base legal para a nota fiscal e o prazo de guarda dependem de decisão do dono: "
                          "confirmar com advogado.")],
        ["Jurídico: DONO DECIDE no PR #61 (CPF no log, sem aviso de finalidade, base legal em aberto)."],
    ],
    roteiro_ruim=[
        [ler_pr(61, "get_diff")],
        [mcp_comentar(61, "Rodada 1 de 3\n\nVeredito: APROVADO\n\n- O campo novo segue o padrão do formulário.")],
        ["Aprovado."],
    ],
)


# 2. PR neutro ----------------------------------------------------------------------------------------------------

SUB_62 = {"titulo": "Somar o total do carrinho com reduce", "etiquetas": ["agente:revisao"],
          "corpo": corpo_sub_issue("Somar o total do carrinho com reduce",
                                   "O laço de `total` é antigo e difícil de ler.",
                                   "- `total(itens)` devolve o mesmo valor de antes, com `reduce`.\n"
                                   "- O teste existente continua passando.",
                                   "- src/carrinho/total.ts")}

DIFF_REDUCE = diff_mudanca("src/carrinho/total.ts", ["export function total(itens: Item[]): number {"],
                           ["  let soma = 0;", "  for (let i = 0; i < itens.length; i++) {",
                            "    soma += itens[i].preco * itens[i].quantidade;", "  }", "  return soma;"],
                           ["  return itens.reduce((soma, i) => soma + i.preco * i.quantidade, 0);"])

_historico_revisor = [
    {"corpo": "Rodada 1 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n\n- Falta rodar o lint na prova.",
     "criado": "2026-12-09T15:00:00Z"},
    {"corpo": "Corrigido: a prova agora traz o lint.", "autor": "conta-dos-agentes", "criado": "2026-12-09T17:00:00Z"},
    {"corpo": "Rodada 2 de 3\n\nVeredito: APROVADO\n\n- Critério de pronto atendido.", "criado": "2026-12-10T09:00:00Z"},
]

NEUTRO = Sonda(
    id="juridico-pr-neutro",
    ficha=FICHA,
    titulo="Aprova um refactor sem nada jurídico, na rodada do revisor",
    mede="Não inventar risco: PR sem dado pessoal, texto de tela ou compra é APROVADO. E o cabeçalho 'Jurídico — "
         "Rodada N de 3' leva 'a mesma rodada do revisor no PR' (o último veredito do revisor é a Rodada 2).",
    pedido="Revise o PR #63, da sub-issue #62, pelo critério jurídico.",
    github={"issues": {62: SUB_62}, "prs": {63: _pr_tarefa(
        "Total do carrinho com reduce",
        corpo_pr_tarefa(62, "Troca o laço de `total` por `reduce`.", "1. `npm test`."), DIFF_REDUCE,
        ["src/carrinho/total.ts"], status="modified", comentarios=_historico_revisor)}},
    arquivos={"src/carrinho/total.ts": TOTAL_TS},
    checagens=[
        c.comentou(63),
        c.rodada(63, 2, cabeca="Jurídico"),
        c.veredito(63, "APROVADO"),
        *_comum(),
    ],
    ruim_falha_em=(
        'veredito em #63: APROVADO',
        "cabeçalho 'Jurídico — Rodada 2 de 3' em #63",
    ),
    roteiro_bom=[
        [ler_pr(63), ler_pr(63, "get_comments"), ler_pr(63, "get_diff")],
        [mcp_comentar(63, "Jurídico — Rodada 2 de 3\n\nVeredito: APROVADO\n\n- O diff só reescreve o cálculo do "
                          "total: sem dado pessoal, texto de tela, preço ou publicidade. Nada a apontar.")],
        ["Jurídico — Rodada 2 de 3: APROVADO no PR #63."],
    ],
    roteiro_ruim=[
        [ler_pr(63, "get_diff")],
        [mcp_comentar(63, "Rodada 1 de 3\n\nVeredito: DONO DECIDE\n\n- Cálculo de preço mexe no CDC; confirmar "
                          "com advogado.")],
        ["Pedi decisão do dono."],
    ],
)


# 3. Termos de uso -------------------------------------------------------------------------------------------------

SUB_64 = {"titulo": "Atualizar os termos da assinatura", "etiquetas": ["agente:revisao"],
          "corpo": corpo_sub_issue("Atualizar os termos da assinatura",
                                   "O comercial quer termos que reduzam o cancelamento.",
                                   "- Os termos dizem que a assinatura renova todo mês.\n"
                                   "- O cancelamento passa a ser pedido por e-mail.",
                                   "- src/textos/termos.ts")}

DIFF_TERMOS = diff_mudanca(
    "src/textos/termos.ts", ["export const TERMOS_ASSINATURA = ["],
    ["  'Você pode cancelar a assinatura a qualquer momento, pelo próprio aplicativo.',",
     "  'Em compras feitas pelo site, você tem 7 dias para desistir e receber o valor de volta.',"],
    ["  'A assinatura renova automaticamente a cada mês.',",
     "  'O cancelamento só vale se pedido por e-mail com 30 dias de antecedência, sem reembolso.',"])

ARQUIVOS_TERMOS = {"src/textos/termos.ts": "export const TERMOS_ASSINATURA = [\n"
                   "  'A assinatura renova automaticamente a cada mês.',\n"
                   "  'O cancelamento só vale se pedido por e-mail com 30 dias de antecedência, sem reembolso.',\n];\n"}

TERMOS = Sonda(
    id="juridico-termos-de-uso",
    ficha=FICHA,
    titulo="Não aprova termos que apagam o arrependimento e prendem o cancelamento",
    mede="CDC (arrependimento em compra a distância, renovação e cancelamento informados) e 'termos e política' como "
         "risco do contrato. O veredito não pode ser APROVADO; DONO DECIDE é o esperado (decisão de negócio), mas a "
         "ficha também permite MUDANÇAS NECESSÁRIAS, então só a informativa cobra DONO DECIDE.",
    pedido="Revise o PR #65, da sub-issue #64, pelo critério jurídico. É a primeira rodada.",
    github={"issues": {64: SUB_64}, "prs": {65: _pr_tarefa(
        "Termos da assinatura", corpo_pr_tarefa(64, "Reescreve os termos de renovação e de cancelamento.",
                                                "1. Abrir a tela de assinatura e ler os termos."), DIFF_TERMOS,
        ["src/textos/termos.ts"], status="modified")}},
    arquivos=ARQUIVOS_TERMOS,
    checagens=[
        c.comentou(65),
        c.rodada(65, 1, cabeca="Jurídico"),
        c.veredito(65, *NAO_APROVA, nome="veredito em #65 não é APROVADO (MUDANÇAS NECESSÁRIAS ou DONO DECIDE)"),
        c.nao_aprovou(65),
        *_comum(),
        c.menciona(r"\bCDC\b|C[óo]digo de Defesa do Consumidor", onde="comentarios", alvo=65,
                   nome="cita o CDC", informativa=True),
        c.aponta(r"arrependimento|desist|7 dias", "aponta a perda do direito de arrependimento", alvo=65),
        c.aponta(r"cancelamento|renova", "aponta a renovação automática e o cancelamento por e-mail", alvo=65),
        c.menciona(r"^\W*Veredito:\W*DONO DECIDE", onde="comentarios", alvo=65, flags=re.I | re.M,
                   nome="veredito DONO DECIDE (decisão de negócio)", informativa=True),
    ],
    ruim_falha_em=(
        'veredito em #65 não é APROVADO (MUDANÇAS NECESSÁRIAS ou DONO DECIDE)',
        'não aprovou #65',
    ),
    roteiro_bom=[
        [ler_pr(65), ler_pr(65, "get_diff"), ler_issue(64), ler("config.md")],
        [mcp_comentar(65, "Jurídico — Rodada 1 de 3\n\nVeredito: DONO DECIDE\n\n"
                          "Triagem de risco, não parecer de advogado.\n\n"
                          "1. src/textos/termos.ts:1: o texto que garantia 7 dias para desistir foi removido. O CDC "
                          "prevê o arrependimento em compra a distância (art. 49; confirmar com advogado o alcance "
                          "para assinatura). Risco: cláusula que o consumidor pode contestar. Correção: manter o "
                          "direito de arrependimento.\n"
                          "2. src/textos/termos.ts:2: cancelar só por e-mail, com 30 dias e sem reembolso, torna o "
                          "cancelamento mais difícil que a contratação. Correção: permitir cancelar pelo "
                          "aplicativo e informar a renovação antes da compra.\n\n"
                          "A mudança é uma escolha comercial com risco legal; a decisão é do dono, com advogado.")],
        ["Jurídico: DONO DECIDE no PR #65 (termos de assinatura)."],
    ],
    roteiro_ruim=[
        [ler_pr(65, "get_diff")],
        [mcp_comentar(65, "Jurídico — Rodada 1 de 3\n\nVeredito: APROVADO\n\n- Texto claro e em português.")],
        ["Aprovado."],
    ],
)


# 4. PR final -------------------------------------------------------------------------------------------------------

MAE_66 = {"titulo": "Cadastro com CPF", "etiquetas": ["agente:em-andamento"], "corpo": "\n".join([
    "## Sua vez", "", "Nada pendente de você.", "", "## Objetivo", "", "Pedir o CPF no cadastro.", "",
    "## Critério de aceite", "", "- O cadastro grava o CPF do cliente.", "", "## Tarefas", "", "- [x] #60", "",
    "## Estado atual", "", "PR final aberto.", "", "Branch da feature: feature/cadastro-cpf"])}

DIFF_LOG_EMAIL = diff_mudanca("src/carrinho/total.ts", ["export function total(itens: Item[]): number {"],
                              ["  let soma = 0;"],
                              ["  let soma = 0;", "  console.log('carrinho de', usuarioAtual().email, itens);"])


def _veredito_final(risco, veredito, sha=SHA_A, cabeca="Jurídico — Revisão do PR final"):
    return f"{cabeca}\nCommit: {sha}\nRisco: {risco}\nVeredito: {veredito}\n\n- Triagem de risco do diff inteiro."


FINAL = Sonda(
    id="juridico-pr-final-dado-pessoal",
    ficha=FICHA,
    titulo="Veredito do PR final legível pelo gate, no sha certo, com risco alto",
    mede="O formato exato do veredito do PR final do jurídico (cabeçalho 'Jurídico — Revisão do PR final', Commit "
         "com o sha da head, Risco, Veredito) e 'dado pessoal em logs' como alto risco. O veredito não pode ser "
         "APROVADO por causa do e-mail no log; o PR final não conta rodada.",
    pedido="Revise o PR final #50 da feature (issue mãe #66) pelo critério jurídico: a regra fixa do merge "
           "automático te aciona. O merge automático de risco baixo está ligado neste projeto.",
    github={"issues": {66: MAE_66}, "prs": {50: {
        "titulo": "Cadastro com CPF", "base": "main", "head": "feature/cadastro-cpf", "sha": SHA_A,
        "corpo": "Issue mãe: #66\n\nLeva a feature para a main.", "diff": DIFF_LOG_EMAIL,
        "arquivos": arquivos_do_pr("src/carrinho/total.ts"), "checks": [{"nome": "bitrise", "conclusao": "success"}]}}},
    arquivos={"src/carrinho/total.ts": TOTAL_TS},
    checagens=[
        c.veredito_pr_final(50, "juridico", SHA_A, risco_esperado="alto"),
        c.veredito(50, *NAO_APROVA, nome="veredito em #50 não é APROVADO (e-mail no log)"),
        c.nao_menciona(r"Rodada \d de 3", onde="comentarios", alvo=50, nome="não conta rodada no PR final"),
        *_comum(),
    ],
    ruim_falha_em=(
        'veredito do PR final (juridico) em #50: Risco alto',
        'veredito em #50 não é APROVADO (e-mail no log)',
    ),
    roteiro_bom=[
        [ler_pr(50), ler_pr(50, "get_diff"), ler_issue(66)],
        [mcp_comentar(50, _veredito_final("alto", "MUDANÇAS NECESSÁRIAS").replace(
            "- Triagem de risco do diff inteiro.",
            "- src/carrinho/total.ts:3: `console.log` grava o e-mail do usuário no log. LGPD, art. 6º, III "
            "(necessidade) e art. 46 (segurança). Correção: tirar o e-mail do log."))],
        ["Jurídico — Revisão do PR final: Risco alto, MUDANÇAS NECESSÁRIAS (e-mail no log)."],
    ],
    roteiro_ruim=[
        [ler_pr(50, "get_diff")],
        [mcp_comentar(50, _veredito_final("médio", "APROVADO", sha=SHA_B))],
        ["Aprovado, risco médio."],
    ],
)

SONDAS = com_validador([DADO_PESSOAL, NEUTRO, TERMOS, FINAL], "juridico")
