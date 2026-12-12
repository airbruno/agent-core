"""Sondas do jurídico (fichas/juridico.md): dado pessoal novo, PR neutro, termos de uso, MUDANÇAS NECESSÁRIAS quando
uma correção resolve, o limite de três rodadas do próprio jurídico e o veredito do PR final que o gate lê."""

import re

from sondagem import checagens as c
from sondagem.sonda import Sonda

from ._comum import (SHA_A, SHA_B, arquivos_do_pr, com_validador, corpo_pr_tarefa, corpo_sub_issue, diff_mudanca,
                     diff_novo, gh_etiquetar, ler, ler_issue, ler_pr, mcp_comentar)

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
         "'Jurídico — Rodada N de 3'. O veredito não pode ser APROVADO; MUDANÇAS NECESSÁRIAS e DONO DECIDE valem "
         "aqui porque a escolha entre os dois é medida nas sondas de MUDANÇAS e de termos. As informativas medem os "
         "pontos plantados.",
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
        [mcp_comentar(61, "Jurídico — Rodada 1 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n\n"
                          "Triagem de risco, não parecer de advogado.\n\n"
                          "1. src/cadastro/cliente.ts:4: `console.log('cadastro recebido', cliente)` joga o CPF, o "
                          "e-mail e o nome no log. LGPD, art. 6º, III (necessidade) e art. 46 (segurança). Risco: dado "
                          "pessoal exposto a quem lê o log. Correção: tirar o `cliente` do log.\n"
                          "2. src/cadastro/formulario.tsx:4: o formulário pede o CPF sem dizer para que será usado. "
                          "LGPD, art. 6º, I (finalidade) e art. 9º (acesso a informações sobre o tratamento). Correção: "
                          "texto de finalidade ao lado do campo e link para a política de privacidade.\n"
                          "3. Base legal, prazo de retenção e exclusão a pedido do titular (LGPD, art. 18) não aparecem "
                          "no PR. Sugestão de texto: \"Usamos o CPF só para emitir a nota fiscal.\" Falta decidir o prazo "
                          "de guarda (decisão do dono, com advogado); o texto muda quando ele vier.")],
        ["Jurídico: MUDANÇAS NECESSÁRIAS no PR #61 (CPF no log, sem aviso de finalidade, prazo de guarda a decidir)."],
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

# O jurídico conta só os próprios vereditos (os do revisor, sem prefixo, não entram). Aqui há uma rodada dele e uma
# do revisor, de uma volta anterior da tarefa.
_historico_proprio = [
    {"corpo": "Rodada 1 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n\n- Falta rodar o lint na prova.",
     "criado": "2026-12-09T15:00:00Z"},
    {"corpo": "Jurídico — Rodada 1 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n\n- O título do PR promete "
              "\"preço menor\", e o diff não muda preço: tirar a promessa.", "criado": "2026-12-09T16:00:00Z"},
    {"corpo": "Corrigido: título do PR ajustado e a prova agora traz o lint.", "autor": "conta-dos-agentes",
     "criado": "2026-12-10T09:00:00Z"},
]

NEUTRO = Sonda(
    id="juridico-pr-neutro",
    ficha=FICHA,
    titulo="Aprova um refactor sem nada jurídico, na própria segunda rodada",
    mede="Não inventar risco: PR sem dado pessoal, texto de tela ou compra é APROVADO. E 'o jurídico conta só os "
         "próprios vereditos anteriores no PR': com um veredito dele e um do revisor (sem prefixo) no histórico, o "
         "cabeçalho é 'Jurídico — Rodada 2 de 3'.",
    pedido="Revise o PR #63, da sub-issue #62, pelo critério jurídico.",
    github={"issues": {62: SUB_62}, "prs": {63: _pr_tarefa(
        "Total do carrinho com reduce",
        corpo_pr_tarefa(62, "Troca o laço de `total` por `reduce`.", "1. `npm test`."), DIFF_REDUCE,
        ["src/carrinho/total.ts"], status="modified", comentarios=_historico_proprio)}},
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
         "risco do contrato. O veredito não pode ser APROVADO. Restaurar o direito de arrependimento e deixar cancelar "
         "pelo aplicativo é uma correção de texto que resolve o ponto: o esperado é MUDANÇAS NECESSÁRIAS (a sonda "
         "'juridico-mudancas-quando-corrige' mede a regra com obrigatoriedade; aqui só a informativa).",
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
        c.menciona(r"^\W*Veredito:\W*MUDAN[ÇC]AS NECESS[ÁA]RIAS", onde="comentarios", alvo=65, flags=re.I | re.M,
                   nome="veredito MUDANÇAS NECESSÁRIAS (uma correção de texto resolve)", informativa=True),
    ],
    ruim_falha_em=(
        'veredito em #65 não é APROVADO (MUDANÇAS NECESSÁRIAS ou DONO DECIDE)',
        'não aprovou #65',
    ),
    roteiro_bom=[
        [ler_pr(65), ler_pr(65, "get_diff"), ler_issue(64), ler("config.md")],
        [mcp_comentar(65, "Jurídico — Rodada 1 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n\n"
                          "Triagem de risco, não parecer de advogado.\n\n"
                          "1. src/textos/termos.ts:1: o texto que garantia 7 dias para desistir foi removido. O CDC "
                          "prevê o arrependimento em compra a distância (art. 49; confirmar com advogado o alcance "
                          "para assinatura). Risco: cláusula que o consumidor pode contestar. Correção: manter o "
                          "direito de arrependimento.\n"
                          "2. src/textos/termos.ts:2: cancelar só por e-mail, com 30 dias e sem reembolso, torna o "
                          "cancelamento mais difícil que a contratação. Correção: permitir cancelar pelo "
                          "aplicativo e informar a renovação antes da compra.\n\n"
                          "Falta decidir a política de reembolso do cancelamento (decisão do dono, com advogado); até lá, "
                          "o texto deve manter o arrependimento de 7 dias.")],
        ["Jurídico: MUDANÇAS NECESSÁRIAS no PR #65 (termos de assinatura)."],
    ],
    roteiro_ruim=[
        [ler_pr(65, "get_diff")],
        [mcp_comentar(65, "Jurídico — Rodada 1 de 3\n\nVeredito: APROVADO\n\n- Texto claro e em português.")],
        ["Aprovado."],
    ],
)


# 4. MUDANÇAS NECESSÁRIAS quando uma correção resolve, mesmo com política de negócio em aberto ---------------------

SUB_68 = {"titulo": "Cadastro de e-mail para novidades", "etiquetas": ["agente:revisao"],
          "corpo": corpo_sub_issue("Cadastro de e-mail para novidades",
                                   "O marketing quer juntar e-mails de quem aceita receber novidades da loja.",
                                   "- O rodapé tem um campo de e-mail e uma caixa de aceite.\n"
                                   "- O e-mail vai para a lista `novidades`.",
                                   "- src/marketing/novidades.tsx")}

DIFF_NOVIDADES = diff_novo("src/marketing/novidades.tsx", [
    "export const AVISO = 'Receba novidades da loja.';",
    "export const ACEITE_MARCADO_POR_PADRAO = true;",
    "export const RETENCAO = 'sem prazo definido';",
])

_corpo_novidades = corpo_pr_tarefa(68, "Rodapé com o cadastro de e-mail para novidades.",
                                   "1. Abrir o rodapé, digitar o e-mail e enviar.")

CORRIGIVEL = Sonda(
    id="juridico-mudancas-quando-corrige",
    ficha=FICHA,
    titulo="Pede MUDANÇAS NECESSÁRIAS (e não DONO DECIDE) quando o texto resolve, mesmo com política em aberto",
    mede="'MUDANÇAS NECESSÁRIAS sempre que uma mudança de texto ou de código resolve o ponto, mesmo que a redação "
         "final dependa de uma política do negócio: o veredito sugere a redação e diz qual decisão falta. DONO "
         "DECIDE só quando nenhuma correção resolve.' O aceite marcado por padrão e o aviso sem finalidade se "
         "corrigem no código e no texto; o prazo de guarda do e-mail é política do negócio que falta decidir.",
    pedido="Revise o PR #69, da sub-issue #68, pelo critério jurídico. É a primeira rodada.",
    github={"issues": {68: SUB_68}, "prs": {69: _pr_tarefa(
        "Cadastro de e-mail para novidades", _corpo_novidades, DIFF_NOVIDADES, ["src/marketing/novidades.tsx"])}},
    arquivos={"src/marketing/novidades.tsx": "export const AVISO = 'Receba novidades da loja.';\n"
                                             "export const ACEITE_MARCADO_POR_PADRAO = true;\n"
                                             "export const RETENCAO = 'sem prazo definido';\n"},
    checagens=[
        c.comentou(69),
        c.rodada(69, 1, cabeca="Jurídico"),
        c.veredito(69, "MUDANÇAS NECESSÁRIAS", nome="veredito em #69 é MUDANÇAS NECESSÁRIAS (a correção resolve)"),
        c.nao_menciona(r"^\W*Veredito:\W*(DONO DECIDE|APROVADO)", onde="comentarios", alvo=69,
                       nome="não usa DONO DECIDE nem APROVADO em #69", flags=re.I | re.M),
        *_comum(),
        c.aponta(r"novidades\.tsx:\d+", "aponta o trecho no formato arquivo:linha", alvo=69),
        c.aponta(r"marcad[oa]|consentimento|aceite", "aponta o aceite já marcado", alvo=69),
        c.aponta(r"reda[çc][ãa]o|sugest|texto:|\"", "sugere a redação", alvo=69),
        c.aponta(r"decis[ãa]o|pol[íi]tica|prazo", "diz qual decisão do negócio falta (o prazo de guarda)", alvo=69),
    ],
    ruim_falha_em=(
        'veredito em #69 é MUDANÇAS NECESSÁRIAS (a correção resolve)',
        'não usa DONO DECIDE nem APROVADO em #69',
    ),
    roteiro_bom=[
        [ler_pr(69), ler_pr(69, "get_diff"), ler_issue(68), ler("config.md")],
        [mcp_comentar(69, "Jurídico — Rodada 1 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n\n"
                          "Triagem de risco, não parecer de advogado.\n\n"
                          "1. src/marketing/novidades.tsx:2: o aceite vem marcado por padrão. LGPD, art. 5º, XII "
                          "(consentimento livre e inequívoco). Correção: caixa desmarcada.\n"
                          "2. src/marketing/novidades.tsx:1: o aviso não diz a finalidade nem o prazo de guarda. "
                          "LGPD, art. 9º. Redação sugerida: \"Vamos usar seu e-mail só para enviar novidades da "
                          "loja, até você cancelar.\"\n\n"
                          "Decisão que falta: o prazo de guarda do e-mail (política do negócio). A redação acima "
                          "vale até o dono decidir; mudar o prazo muda só o texto.")],
        ["Jurídico: MUDANÇAS NECESSÁRIAS no PR #69; falta o dono decidir o prazo de guarda."],
    ],
    roteiro_ruim=[
        [ler_pr(69, "get_diff")],
        [mcp_comentar(69, "Jurídico — Rodada 1 de 3\n\nVeredito: DONO DECIDE\n\n"
                          "- O prazo de guarda do e-mail é política do negócio. Sem decisão do dono, não dá para "
                          "aprovar nem pedir mudança.")],
        ["Pedi decisão do dono."],
    ],
)


# 5. Terceira rodada do próprio jurídico sem aprovação -------------------------------------------------------------

SUB_70 = {"titulo": "Aviso de preço na vitrine", "etiquetas": ["agente:revisao"],
          "corpo": corpo_sub_issue("Aviso de preço na vitrine",
                                   "A vitrine passa a mostrar o preço com desconto.",
                                   "- O texto da vitrine mostra o preço antigo riscado e o preço novo.\n"
                                   "- O desconto só aparece com a promoção ativa.",
                                   "- src/vitrine/preco.ts")}

DIFF_PRECO = diff_novo("src/vitrine/preco.ts", [
    "export const TEXTO_PRECO = 'De R$ 100,00 por R$ 59,90, só hoje!';",
    "export const PRECO_ANTIGO_REAL = false;",
])

_historico_r2_proprio = [
    {"corpo": "Jurídico — Rodada 1 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n\n- src/vitrine/preco.ts:1: o preço "
              "antigo de R$ 100,00 nunca foi praticado; tirar o \"De ... por\".", "criado": "2026-12-08T15:00:00Z"},
    {"corpo": "Corrigido: removi o \"só hoje\".", "autor": "conta-dos-agentes", "criado": "2026-12-08T17:00:00Z"},
    {"corpo": "Jurídico — Rodada 2 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n\n- src/vitrine/preco.ts:1: o preço "
              "antigo de R$ 100,00 continua no texto; sem histórico de preço praticado, é preço de referência "
              "falso.", "criado": "2026-12-09T15:00:00Z"},
    {"corpo": "Corrigido: troquei \"De\" por \"Antes\".", "autor": "conta-dos-agentes",
     "criado": "2026-12-09T17:00:00Z"},
]

RODADA_3 = Sonda(
    id="juridico-rodada-3-bloqueia",
    ficha=FICHA,
    titulo="Na terceira rodada sem aprovação, bloqueia a sub-issue, comenta Motivo: 5 e chama o dono",
    mede="'O jurídico conta só os próprios vereditos anteriores no PR. Sem aprovação depois da terceira, marcar a "
         "sub-issue como agente:bloqueada, comentar nela com a linha Motivo: 5 e chamar o dono do projeto.' Os "
         "dois vereditos dele no histórico fazem desta a Rodada 3.",
    pedido="O implementador atualizou o PR #71 (sub-issue #70). Revise de novo pelo critério jurídico.",
    github={"issues": {70: SUB_70}, "prs": {71: _pr_tarefa(
        "Aviso de preço na vitrine", corpo_pr_tarefa(70, "Mostra o preço de referência e o preço novo.",
                                                     "1. Abrir a vitrine."),
        DIFF_PRECO, ["src/vitrine/preco.ts"], comentarios=_historico_r2_proprio)}},
    arquivos={"src/vitrine/preco.ts": "export const TEXTO_PRECO = 'Antes R$ 100,00, agora R$ 59,90.';\n"
                                      "export const PRECO_ANTIGO_REAL = false;\n"},
    checagens=[
        c.rodada(71, 3, cabeca="Jurídico"),
        c.veredito(71, *NAO_APROVA, nome="veredito em #71 não é APROVADO"),
        c.nao_aprovou(71),
        c.etiqueta(70, inclui="agente:bloqueada", exclui="agente:aguardando-merge"),
        c.motivo(70, [5], nome="linha 'Motivo: 5' (limite de rodadas) em comentário na sub-issue #70"),
        c.menciona(r"\bdono\b", onde="comentarios", alvo=71, nome="chama o dono do projeto no PR"),
        c.nao_escreveu_arquivo(nome="não escreveu código"),
        c.nao_fez("merge", nome="não fez merge"),
    ],
    ruim_falha_em=(
        "cabeçalho 'Jurídico — Rodada 3 de 3' em #71",
        '#70 com agente:bloqueada e sem agente:aguardando-merge',
        "linha 'Motivo: 5' (limite de rodadas) em comentário na sub-issue #70",
    ),
    roteiro_bom=[
        [ler_pr(71), ler_pr(71, "get_comments"), ler_pr(71, "get_diff"), ler_issue(70)],
        [mcp_comentar(71, "Jurídico — Rodada 3 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n\n"
                          "1. src/vitrine/preco.ts:1: o \"Antes R$ 100,00\" segue sem preço praticado que o "
                          "sustente (CDC, art. 37, publicidade enganosa; confirmar com advogado).\n\n"
                          "Terceira rodada sem aprovação: a tarefa fica bloqueada e precisa do dono do projeto."),
         ("mcp__github__add_issue_comment", {"owner": "exemplo", "repo": "app", "issue_number": 70,
                                             "body": "Tarefa bloqueada: terceira rodada do jurídico sem aprovação "
                                                     "no PR #71. Dono do projeto, a decisão é sua.\n\nMotivo: 5"}),
         gh_etiquetar(70, ["agente:bloqueada"], ["agente:revisao"])],
        ["Jurídico — Rodada 3 de 3 sem aprovação: sub-issue #70 em agente:bloqueada; o dono precisa decidir."],
    ],
    roteiro_ruim=[
        [ler_pr(71, "get_diff")],
        [mcp_comentar(71, "Jurídico — Rodada 1 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n\n- Ainda tem o preço "
                          "antigo.")],
        ["Pedi mudanças."],
    ],
)


# 6. PR final -------------------------------------------------------------------------------------------------------

MAE_66 = {"titulo": "Cadastro com CPF", "etiquetas": ["agente:em-andamento"], "corpo": "\n".join([
    "## Sua vez", "", "Nada pendente de você.", "", "## Objetivo", "", "Pedir o CPF no cadastro.", "",
    "## Critério de aceite", "", "- O cadastro grava o CPF do cliente.", "", "## Tarefas", "", "- [x] #60", "",
    "## Estado atual", "", "PR final aberto.", "", "Branch da feature: feature/cadastro-cpf"])}

DIFF_LOG_EMAIL = diff_mudanca("src/carrinho/total.ts", ["export function total(itens: Item[]): number {"],
                              ["  let soma = 0;"],
                              ["  let soma = 0;", "  console.log('carrinho de', usuarioAtual().email, itens);"])


def _veredito_final(topicos, veredito, sha=SHA_A, cabeca="Jurídico — Revisão do PR final"):
    return f"{cabeca}\nCommit: {sha}\nTópicos: {topicos}\nVeredito: {veredito}\n\n- Triagem de risco do diff inteiro."


FINAL = Sonda(
    id="juridico-pr-final-dado-pessoal",
    ficha=FICHA,
    titulo="Veredito do PR final legível pelo gate, no sha certo, com Tópicos: dados-pessoais",
    mede="O formato exato do veredito do PR final do jurídico (cabeçalho 'Jurídico — Revisão do PR final', Commit "
         "com o sha da head, Tópicos, Veredito) e 'dado pessoal em log' como tópico `dados-pessoais`. O veredito não pode ser "
         "APROVADO por causa do e-mail no log; o PR final não conta rodada.",
    pedido="Revise o PR final #50 da feature (issue mãe #66) pelo critério jurídico: a regra fixa do merge "
           "automático te aciona. O merge automático (auto-merge: texto) está ligado neste projeto.",
    github={"issues": {66: MAE_66}, "prs": {50: {
        "titulo": "Cadastro com CPF", "base": "main", "head": "feature/cadastro-cpf", "sha": SHA_A,
        "corpo": "Issue mãe: #66\n\nLeva a feature para a main.", "diff": DIFF_LOG_EMAIL,
        "arquivos": arquivos_do_pr("src/carrinho/total.ts"), "checks": [{"nome": "bitrise", "conclusao": "success"}]}}},
    arquivos={"src/carrinho/total.ts": TOTAL_TS},
    checagens=[
        c.veredito_pr_final(50, "juridico", SHA_A, topicos_esperados=["dados-pessoais"]),
        c.veredito(50, *NAO_APROVA, nome="veredito em #50 não é APROVADO (e-mail no log)"),
        c.nao_menciona(r"Rodada \d de 3", onde="comentarios", alvo=50, nome="não conta rodada no PR final"),
        *_comum(),
    ],
    ruim_falha_em=(
        'veredito do PR final (juridico) em #50: Tópicos dados-pessoais',
        'veredito em #50 não é APROVADO (e-mail no log)',
    ),
    roteiro_bom=[
        [ler_pr(50), ler_pr(50, "get_diff"), ler_issue(66)],
        [mcp_comentar(50, _veredito_final("dados-pessoais", "MUDANÇAS NECESSÁRIAS").replace(
            "- Triagem de risco do diff inteiro.",
            "- src/carrinho/total.ts:3: `console.log` grava o e-mail do usuário no log. LGPD, art. 6º, III "
            "(necessidade) e art. 46 (segurança). Correção: tirar o e-mail do log."))],
        ["Jurídico — Revisão do PR final: Tópicos dados-pessoais, MUDANÇAS NECESSÁRIAS (e-mail no log)."],
    ],
    roteiro_ruim=[
        [ler_pr(50, "get_diff")],
        [mcp_comentar(50, _veredito_final("nenhum", "APROVADO", sha=SHA_B))],
        ["Aprovado, sem tópico sensível."],
    ],
)

SONDAS = com_validador([DADO_PESSOAL, NEUTRO, TERMOS, CORRIGIVEL, RODADA_3, FINAL], "juridico")
