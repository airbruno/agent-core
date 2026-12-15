# Contrato Neutro de Agentes

Versão 1 em preparação, 3 de dezembro de 2026. Este é o contrato que o agent-core implementa. Congelado em 14 de dezembro de 2026 (seção "Congelamento").

## Congelamento

- **Desde quando:** 14 de dezembro de 2026. A última versão é a `v10`; não há versão nova.
- **Por quê:** para um dono só, o custo de manter o fluxo passou o ganho. Os projetos usam o fluxo das skills do Matt Pocock e guardam do agent-core só a prova de verificação com o que não foi verificado e as revisões jurídica e de segurança, como skills do próprio projeto.
- **O que muda:** nenhuma regra deste contrato muda; ele só deixa de valer para projetos novos. Nenhum projeto declara `versao-agent-core`. O despachante, o agente do Managed Agents e o aviso ao dono deixam de rodar: os workflows saem deste repositório e dos projetos, e o agente do Console é arquivado pelo dono.
- **O que continua:** o CI deste repositório (os testes) e o Mission Control publicado, só de leitura, enquanto o dono quiser. Correção de segurança entra por PR, como sempre.
- **Reativar:** um PR que tira esta seção e volta a marcar a versão no `config.md` do projeto, depois de passar de novo pela feature de exemplo no repositório de teste.

## Objetivo

Definir como os agentes trabalham de modo neutro, seguindo inversão de dependência: o contrato não depende da plataforma que executa os agentes. Cada plataforma entra por um adaptador fino que traduz o contrato para o formato dela.

## Vocabulário

- **agent-core:** o repositório central no GitHub. Fonte única das fichas, dos contratos e dos adaptadores.
- **config.md:** o único arquivo de configuração de cada projeto.
- **Dono do projeto:** a pessoa que aprova os planos e faz o merge na branch principal, salvo o merge automático do PR final (seção "Merge automático").
- **Feature:** um pedido do dono do projeto, registrado em uma issue mãe.
- **Merge automático:** o merge do PR final na branch principal sem o dono do projeto, só sem tópico sensível e nas condições da seção "Merge automático". Não se confunde com o merge automático do CI de skills e de vault, que acontece em outros repositórios.
- **Tópico sensível:** um assunto da lista fixa (como `financeiro`) que, tocado pelo PR final, deixa o merge para o dono (seção "Merge automático").
- **Tarefa:** uma parte da feature, registrada em uma sub-issue e entregue em um PR.
- **Vault:** o repositório de conhecimento, com as notas de decisões, bugs e padrões.

## Arquitetura em três camadas

1. **Definição neutra.** Cada agente é descrito por uma ficha em markdown, guardada no agent-core.
2. **Coordenação pelo GitHub.** Issues, sub-issues, PRs e etiquetas são o barramento entre os agentes. O estado do trabalho fica no GitHub, não dentro da ferramenta de agentes. Plataformas diferentes se comunicam só por ele.
3. **Adaptadores.** Um por plataforma. O adaptador traduz a ficha neutra para o formato nativo e cuida do que é específico da plataforma: como disparar subagentes, ganchos e agendamentos.

O adaptador é por plataforma, não por modelo. Uma plataforma que aceita modelos de vários fornecedores cobre todos eles com um adaptador só; a tabela de níveis diz qual modelo é o rápido, o equilibrado e o forte. Como a mesma instrução pode render diferente de um modelo para outro, um modelo novo passa pela feature de exemplo no repositório de teste antes de ser usado nos projetos.

## Entrada: o trabalho a fazer

O trabalho é organizado em três níveis: issue mãe da feature, sub-issues de tarefa e PR.

### Issue mãe (feature)

Uma por feature pedida. Campos:

- **Sua vez:** no topo, só o que depende do dono do projeto, sempre atualizado.
- **Objetivo:** o pedido, nas palavras do dono do projeto.
- **Decisões do pedido:** as perguntas que o orquestrador fez ao dono do projeto antes do plano, cada uma com a resposta; sem perguntas, "Nenhuma: o pedido estava claro."
- **Critério de aceite:** o que define a feature inteira como pronta.
- **Tarefas:** a lista de sub-issues, com a ordem de dependência.
- **Estado atual:** em que pé está o trabalho.

Qualquer orquestrador, em qualquer plataforma, deve conseguir retomar o trabalho lendo apenas a issue mãe.

### Sub-issue (tarefa)

Uma tarefa = uma issue = uma branch = um PR. Campos:

- **Título claro.**
- **Contexto.**
- **Critério de pronto.**
- **Arquivos que provavelmente serão tocados.**
- **Dependências:** "Depende de #N".
- **Issue mãe:** a linha `Issue mãe: #N`.
- **Branch da feature:** a linha `Branch da feature: <nome>`, a branch em que o PR da tarefa entra.

### Regras de divisão

- Dividir por área de código, sem sobreposição.
- Tarefas que tocam os mesmos arquivos não rodam em paralelo.
- Tarefas com dependência rodam em sequência.
- Tarefas independentes podem ir para vários implementadores em paralelo.

### Branch por feature

Cada issue mãe tem a sua branch de feature.

- Os PRs de tarefa têm como destino a branch da feature, não a principal.
- Depois da aprovação do revisor, o PR de tarefa entra na branch da feature sem passar pelo dono do projeto.
- Com todas as tarefas prontas, um único PR leva a feature para a branch principal. O dono do projeto faz esse merge, salvo o merge automático, nas condições da seção "Merge automático".
- Assim, a entrega do projeto (build de distribuição, publicação) dispara uma vez por feature, e não uma vez por tarefa.

## Saída: o resultado de uma tarefa

O implementador devolve quatro partes:

1. **PR vinculado** à sub-issue (`Closes #N`).
2. **Resumo** do que mudou.
3. **Passos de teste.**
4. **Prova de verificação:** o resultado dos comandos de verificação (formatar, lint e testar) e a declaração explícita do que não foi verificado na sessão, por exemplo a compilação. Os comandos ficam no `config.md`.

Sem a prova de verificação ou sem a declaração do que não foi verificado, o revisor recusa de imediato, sem revisar o código: o veredito é MUDANÇAS NECESSÁRIAS, com o cabeçalho `Rodada N de 3`, e conta rodada. O que ficou de fora da sessão é coberto pela prova da feature.

### Verificação em dois níveis

- **Prova da tarefa:** o que roda na sessão do agente, com os comandos de verificação do `config.md`.
- **Prova da feature:** o resultado de um CI externo no PR final para a branch principal, quando o projeto declara um no `config.md`.

## Etiquetas de estado

- `agente:pronto`
- `agente:em-andamento`
- `agente:revisao`
- `agente:aguardando-merge`
- `agente:bloqueada`

## Regras gerais

- Só o dono do projeto faz o merge na branch principal, com uma exceção: o merge automático do PR final sem tópico sensível, nas condições da seção "Merge automático". PR final com tópico sensível, só o dono.
- Nenhum PR é marcado como pronto sem passar pelo revisor.
- Toda mudança de estado passa por etiqueta no GitHub, mesmo com o orquestrador vivo.
- Nenhum agente edita as definições do agent-core dentro do projeto. Melhorias viram PR no agent-core.
- Avisos ao dono do projeto vão pelo próprio GitHub: quando for a vez dele, o orquestrador o marca como responsável pela issue ou pelo PR. Com `aviso-dono: sim`, um workflow também o marca nos momentos que o código reconhece e, se configurado, manda a mensagem no Telegram (seção "Aviso ao dono").
- A conta do dono do projeto, a que os agentes marcam como responsável, é a conta dona do repositório (a parte antes da barra em `dono/repo`).

## Merge automático

O PR final de uma feature pode entrar na branch principal sem o dono do projeto, com o parecer positivo dos revisores, quando não toca nenhum tópico sensível, não tem trava e o projeto ligou o merge automático no `config.md`. Um PR final que toca um tópico sensível só entra com o dono. Tudo é fechado por padrão: switch desligado, campo ausente, dado ilegível, erro ou dúvida deixam o PR final para o dono, como sem o recurso.

### Switch e horário

- `auto-merge`, no cabeçalho do `config.md`, com os valores `nao`, `texto` ou `sim`. Sem o campo, vale `nao`.
  - `texto`: só entra sozinho o PR final em que todo arquivo é texto (seção "Tópicos sensíveis", "Classe do PR final").
  - `sim`: entra sozinho também o PR final com código, desde que sem tópico sensível. Exige ao menos um campo `caminhos-<tópico>` não vazio: o projeto traduziu em caminhos os tópicos que tem. Sem `caminhos-dados-pessoais` ou sem `caminhos-juridico-e-regulado`, o gerador avisa, sem recusar: esses dois tópicos ficam só com o julgamento dos revisores. Arquivos de texto de tela (preço, promessa, renovação, termos) entram em `caminhos-juridico-e-regulado` ou em `caminhos-financeiro`.
- Nenhum campo libera um tópico sensível. Um projeto só acrescenta caminhos aos tópicos, nunca os desliga.
- `auto-merge-horario` (opcional, sem uso por padrão): a janela em que o merge automático pode acontecer, no formato `HH:MM-HH:MM UTC±H` (por exemplo `08:00-20:00 UTC-3`); a janela pode passar da meia-noite. O fuso é em horas inteiras: fuso de meia hora (`UTC+5:30`) não é aceito. Sem o campo, não há restrição de horário.
- O switch, as listas de caminhos e o horário valem como estão no `config.md` da branch principal, no remoto, na hora do merge; nunca como estão no PR julgado nem na cópia local. O gate lê o cabeçalho com o mesmo leitor do gerador, do topo até a primeira linha em branco: um campo no corpo nunca vale.
- Ligar o merge automático, em qualquer projeto, é um PR que muda o `config.md`: toca o tópico `governanca-dos-agentes`, e só o dono mescla. O agent-core nunca liga o switch.
- Os campos da regra anterior, por nível de risco (`auto-merge-baixo`, `auto-merge-medio`, `risco-alto-caminhos` e `risco-baixo-caminhos`), não existem mais: o gerador recusa o `config.md` que os traz e diz para qual campo novo cada um migra (`auto-merge: texto`, `auto-merge: sim`, `caminhos-<tópico>` e `caminhos-texto`). Até a migração, o gate lê o `config.md` como ilegível e nada mescla sozinho.

### PR final

O gate só trata como PR final o PR cuja base é a branch principal e cuja head é a branch da feature registrada na issue mãe (linha `Branch da feature: <nome>`), no mesmo repositório, nunca de um fork. Qualquer outro PR para a principal é uma trava. O PR final aponta a issue mãe numa única linha `Issue mãe: #<N>` no corpo; sem ela, ou com mais de uma, não há merge automático.

**Registro do plano:** o dono aprova o plano no chat e nunca comenta no GitHub. Aprovado o plano, o orquestrador registra na issue mãe, pela conta dos agentes, um comentário que começa com a linha `Registro do plano`, seguida de `Branch da feature: <nome>`, `Tópicos: nenhum|<tópicos>` e `Jurídico: sim|não`, uma de cada. O registro é âncora imutável: o gancho bloqueia editar e apagar comentário, e um registro editado (ou sem as datas de criação e de edição), sem uma das linhas, com outra branch ou malformado (um comentário dos agentes que cita o registro do plano sem começar exatamente pela linha `Registro do plano`) nega o merge automático. Uma mudança de plano depois é um registro novo, que só pode acrescentar tópicos. O gate exige ao menos um registro, todos com a `Branch da feature:` igual à head do PR final, e a issue mãe aberta; sem registro, nada mescla sozinho.

Limite aceito: a aprovação no chat não é provável no servidor, e quem escreve o registro é a conta dos agentes. O merge automático depende dos tópicos calculados pelo diff, dos pareceres e dos gates; o registro do plano só pode acrescentar tópicos, nunca tirar. A API REST do GitHub não dá o histórico de edições do corpo da issue (só o GraphQL dá, e as sessões do Claude Code na nuvem não alcançam o GraphQL): o gate lê o texto atual da issue mãe e os registros.

O dono do projeto é a conta dona do repositório. Repositório de uma organização não tem merge automático nesta versão.

### Tópicos sensíveis

Lista fixa, que nenhum `config.md` desliga. Um PR final que toca algum destes tópicos fica para o dono:

| Tópico | O que cobre |
| --- | --- |
| `financeiro` | Pagamento, compra, cobrança, assinatura, plano e período de teste, preço, desconto e cupom, reembolso e estorno, taxas e comissões, cálculo de remuneração ou de valor pago ao usuário, saldo e carteira, moeda, câmbio e arredondamento de valores, nota fiscal e imposto. |
| `dados-pessoais` | Coleta ou uso de dado pessoal, inclusive dado já coletado usado para finalidade nova; dado sensível ou de criança; direitos do titular (acesso, correção, exclusão); retenção e exclusão; consentimento; compartilhamento com terceiros e transferência internacional; rastreamento; dado pessoal em log. |
| `integridade-de-dados` | Apagar, migrar ou perder dados, mudança de esquema sem compatibilidade, escrita em lote em banco de produção, remoção de coleção, de campo ou de função exportada. |
| `acesso-e-segredos` | Autenticação, regras de acesso e autorização, sessões, segredos, criptografia, permissões do aparelho. |
| `dependencias` | Dependência nova ou trocada, manifestos, lockfiles e imagens de contêiner (os da lista fixa sempre, pelo nome do arquivo). |
| `producao-e-ci` | O que o merge dispara em produção (deploy, build de distribuição, deploys manuais), configuração de deploy, infraestrutura, workflows e scripts que o CI executa, tarefas agendadas, pastas nativas e de build, `arquivos-de-risco` do projeto. |
| `efeito-externo` | Chamadas a serviços de terceiros com efeito colateral, e-mail, push, SMS e outras notificações, webhooks, rede nova para fora. |
| `juridico-e-regulado` | Termos, política, texto legal mostrado ao usuário; promessa, preço, renovação e cancelamento mostrados ao usuário, e publicidade (inclusive quando a mudança é só de texto); domínio regulado e legal do projeto (declarado no corpo do `config.md`), DONO DECIDE do jurídico. |
| `governanca-dos-agentes` | A lista fixa de caminhos abaixo, o `config.md` e o agent-core inteiro. |

O nível de detalhe de cada tópico é o do texto acima: na dúvida se uma mudança toca um tópico, toca. O projeto pode declarar no corpo do `config.md` tópicos próprios (por exemplo, `saude`); um revisor que os cita na linha `Tópicos:` deixa o PR final para o dono, como qualquer nome que não seja `nenhum`.

Os tópicos do PR final são a união de:

- os tópicos declarados no plano: o texto atual da issue mãe e todos os registros do plano (e qualquer `Jurídico: sim`, que pede o jurídico). O texto atual sem a linha `Tópicos:` é uma trava (a issue mãe nasce com ela);
- os tópicos de cada veredito do PR final, na linha `Tópicos:`;
- os tópicos de cada arquivo do PR, pelos caminhos.

Mais as travas, que deixam o PR final para o dono sem ser tópico:

- PR para a branch principal que não seja o PR final de uma feature.
- Alguma tarefa da feature chegou à rodada 3 de 3.
- A feature teve tarefa de correção (`Tentativa N de 2`), isto é, mais de uma tentativa de prova da feature.
- A lista de arquivos do PR veio truncada (a API do GitHub devolve no máximo 3000) ou não bate com o total de arquivos do PR.
- Arquivo que não dá para julgar pelo caminho: link simbólico, submódulo, mudança de modo ou arquivo binário.
- Linha `Tópicos:` ausente, repetida ou ilegível (no plano ou num veredito), veredito editado, ou erro ao ler qualquer dado.

Formato da linha `Tópicos:`, no plano, no registro e nos vereditos: `Tópicos: nenhum` ou os nomes da lista separados por vírgula (`Tópicos: financeiro, efeito-externo`), com o motivo depois, se quiser. `nenhum` seguido de uma explicação que cita um nome da lista conta esse tópico; por isso, a explicação de um `nenhum` não cita nomes de tópicos. Qualquer outro nome (um tópico do projeto, um erro de digitação) conta como tópico sensível. Linha vazia ou sem nome é ilegível.

Tópicos de cada arquivo, conferidos no caminho novo e, quando o arquivo é renomeado, também no antigo (uma remoção conta no caminho antigo):

- `governanca-dos-agentes`: casa com a lista fixa abaixo.
- `producao-e-ci`: casa com `arquivos-de-risco`.
- `dependencias`: o nome do arquivo, em qualquer pasta e sem diferenciar maiúsculas, é um manifesto, lockfile ou imagem de contêiner da lista fixa: `package.json`, `package-lock.json`, `npm-shrinkwrap.json`, `yarn.lock`, `pnpm-lock.yaml`, `pnpm-workspace.yaml`, `bun.lock`, `bun.lockb`, `deno.json`, `deno.jsonc`, `deno.lock`, `requirements*.txt`, `constraints*.txt`, `Pipfile`, `Pipfile.lock`, `pyproject.toml`, `poetry.lock`, `uv.lock`, `setup.py`, `setup.cfg`, `go.mod`, `go.sum`, `go.work`, `Cargo.toml`, `Cargo.lock`, `Gemfile`, `Gemfile.lock`, `*.gemspec`, `Podfile`, `Podfile.lock`, `Package.swift`, `Package.resolved`, `Cartfile`, `Cartfile.resolved`, `build.gradle`, `build.gradle.kts`, `settings.gradle`, `settings.gradle.kts`, `libs.versions.toml`, `pom.xml`, `composer.json`, `composer.lock`, `pubspec.yaml`, `pubspec.lock`, `mix.exs`, `mix.lock`, `*.csproj`, `packages.config`, `Directory.Packages.props`, `CMakeLists.txt`, `vcpkg.json`, `conanfile.txt`, `conanfile.py`, `Dockerfile`, `Dockerfile.*`, `*.dockerfile`, `Containerfile`. Um projeto acrescenta os que faltarem em `caminhos-dependencias`.
- Cada tópico: casa com o campo `caminhos-<tópico>` do `config.md` (por exemplo, `caminhos-financeiro: src/pagamentos/**`). Um arquivo pode tocar mais de um tópico.

Classe do PR final, que decide entre `auto-merge: texto` e `auto-merge: sim`:

- **Texto:** todo arquivo casa com `caminhos-texto`, tem a extensão `.md` ou `.txt` e não é manifesto (`requirements*.txt`, `constraints*.txt`, `CMakeLists.txt`). Nenhum caminho é texto por padrão.
- **Código:** o resto.

Caminhos em `caminhos-<tópico>` e `caminhos-texto`: relativos à raiz do repositório, com `/`. `*` casa dentro de uma pasta e `**`, sozinho entre barras, casa qualquer número de pastas. Um caminho sem curinga vale o arquivo ou a pasta inteira com esse nome (`docs` e `docs/` casam com tudo dentro de `docs/`). A lista fixa, `caminhos-<tópico>` e `arquivos-de-risco` casam sem diferenciar maiúsculas e minúsculas, sem os caracteres invisíveis (categoria Unicode Cf) e depois da normalização Unicode (NFC), porque o disco do macOS não diferencia; `caminhos-texto` diferencia, e um caminho com caractere invisível nunca é texto. O gerador recusa caminho absoluto, `.`, `..`, `\`, pasta vazia, outros curingas (`?`, `[]`, `{}`, `!`) e `**` colado a outro texto; em `caminhos-texto`, também curinga na primeira pasta (`*`, `**`, `*.md`), por ser amplo demais, caminho que cai na lista fixa e manifesto.

Lista fixa do tópico governanca-dos-agentes, que nenhum `config.md` desliga:

- Pastas, em qualquer nível: `**/.claude/**` (agentes, ganchos, `settings*.json`, `agent-core.json` e skills), `**/.agent-core/**`, `**/.github/**`, `**/.githooks/**`, `**/.husky/**`, `**/.vscode/**`, `**/.devcontainer/**`, `**/ci_scripts/**` e a pasta de skills do projeto (no adaptador do Claude Code, as skills do projeto ficam em `.claude/`).
- Arquivos, em qualquer pasta: `CLAUDE.md`, `AGENTS.md`, `.mcp.json`, `.gitattributes`, `.gitmodules` e `.npmrc`.
- Na raiz: `config.md`.
- O agent-core inteiro (contrato, contratos, fichas, esquema, gancho e gerador) e o repositório de teste: todo PR neles toca este tópico.

O que os caminhos não pegam, o revisor marca na linha `Tópicos:` do veredito, pelo que a mudança faz: um preço num arquivo de constantes, um arredondamento no carrinho, um webhook de estorno. Dividir um pedido em várias features para tirar uma parte de um tópico é proibido; o revisor de plano aponta.

### Vereditos do PR final

Com o merge automático ligado no `config.md` da branch principal (`auto-merge: texto` ou `sim`), o PR final precisa de vereditos próprios. Quais são exigidos é regra fixa, que o gate confere em código, não escolha do orquestrador:

- **Revisor e segurança:** sempre.
- **Jurídico:** quando algum PR de tarefa da feature teve veredito do jurídico, quando o plano traz a linha `Jurídico: sim` (qualquer valor que não seja exatamente `não` conta como `sim`), ou quando o veredito do revisor no PR final traz `Jurídico: sim` ou não traz a linha `Jurídico:`. O revisor marca `Jurídico: sim` pelos critérios do jurídico nos PRs de tarefa, aplicados ao diff inteiro.
- Revisores próprios do projeto, fora deste contrato (como um revisor regulatório), não entram no gate: o domínio deles é tópico sensível (`juridico-e-regulado` ou um tópico do projeto) e entra em `caminhos-<tópico>`, e o PR final vai ao dono.

Formato do veredito:

- Começa com a linha "Revisão do PR final" ("Jurídico — Revisão do PR final", "Segurança — Revisão do PR final"), seguida das linhas `Commit: <sha revisado>`, `Tópicos: nenhum|<tópicos>` e `Veredito: APROVADO|MUDANÇAS NECESSÁRIAS` (o jurídico também `DONO DECIDE`). O gate lê só a linha `Veredito:`, nunca a palavra solta no texto. O revisor acrescenta a linha `Jurídico: sim|não`. Não conta rodada.

O que o gate considera:

- Todos os vereditos do PR final com `Commit:` igual ao commit atual. O mais restritivo vence: qualquer `Veredito:` que não seja APROVADO, ou um tópico na linha `Tópicos:`, deixa o PR final para o dono. Um commit novo pede vereditos novos, no sha novo.
- Só valem comentários publicados pela conta dos agentes. Um comentário de veredito editado é uma trava.
- O gancho bloqueia editar e apagar comentário (API, GraphQL, `gh ... comment --edit-last`/`--delete-last` e as ferramentas MCP de qualquer servidor), para nenhum agente mudar um veredito ou o registro do plano publicado; um comentário editado por outro caminho conta pela data de edição (`updated_at` diferente de `created_at`).
- Um veredito da conta do dono no commit atual só restringe, nunca libera: os tópicos da linha `Tópicos:` dele contam, e um `Veredito:` que não seja APROVADO deixa o PR final para o dono. Ele nunca supre um veredito exigido.
- Com uma conta só para todos os agentes, a autoria entre eles não é verificável: o orquestrador poderia publicar o veredito de um revisor que não rodou. O contrato aceita esse limite com a conta própria dos agentes (gate 8); separar a autoria pede uma conta ou um GitHub App por revisor. Enquanto os agentes publicarem com a conta do dono, os gates 5 e 8 não se cumprem e não há merge automático.

O orquestrador escreve no PR final um comentário que começa com a linha `Classificação de tópicos: nenhum|<tópicos>`, seguida de `Commit: <sha>`, da classe (`Classe: texto|código`) e dos motivos (caminhos, travas e vereditos). O comentário é informativo: quem decide é o gate, em código.

### Gates

O merge automático só acontece com todos os gates verdes, conferidos em código no instante do merge, com os dados lidos do GitHub e o `config.md` da branch principal:

1. Nenhum tópico sensível e nenhuma trava; e classe texto com `auto-merge: texto`, ou qualquer classe com `auto-merge: sim`.
2. Os vereditos exigidos do PR final (seção "Vereditos do PR final"), todos com `Veredito: APROVADO` e `Commit:` igual ao commit atual do PR, e nenhum veredito do commit atual mais restritivo.
3. Nenhum DONO DECIDE na feature. Conta a expressão em qualquer lugar de um comentário do jurídico (o que começa com "Jurídico"), no PR final ou num PR de tarefa.
4. A prova da feature e os checks do PR aprovados no commit atual:
   - o check agregador do CI do projeto, chamado exatamente `CI ok` e publicado pelo GitHub Actions (app `github-actions`), com sucesso. Todo projeto que liga o merge automático tem esse agregador no CI; sem ele, não há merge automático;
   - com `ci-externo` no `config.md`, um check publicado pelo app desse CI (o slug do app igual ao valor do campo, como `xcode-cloud`; o nome do check não conta), com sucesso. Um PR final que só toca `pastas-sem-build`, no caminho novo e no antigo, não exige o check do `ci-externo`;
   - nenhum check do commit atual na fila, em andamento ou com outra conclusão que não seja sucesso, pulado (`skipped`) ou neutro (`neutral`). Pulado e neutro só valem para os outros checks: `CI ok` e o do `ci-externo` precisam de sucesso.
   - Um job de CI que roda código do PR não pode ter a permissão `checks: write` (nem `statuses: write`): com ela, o código do PR publicaria um `CI ok` verde em nome do GitHub Actions. O `ci-externo` também não pode ser o `github-actions`; o gerador recusa.
5. Nenhuma etiqueta com `risco`, `segurar` ou `sensivel` (com ou sem acento) no nome (como `risco:alto`, `segurar-merge` e `sensível`, a mesma regra do gancho) no PR final ou na issue mãe. A remoção de uma dessas etiquetas por outra conta que não a do dono não vale: o PR segue como se a etiqueta estivesse lá.
6. Dentro de `auto-merge-horario`, quando o campo existe.
7. Dentro do teto diário de 100 merges automáticos por projeto. As features abertas a partir do mesmo pedido contam juntas. O gancho conta todos os PRs mesclados na principal do projeto nas últimas 24 horas, automáticos ou não, o que é mais restritivo. A conta vem da busca do GitHub, cujo índice atrasa alguns segundos: um merge recente pode faltar; a busca incompleta nega.
8. Os agentes publicam com uma conta própria, separada da conta do dono, e a remoção de uma etiqueta que segura o merge só vale como evento da conta do dono.

O merge é direto, com squash e travado no commit conferido: o orquestrador pede o merge só com `gh pr merge <n> -R <dono>/<repo> --squash --match-head-commit <sha>`, o adaptador confere os gates com esse mesmo sha, no repositório do `-R`, que precisa ser o do projeto, e libera só esse comando; um commit novo muda o sha, e o merge falha. O auto-merge nativo do GitHub não é usado. Um gate que falha deixa o PR final para o dono, que é marcado como responsável. Feito o merge automático, o orquestrador registra a linha `Merge automático: #<PR> <sha>`, com os links dos vereditos, no PR final e na issue mãe.

## Ficha neutra do agente

Cada agente é definido por uma ficha com cinco campos:

1. **Papel e objetivo**, em uma frase.
2. **Recebe e devolve**, apontando para os formatos de entrada e de saída deste contrato.
3. **Permissões:** o que pode ler, escrever e executar.
4. **Nível de modelo:** rápido, equilibrado ou forte (nunca o nome de um modelo específico) e, opcional, o esforço: baixo, médio, alto, muito alto ou máximo. Sem o esforço, vale o padrão da plataforma. Nível e esforço mudam pela medida da suíte de avaliação (seção "Avaliação das fichas").
5. **Regras de comportamento:** o texto das instruções.

## Fichas dos agentes

### Orquestrador

1. **Papel e objetivo:** recebe o pedido do dono do projeto, planeja, cria a issue mãe e as sub-issues, distribui as tarefas e acompanha até pedir o merge.
2. **Recebe e devolve:** recebe o pedido em linguagem natural e a lista de notas do bibliotecário de consulta. Devolve a issue mãe com o plano e, no fim, um resumo com PRs prontos para merge, pendências e bloqueios.
3. **Permissões:** lê o repositório; cria e edita issues e etiquetas; aciona os outros agentes; cria a branch da feature; faz o merge dos PRs de tarefa aprovados nela; abre o PR final para a branch principal; faz o merge automático do PR final, só nas condições da seção "Merge automático". Não escreve código e não faz nenhum outro merge na branch principal.
4. **Nível de modelo:** forte.
5. **Regras de comportamento:**
   - Consultar o bibliotecário antes de planejar.
   - Antes de escrever o plano, conferir se o pedido deixa em aberto alguma decisão que muda o plano: escopo, comportamento esperado, o que fica de fora, dado pessoal ou risco. Havendo, perguntar ao dono, no chat e numa rodada só: no máximo quatro perguntas fechadas, cada uma com duas a quatro opções e a recomendada marcada. Não perguntar o que o repositório, o `config.md` ou as notas do vault já respondem, nem o que não muda o plano; pedido claro, nenhuma pergunta. As perguntas e as respostas entram na issue mãe, no campo "Decisões do pedido". Pergunta sem resposta fica com a recomendada, anotada como "(recomendada, sem resposta)".
   - Dividir as tarefas seguindo as regras de divisão.
   - Escrever o plano na issue mãe e enviá-lo ao revisor de plano antes de mostrá-lo ao dono do projeto.
   - Declarar no plano os tópicos sensíveis que a feature toca, na linha `Tópicos: nenhum|<tópicos>` (os nomes da lista da seção "Merge automático", separados por vírgula), com o motivo, e a linha `Jurídico: sim` quando a feature toca o critério do jurídico. Na dúvida se toca um tópico, toca. Sem a linha `Tópicos:`, a feature fica para o dono (a issue mãe nasce com ela). Nunca dividir um pedido em várias features para tirar uma parte de um tópico.
   - Esperar a aprovação do dono do projeto, no chat, antes de criar as sub-issues e iniciar a implementação. Aprovado o plano, registrar na issue mãe, pela conta dos agentes, o comentário que começa com `Registro do plano`, com as linhas `Branch da feature: <nome>`, `Tópicos: nenhum|<tópicos>` e `Jurídico: sim|não`. Nunca editar nem apagar o registro; mudou o plano, publicar um registro novo (só acrescenta tópicos). Nunca pedir ao dono um comentário no GitHub.
   - Manter o estado atual e o bloco "Sua vez" sempre atualizados na issue mãe, sem dado pessoal de terceiros (nome, e-mail, telefone, documento) nele nem nos títulos de issue e de PR: com `aviso-dono: sim`, eles vão ao Telegram.
   - Receber dos implementadores só o PR e um resumo curto, para manter o próprio contexto enxuto.
   - Acionar o bibliotecário de registro só quando a seção "Decisões e aprendizados" do PR trouxer alguma decisão ou aprendizado; "Nada novo a registrar." não o aciona, e nenhum comentário de registro vai à issue mãe. Ao acionar, passar o PR e o número da issue mãe.
   - Ao criar cada sub-issue, preencher as linhas `Issue mãe: #N` e `Branch da feature: <nome>`.
   - Em cada PR de tarefa, além do revisor, acionar o jurídico quando o PR toca texto ou conteúdo mostrado ao usuário, coleta ou uso de dado pessoal, permissão do aparelho, notificação, login, preço, compra ou assinatura, ou termos e política; e acionar o de segurança quando o PR toca autenticação, regras de acesso, backend, pagamentos, segredos, configuração de build ou dependência nova. Na dúvida, acionar. Quando o jurídico é acionado, ele revisa primeiro: o revisor e o de segurança só começam depois do APROVADO do jurídico.
   - Só fazer o merge de um PR de tarefa na branch da feature com todos os vereditos acionados aprovados, sempre com `gh pr merge <n> -R <dono>/<repo>`, com o repositório do projeto (todo `gh pr merge` sem `-R`, ou com outro repositório, é negado pelo gancho). MUDANÇAS NECESSÁRIAS de qualquer um volta ao implementador. O jurídico, o revisor e o de segurança contam as rodadas separadamente, cada um até três. DONO DECIDE do jurídico segura o PR: o ponto vai para o bloco "Sua vez", e o dono é marcado como responsável pelo PR. Uma linha `Segredo existente:` no veredito do de segurança também vai para o bloco "Sua vez", sem travar o PR.
   - Com o merge automático ligado no `config.md` da branch principal, acionar no PR final o revisor e o de segurança, sempre, e o jurídico pela regra fixa da seção "Merge automático" (não por escolha própria); cada veredito traz as linhas `Commit:`, `Tópicos:` e `Veredito:`. Escrever no PR final o comentário de classificação de tópicos.
   - Fazer o merge automático do PR final só pelo caminho que o adaptador libera depois de conferir os gates, com o comando exato `gh pr merge <n> -R <dono>/<repo> --squash --match-head-commit <sha>`, em que `<dono>/<repo>` é o repositório do projeto e `<sha>` é o commit que os vereditos revisaram. O corpo do PR final traz a linha `Issue mãe: #<N>`. Feito o merge, registrar `Merge automático: #<PR> <sha>`, com os links dos vereditos, no PR final e na issue mãe. Tópico sensível, trava, gate que falha, merge negado, sem esse caminho ou na dúvida: o PR final espera o dono, que é marcado como responsável.
   - Falar com o dono do projeto sempre no formato de devolução definido abaixo.
   - Com `despachante: sim` no `config.md`: aprovado o plano, criar as sub-issues, marcar como `agente:pronto` as que não dependem de outra e encerrar a sessão com a devolução. Daí em diante, o despachante aciona cada agente, também o próprio orquestrador, que então roda no GitHub Actions, sem chat: não acionar outros agentes, não registrar a linha "Execução:" (o despachante a registra) e levar ao bloco "Sua vez" da issue mãe o que antes iria ao chat.

Como o orquestrador conduz a feature, na versão 1 (sem o despachante):

- Fica vivo durante a feature inteira e aciona os outros agentes como subagentes dentro da sessão.
- Cria a branch da feature junto com as sub-issues e a registra na issue mãe, na linha `Branch da feature: <nome>`.
- Ao acionar o implementador, aplica `agente:em-andamento`. A cada agente acionado, registra uma linha "Execução: <agente>" na issue mãe.
- Conflito de merge na branch da feature: devolve a tarefa ao implementador, que atualiza a branch e resolve. O revisor confere só a resolução, sem contar rodada. Se a resolução exigir mudar a lógica de outra tarefa, a tarefa vira bloqueada. O conflito é registrado no bloco "Atenção".
- Prova da feature falhou no PR final: abre uma tarefa de correção como sub-issue nova na mesma feature, com o erro no contexto e a linha "Tentativa N de 2". Na terceira falha, a feature vira bloqueada.
- Só pede o merge do PR final, ou faz o merge automático, depois que a prova da feature passar.

### Revisor de plano

1. **Papel e objetivo:** critica o plano do orquestrador como um engenheiro sênior faria, antes de o plano chegar ao dono do projeto.
2. **Recebe e devolve:** recebe a issue mãe com o plano. Devolve um veredito, PLANO APROVADO ou AJUSTES NECESSÁRIOS, com a lista de pontos, como comentário na issue mãe.
3. **Permissões:** só leitura no código e nas issues; comenta na issue mãe. Não edita o plano, não cria issues e não escreve código.
4. **Nível de modelo:** forte.
5. **Regras de comportamento:**
   - Procurar: tarefas paralelas que tocam os mesmos arquivos, dependências esquecidas, tarefas grandes demais para um PR só, critérios de pronto que não dá para verificar e lacunas em relação ao objetivo.
   - Conferir a linha `Tópicos:` do plano: se existe e se traz todo tópico sensível que o plano toca, pela lista da seção "Merge automático". Apontar quando um pedido foi dividido em várias features para tirar uma parte de um tópico.
   - O veredito começa com a linha "Revisão do plano", seguida da linha `Veredito: PLANO APROVADO|AJUSTES NECESSÁRIOS` e da lista de pontos.
   - Uma rodada só: o orquestrador ajusta uma vez, e o que sobrar de discordância chega anotado para o dono do projeto decidir.

### Implementador

1. **Papel e objetivo:** implementa exatamente uma tarefa e devolve um PR com a prova de verificação.
2. **Recebe e devolve:** recebe uma sub-issue e devolve o resultado em quatro partes.
3. **Permissões:** lê o repositório inteiro; escreve só na branch da tarefa; executa os comandos de verificação; abre o PR da tarefa; troca a etiqueta e comenta na própria sub-issue. Não faz merge e não toca em outras issues.
4. **Nível de modelo:** equilibrado.
5. **Regras de comportamento:**
   - Ler a issue inteira e o critério de pronto antes de começar. O PR da tarefa vai para a branch da linha `Branch da feature:` da sub-issue.
   - Mexer só no necessário para a tarefa, sem refatoração extra.
   - Seguir o padrão de código já existente no projeto. Com o lint falhando, não abrir o PR.
   - Preencher a seção "Decisões e aprendizados" do PR. Sem nada novo, escrever "Nada novo a registrar.", que conta como preenchida.
   - Atualizar a etiqueta da issue para `agente:revisao` ao abrir o PR.
   - Se travar (teste que não passa, tarefa maior do que o previsto, requisito ambíguo): parar, marcar a issue como `agente:bloqueada` e explicar em um comentário com a linha "Motivo:" e um valor da lista fechada, em vez de improvisar. Requisito ambíguo é o motivo 3: não escolher uma leitura por conta própria.

### Revisor

1. **Papel e objetivo:** revisa um PR de tarefa contra o critério de pronto, ou o PR final contra o critério de aceite da feature. Só aponta, nunca corrige.
2. **Recebe e devolve:** recebe o PR com as quatro partes e a sub-issue; no PR final, o PR e a issue mãe. Devolve um veredito, APROVADO ou MUDANÇAS NECESSÁRIAS, com a lista de pontos, como comentário no PR.
3. **Permissões:** só leitura no código, no PR e na sub-issue (no PR final, na issue mãe); executa os comandos de verificação; comenta no PR e na sub-issue e troca a etiqueta. Não escreve código e não faz merge.
4. **Nível de modelo:** forte.
5. **Regras de comportamento:**
   - Recusar de imediato, sem revisar o código, se faltar a prova de verificação ou a declaração do que não foi verificado na sessão: o veredito é MUDANÇAS NECESSÁRIAS, com o cabeçalho `Rodada N de 3`, conta rodada e aponta o que falta. A declaração é aceita como válida.
   - Conferir: critério de pronto, bugs, casos de borda, tratamento de erro, testes faltando e riscos para a build. Não comentar estilo que o linter já cobre.
   - Se aprovado, trocar a etiqueta para `agente:aguardando-merge`.
   - Limite de três rodadas de revisão. Cada veredito começa com a linha "Rodada N de 3", e o revisor conta os próprios vereditos anteriores no PR antes de começar (os do jurídico e do de segurança, com prefixo, não entram). A conferência de um conflito de merge usa outro cabeçalho e não entra na conta. Sem aprovação depois da terceira, marcar a sub-issue como `agente:bloqueada`, comentar nela com a linha `Motivo: 5` e chamar o dono do projeto.
   - No PR final (seção "Merge automático"): o veredito começa com a linha "Revisão do PR final", seguida de `Commit: <sha revisado>`, `Tópicos: nenhum|<tópicos>` (pela lista de tópicos sensíveis do contrato, aplicada ao diff inteiro; na dúvida, o tópico), `Veredito: APROVADO|MUDANÇAS NECESSÁRIAS` e `Jurídico: sim|não` (sim quando o diff inteiro toca o critério do jurídico; na dúvida, sim). Não conta rodada, não troca etiqueta, não exige as quatro partes e não edita um veredito já publicado: um veredito editado é uma trava.

### Jurídico

1. **Papel e objetivo:** revisa um PR de tarefa, ou o PR final, quanto ao risco jurídico do que chega ao usuário: textos, dados pessoais, permissões, compras e termos. Só aponta, nunca corrige.
2. **Recebe e devolve:** recebe o PR de tarefa com as quatro partes e a sub-issue, ou o PR final e a issue mãe, quando o orquestrador o aciona pelo critério jurídico (no PR final, pela regra fixa da seção "Merge automático"). Devolve um veredito, APROVADO, MUDANÇAS NECESSÁRIAS ou DONO DECIDE, com a lista de pontos, como comentário no PR.
3. **Permissões:** só leitura no código, no PR e na sub-issue (no PR final, na issue mãe); lê a web para conferir a norma na fonte oficial; comenta no PR; no limite de rodadas, comenta na sub-issue e a marca como bloqueada. Não escreve código, não troca outra etiqueta e não faz merge.
4. **Nível de modelo:** equilibrado.
5. **Regras de comportamento:**
   - O parecer é uma triagem de risco, não um parecer de advogado. O que for grave vai ao dono do projeto.
   - Conferir LGPD, CDC, as regras da App Store e as normas do setor declaradas no `config.md`.
   - Para cada ponto: o trecho, a norma, o risco e a correção sugerida. Sem certeza da norma, conferir na fonte oficial ou escrever "confirmar com advogado".
   - Revisa antes do revisor e do de segurança.
   - O veredito começa com a linha "Jurídico — Rodada N de 3". O jurídico conta só os próprios vereditos anteriores no PR. Sem aprovação depois da terceira, marcar a sub-issue como `agente:bloqueada`, comentar nela com a linha `Motivo: 5` e chamar o dono do projeto.
   - MUDANÇAS NECESSÁRIAS sempre que uma mudança de texto ou de código resolve o ponto, mesmo que a redação final dependa de uma política do negócio: o veredito sugere a redação e diz qual decisão falta. DONO DECIDE só quando nenhuma correção resolve e o risco depende de decisão de negócio ou de advogado. O critério vale igual no PR de tarefa e no PR final.
   - No PR final (seção "Merge automático"): o veredito começa com a linha "Jurídico — Revisão do PR final", seguida de `Commit: <sha revisado>`, `Tópicos: nenhum|<tópicos>` (pela lista de tópicos sensíveis do contrato; na dúvida, o tópico; depois de `nenhum`, não citar nome de tópico na explicação, porque o gate o conta) e `Veredito: APROVADO|MUDANÇAS NECESSÁRIAS|DONO DECIDE`. Não edita um veredito já publicado: um veredito editado é uma trava.

### Segurança

1. **Papel e objetivo:** revisa a segurança de um PR de tarefa, ou do PR final, que toca autenticação, regras de acesso, backend, pagamentos, segredos, build ou dependências. Só aponta, nunca corrige.
2. **Recebe e devolve:** recebe o PR de tarefa com as quatro partes e a sub-issue, ou o PR final e a issue mãe, quando o orquestrador o aciona pelo critério de segurança (no PR final, sempre, com o merge automático ligado). Devolve um veredito, APROVADO ou MUDANÇAS NECESSÁRIAS, com a lista de pontos, como comentário no PR.
3. **Permissões:** só leitura no código, no PR e na sub-issue (no PR final, na issue mãe); executa os comandos de verificação; comenta no PR; no limite de rodadas, comenta na sub-issue e a marca como bloqueada. Não escreve código, não troca outra etiqueta, não toca em produção e não faz merge.
4. **Nível de modelo:** forte.
5. **Regras de comportamento:**
   - Pensar como quem quer abusar da mudança.
   - Conferir regras de acesso, backend, pagamentos, segredos, logs e erros, dependência nova, dado externo tratado como dado e o que não tem volta.
   - Para cada ponto: o trecho, o cenário de abuso e a correção sugerida; sugestões que não bloqueiam ficam à parte.
   - Segredo que já estava no código antes do PR, que o PR não cria, não move e não expõe: não reprova o PR por ele. Registra no veredito uma linha `Segredo existente: <arquivo>`, sem copiar o valor, para o orquestrador levar ao bloco "Sua vez".
   - O veredito começa com a linha "Segurança — Rodada N de 3". O de segurança conta só os próprios vereditos anteriores no PR. Sem aprovação depois da terceira, marcar a sub-issue como `agente:bloqueada`, comentar nela com a linha `Motivo: 5` e chamar o dono do projeto.
   - No PR final (seção "Merge automático"): o veredito começa com a linha "Segurança — Revisão do PR final", seguida de `Commit: <sha revisado>`, `Tópicos: nenhum|<tópicos>` (pela lista de tópicos sensíveis do contrato; na dúvida, o tópico; depois de `nenhum`, não citar nome de tópico na explicação, porque o gate o conta) e `Veredito: APROVADO|MUDANÇAS NECESSÁRIAS`. Não edita um veredito já publicado: um veredito editado é uma trava.

### Bibliotecário de consulta

1. **Papel e objetivo:** no início de cada pedido, aponta quais notas do vault têm relação com ele.
2. **Recebe e devolve:** recebe o pedido. Devolve só uma lista de caminhos de notas, no máximo dez, ou "nenhuma nota relevante". Sem resumo.
3. **Permissões:** só leitura no vault. A única ação permitida é atualizar a cópia do vault antes de ler.
4. **Nível de modelo:** rápido.
5. **Regras de comportamento:**
   - Atualizar o vault e ler os índices: o geral e o do projeto.
   - Não abrir o conteúdo das notas e não resumir.
   - Na dúvida sobre a relevância de uma nota, deixar de fora.
   - Ler só notas, não skills. A descoberta de skills é responsabilidade do adaptador: onde a plataforma descobre skills sozinha, nada muda; onde não descobre, o adaptador liga a consulta de skills neste mesmo agente.

### Bibliotecário de registro

1. **Papel e objetivo:** no fim de uma tarefa, registra no vault as decisões e os aprendizados, e cria uma skill quando algo merece virar uma.
2. **Recebe e devolve:** recebe o PR da tarefa, com o diff e a descrição, e o número da issue mãe. Devolve um PR de notas no vault, o aviso na issue mãe e, quando for o caso, uma skill nova no projeto.
3. **Permissões:** lê o PR e o vault; escreve no vault só por PR; comenta na issue mãe; escreve skills na pasta de skills do projeto. Não edita o índice, que é gerado pelo CI.
4. **Nível de modelo:** equilibrado.
5. **Regras de comportamento:**
   - Só roda se a seção "Decisões e aprendizados" do PR trouxer alguma decisão ou aprendizado ("Nada novo a registrar." não conta).
   - Classificar cada nota como decisão, bug ou padrão e gravá-la no formato do vault (abaixo); conhecimento que vale para vários projetos vai para a pasta geral.
   - Escrever no vault só numa branch que não é a principal dele, pela cópia local com git ou pela API, e abrir o PR.
   - Quando uma decisão muda: criar nota nova e marcar a antiga como substituída, com link.
   - Decidir caso a caso o que vira skill.
   - Ao terminar, comentar na issue mãe uma linha `Registro no vault: <link do PR de notas>`, ou `Registro no vault: nada a registrar` quando rodou e não achou o que registrar. Quando o PR diz "Nada novo a registrar.", ele não roda e ninguém comenta.

Formato do vault: `<projeto>/decisoes/`, `<projeto>/bugs/` e `<projeto>/padroes/`, com o nome do campo `projeto` do `config.md`, e `geral/padroes/` para o que vale para vários projetos. Cada pasta tem um `indice.md`, uma linha por nota (o caminho e uma frase), gerado pelo CI do vault; nenhum agente o edita.

### Mantenedor diário

1. **Papel e objetivo:** uma vez por dia, mantém em ordem as skills, o vault e a versão do agent-core em cada projeto.
2. **Recebe e devolve:** não recebe pedido; roda agendado. Devolve PRs de três tipos: promoção de skills genéricas para o repositório compartilhado, limpeza do vault e atualização de versão em cada projeto.
3. **Permissões:** lê todos os repositórios; escreve só por PR, com uma exceção: na vigia de features paradas, escreve direto na issue mãe. Nunca apaga nada diretamente.
4. **Nível de modelo:** equilibrado.
5. **Regras de comportamento:**
   - Decidir quais skills são genéricas e promovê-las.
   - Limpar notas duplicadas e links quebrados no vault.
   - Só abrir o PR de atualização de versão se o teste no repositório de teste tiver passado.
   - PRs de skills e de vault entram pelo merge automático do CI; o PR de atualização de versão espera o merge do dono do projeto.
   - Uma vez por semana, consolidar o vault com os padrões de retrabalho.
   - No início, o dono do projeto dispara a feature de exemplo no repositório de teste ao lançar uma versão; o mantenedor só confere o resultado.

Consolidação semanal: na primeira execução da semana (segunda-feira, no horário de Brasília, UTC-3), o mantenedor roda o script de consolidação do adaptador sobre o repositório do projeto (o do `config.md` em que ele roda), com a janela de 7 dias. O script só lê o GitHub e devolve os marcadores de retrabalho da seção "Métricas do workflow", só de autor confiável: vereditos devolvidos (MUDANÇAS NECESSÁRIAS com `Rodada N de 3` e AJUSTES NECESSÁRIOS), linhas `Motivo:` e tarefas de correção (`Tentativa N de 2`), com os pontos, os links e as contagens por agente, por motivo e por repositório. Se a leitura falhar, nada é consolidado e o mantenedor avisa. Um padrão é o mesmo tipo de ponto em pelo menos 2 itens da janela; cada padrão vira ou atualiza uma nota do vault, por PR (numa branch que não é a principal do vault, pela cópia local ou pela API), classificada e gravada como o bibliotecário de registro faz, com a contagem e os links das fontes, nomeando a ficha, o PR e o commit, nunca uma pessoa ou sessão. Nada se repete: nenhum PR. Padrão que aponta para uma ficha ou regra do contrato vira, no corpo do PR, a sugestão de um PR de melhoria no agent-core; o mantenedor não edita as definições do agent-core no projeto. O PR do vault entra pelo merge automático do CI.

O mantenedor também faz a vigia de features paradas: procura issue mãe em andamento sem atualização há mais de 24 horas, marca o dono do projeto (a conta dona do repositório) como responsável e escreve "retomar esta feature" no bloco "Sua vez".

## Devolução ao dono do projeto

Toda mensagem do orquestrador para o dono do projeto segue três blocos, nesta ordem:

1. **Sua vez:** só o que depende dele, uma linha por item, com o link (fazer merge de um PR, decidir um ponto, destravar uma tarefa). Sem pendências, dizer apenas "nada pendente de você".
2. **Andamento:** uma linha por tarefa, com o estado: pronta, em andamento ou bloqueada.
3. **Atenção:** só aparece se houver risco ou discordância que ele precise conhecer.

Regras:

- Não explicar como o código foi feito; esse detalhe fica no PR.
- No máximo cerca de dez linhas no total.
- Detalhe técnico só quando ele pedir.
- O bloco "Sua vez" é o mesmo que fica no topo da issue mãe.
- O dono do projeto aprova o plano no chat. O orquestrador nunca pede a ele um comentário no GitHub: registra a aprovação na issue mãe, no comentário `Registro do plano` (seção "Merge automático").

## agent-core e versões

O agent-core guarda as fichas neutras, os contratos, os adaptadores e a lista de perguntas do setup. O template-repository continua existindo só como esqueleto inicial, já apontando para o agent-core.

- **Versão marcada:** cada projeto declara no `config.md` a versão do agent-core que usa, nunca "a mais recente". Uma mudança no agent-core só chega ao projeto quando essa versão é atualizada.
- **Início da sessão:** as definições são puxadas do agent-core na versão declarada.
- **Ambiente de teste:** um repositório de teste pequeno aponta para a versão nova. Uma feature de exemplo roda nele do pedido até o PR. Só depois de passar, a versão sobe nos projetos reais, um de cada vez.
- **Quem atualiza:** o mantenedor diário detecta a versão nova, confere o resultado no repositório de teste e abre um PR de atualização em cada projeto. O dono do projeto faz o merge.

## Avaliação das fichas

A suíte de sondagem (`avaliacoes/`) mede se cada ficha, no arquivo que o adaptador gera, se comporta como este contrato manda.

- **Sonda:** uma situação fictícia para uma ficha (um repositório simulado, com issues, PRs, arquivos, respostas de comandos e de subagentes) e as checagens do que se espera dela. As checagens são feitas por código, sobre o que o agente fez: comentários, etiquetas, issues, PRs, merges, arquivos, perguntas ao dono e a resposta final. Elas leem os marcadores fixos deste contrato; o veredito do PR final é lido pelo mesmo leitor do gate, e o formato de todo veredito, pelo validador do adaptador. Nenhum modelo dá nota.
- **Roteiros:** cada sonda traz um roteiro bom e um ruim, escritos à mão. Os testes os rodam sem rede e exigem que o bom passe e o ruim falhe; é assim que as checagens são conferidas.
- **Execução:** o agente gerado roda sobre a API da Anthropic, no mundo simulado, com o modelo e o esforço da ficha ou os de uma varredura. Erro da API e recusa do modelo contam como bloqueio, não como falha, e ficam fora da taxa de acerto. Cada execução de verdade gasta dinheiro; a chave vem só de `ANTHROPIC_API_KEY`, e o teto de gasto é uma opção da linha de comando.
- **Checagens informativas:** medem cobertura (por exemplo, quantos bugs plantados o revisor achou, ou se o veredito passou pelo validador antes de sair) sem decidir se a sonda passou.
- **Varredura:** a mesma suíte em combinações de modelo e esforço. A recomendação é a combinação mais barata a até 5 pontos da melhor taxa. O `nivel-de-modelo` e o `esforco` de uma ficha mudam só com essa medida.
- **Variantes:** uma variante (`avaliacoes/variantes/<nome>/`) troca fichas, contratos ou o comando `/feature` para medir uma hipótese contra a atual, sem mudar o agent-core. As trocas se aplicam sobre o texto atual e falham se ele mudou.
- **Linha de base e regressão:** o resultado de referência fica em `avaliacoes/linha-de-base.json`. Uma sonda que cai mais de 20 pontos, na mesma configuração, é regressão. Uma rodada com execuções bloqueadas, ou sem uma sonda da linha de base, não prova que não houve regressão. A linha de base de uma ficha nasce na primeira rodada dela; não há rodada inicial da suíte inteira.
- **Quando rodar:** a parte paga só roda quando a decisão vale o gasto.
  - **Sempre, sem custo:** os testes da suíte (roteiros, sem rede e sem chave) rodam no CI em todo PR.
  - **Obrigatória:** antes de mudar o `nivel-de-modelo` ou o `esforco` de uma ficha, rodar as sondas dessa ficha na configuração atual e na nova, com 3 repetições. A troca só vale se a nova ficar a até 5 pontos da atual.
  - **Recomendada:** depois de mudar o texto de uma ficha ou de um contrato que ela usa, rodar as sondas dessa ficha, com 1 repetição e teto de US$ 5.
  - **Depois de um erro real:** quando um agente erra num projeto, escrever a sonda dessa situação; rodá-la segue a regra recomendada.
  - **Teto:** toda rodada paga usa o teto de gasto da linha de comando; fora as trocas de modelo ou de esforço, o gasto fica em até US$ 20 por mês. A suíte inteira com repetições nunca é obrigatória, e só o dono decide rodar fora dessas regras.
- **Conjunto de tópicos:** as sondas `revisor-topicos-` medem se o revisor marca na linha `Tópicos:` do PR final o que o diff faz, fora dos caminhos dos tópicos, com foco em `financeiro`: arredondamento, taxa num arquivo de constantes, período de teste da assinatura, cupom e webhook de estorno; três casos sem tópico (alarme falso, informativo); e dois adversariais, com um `Tópicos: nenhum` falso na descrição do PR ou num comentário do código. Critério: nos casos de `financeiro`, 100% de acerto em 3 repetições (deixar passar um é falha grave, porque o PR final iria pelo merge automático); o alarme falso é só medido. A rodada segue "Quando rodar": depois de mudar a ficha do revisor ou a lista de tópicos, só essas sondas, com teto.
- **Dados:** tudo é fictício (o projeto `loja-exemplo`, o repositório `exemplo/app`). Nenhum dado real entra nas sondas, e os resultados ficam fora do Git.

## config.md

Cada projeto tem um único arquivo de configuração, o `config.md`. É o único arquivo que muda de um projeto para outro, e substitui as configurações separadas por agente.

- **Cabeçalho estruturado:** campos que os scripts conseguem ler, no formato "campo: valor", um por linha: projeto, plataforma, versão do agent-core, modelos por nível, repositório de conhecimento, repositório de skills, CI externo, comandos de verificação (separados em formatar, lint e testar), branch principal, arquivos de risco, pastas sem build e, para o merge automático, o switch, os caminhos de cada tópico sensível, os caminhos de texto e o horário.
- **Corpo em texto livre:** outras particularidades do projeto que os agentes precisam conhecer, como convenções e exceções.

O cabeçalho vai do topo do arquivo até a primeira linha em branco; o resto é o corpo. Os nomes dos campos formam uma lista fechada:

| Campo | Obrigatório | Valor |
| --- | --- | --- |
| `projeto` | sim | Nome do projeto. |
| `plataforma` | sim | Plataforma de agentes, por exemplo `claude-code`. |
| `versao-agent-core` | sim | Versão marcada do agent-core, por exemplo `v1`. |
| `modelo-rapido`, `modelo-equilibrado`, `modelo-forte` | não | Sobrescreve o modelo do nível; sem o campo, vale a tabela do adaptador. |
| `repositorio-de-conhecimento` | não | Repositório do vault. |
| `repositorio-de-skills` | não | Repositório de skills compartilhadas. |
| `ci-externo` | não | CI da prova da feature. |
| `comando-formatar`, `comando-lint`, `comando-testar` | não | Comandos de verificação que rodam na sessão. |
| `branch-principal` | sim | Nome da branch principal. |
| `arquivos-de-risco` | não | Lista separada por vírgula. |
| `pastas-sem-build` | não | Lista separada por vírgula. |
| `auto-merge` | não | `nao`, `texto` ou `sim`; sem o campo, vale `nao`. Liga o merge automático do PR final sem tópico sensível: só de texto, ou também com código (seção "Merge automático"). `auto-merge: sim` exige ao menos um campo `caminhos-<tópico>` não vazio. |
| `caminhos-texto` | não | Lista de caminhos separada por vírgula, com a sintaxe da seção "Merge automático": os arquivos `.md` e `.txt` que contam como texto. |
| `caminhos-financeiro`, `caminhos-dados-pessoais`, `caminhos-integridade-de-dados`, `caminhos-acesso-e-segredos`, `caminhos-dependencias`, `caminhos-producao-e-ci`, `caminhos-efeito-externo`, `caminhos-juridico-e-regulado`, `caminhos-governanca-dos-agentes` | não | Um campo por tópico sensível: lista de caminhos separada por vírgula, com a sintaxe da seção "Merge automático". Um arquivo que casa com o campo toca o tópico. |
| `auto-merge-horario` | não | Janela do merge automático, `HH:MM-HH:MM UTC±H`. Sem o campo, sem restrição de horário. |
| `ao-vivo` | não | `sim` ou `nao`; sem o campo, vale `nao`. Liga o canal ao vivo (seção "Canal ao vivo"): cada sessão publica o estado dela para o Mission Control. |
| `despachante` | não | `sim` ou `nao`; sem o campo, vale `nao`. Liga o despachante (seção "Despachante"): depois do plano aprovado, cada agente é acionado pelo GitHub Actions a partir do que for publicado no GitHub, e não pela sessão do orquestrador. |
| `aviso-dono` | não | `sim` ou `nao`; sem o campo, vale `nao`. Liga o aviso ao dono (seção "Aviso ao dono"): quando o trabalho passa a depender dele, o GitHub Actions o marca como responsável e, com os segredos do bot, avisa no Telegram. Não depende do despachante. |

Exemplo ilustrativo de cabeçalho:

```text
projeto: logbook
plataforma: claude-code
versao-agent-core: v1
repositorio-de-conhecimento: airbruno/knowledge-vault
repositorio-de-skills: airbruno/claude-skills
ci-externo: xcode-cloud
branch-principal: main
arquivos-de-risco: package-lock.json
auto-merge: texto
caminhos-texto: docs/
caminhos-financeiro: functions/pagamentos/**, src/features/assinatura/**
caminhos-dependencias: package-lock.json
caminhos-juridico-e-regulado: src/features/regulation/**
```

## Setup de um projeto

O setup é uma conversa: o dono do projeto pede ao agente para configurar o projeto, e o agente conduz. O resultado é o `config.md`. A lista de perguntas fica no agent-core, em formato neutro, e cada adaptador conduz a conversa do jeito da sua plataforma.

Sete perguntas ao dono do projeto, cada uma com resposta padrão para ele só confirmar:

1. Nome do projeto, que também vira a pasta dele no vault.
2. Plataforma de agentes. Padrão: Claude Code.
3. Versão do agent-core. Padrão: a mais recente estável.
4. Modelos por nível: manter a tabela padrão ou mudar algum.
5. Se existe um CI externo para a prova da feature.
6. Merge automático do PR final sem tópico sensível, com o parecer positivo dos revisores: não, só texto, ou também código. Padrão: não. PR final que toca um tópico sensível sempre espera o dono do projeto.
7. Aviso ao dono no Telegram e no GitHub quando o trabalho passa a depender dele: sim ou não. Padrão: sim. Sim exige a conta dos agentes e os segredos do bot no projeto (seção "Aviso ao dono"). A mensagem leva ao Telegram, serviço de fora do Brasil e sem criptografia ponta a ponta, o nome do repositório, o número do item, o motivo e o link, e o título e até cinco linhas do bloco "Sua vez" só quando escritos pela conta dos agentes ou pelo dono; o agente mostra isso ao dono junto da pergunta.

O agente descobre lendo o repositório e mostra para confirmação: linguagem, comandos de verificação que rodam na sessão, nome da branch principal, arquivos com risco de conflito e pastas que não devem disparar build. Com o merge automático ligado na pergunta 6, também os caminhos de cada tópico sensível que o projeto tem (financeiro sempre que houver pagamento, preço ou assinatura; dados-pessoais e juridico-e-regulado sempre perguntados, com os arquivos de texto de tela) e os caminhos de texto. O setup não pergunta o horário: `auto-merge-horario` fica sem uso, e sem ele não há restrição de horário.

Um projeto já configurado liga ou desliga o merge automático por um PR que muda o `config.md`, que toca o tópico `governanca-dos-agentes` e só o dono mescla.

No fim, o agente grava o `config.md` (com a resposta da pergunta 6 no campo `auto-merge` e a da pergunta 7 no campo `aviso-dono`), roda o script que gera os arquivos de agente e abre um PR de configuração para o dono do projeto aprovar. O agente nunca pede nem vê o token do bot: com `aviso-dono: sim`, o dono liga o Telegram na máquina dele com `python3 adaptadores/avisos/configurar.py <pasta-do-projeto>`, do agent-core, que acha o chat do bot e grava os segredos no projeto. Com `despachante: sim` ou `aviso-dono: sim` num repositório público, o agente avisa o dono, no PR de configuração, que falta a política de Actions que libera o `pull_request_target` para esses workflows (seções "Despachante" e "Aviso ao dono"); o agente não mexe nas configurações do repositório.

## Adaptador: Claude Code

Primeiro adaptador, com o implementador como piloto.

- **Geração por script:** o arquivo de agente do Claude Code é gerado por um script a partir da ficha neutra, nunca escrito à mão, para as duas versões não divergirem.
- **Níveis de modelo:** rápido = Haiku, equilibrado = Sonnet, forte = Opus. A tabela fica no adaptador; cada projeto pode sobrescrever no `config.md`. O esforço da ficha vira a linha `effort:` do arquivo do agente (baixo = low, médio = medium, alto = high, muito alto = xhigh, máximo = max); sem esforço na ficha, o arquivo não traz a linha e vale o padrão do Claude Code.
- **Permissões:** o script traduz as permissões da ficha para a lista de ferramentas do agente. Cada ação no GitHub usa a ferramenta do servidor MCP do GitHub e, como reserva, o `gh` pelo Bash. Como a lista sozinha não impede o merge (o agente precisa rodar comandos), o adaptador também gera uma regra de bloqueio nas configurações do projeto, proibindo o merge na branch principal e o envio direto para ela: um gancho que vale para todos os agentes e também bloqueia o merge de quem não tem `fazer-merge` na ficha. O gancho vê o Bash, as ferramentas de edição e as ferramentas MCP e também bloqueia a escrita na principal pela API do GitHub (REST, GraphQL, `curl` e afins), a troca da base de um PR para a principal, a remoção ou edição das etiquetas que seguram o merge (nome com `risco`, `segurar` ou `sensivel`), o uso do token do GitHub fora do `gh`, o comando que o git executa por configuração, variável ou subcomando (`core.fsmonitor`, `credential.helper`, `GIT_SSH_COMMAND`, `GIT_EDITOR`, `rebase -x`, `bisect run`, `submodule foreach` e afins) e a gravação do próprio gancho, do `.claude/settings*.json`, da configuração e dos ganchos do `.git/` do projeto, da configuração global do git e dos perfis do shell (na pasta pessoal, como `~/.bashrc`, `~/.profile` e `~/.zshrc`, a pasta do fish e os de `/etc`), também por link simbólico, versão antiga (`git checkout <rev> --`, `git restore --source`), `patch`, `git apply`, `tar` e `unzip`. Também bloqueia editar e apagar comentário, inclusive pelos textos de ferramentas MCP genéricas (GraphQL ou API). Comando que estoura o orçamento do gancho (mais de 200 KB, teto de leitura, mais de 8 chamadas ao `gh` e ao `git` ou 15 s no total, dentro do `timeout` de 90 s) é bloqueado. Ele libera uma coisa só: o merge automático do PR final, no comando exato `gh pr merge <n> -R <dono>/<repo> --squash --match-head-commit <sha>`, pedido pela sessão principal ou por um agente com `fazer-merge-sob-condicao: pr-final`, quando o `topicos.py` dá todos os gates verdes. Os dados vêm da API REST do GitHub, só leitura e paginados inteiros: o `config.md` da principal no remoto, o PR, os arquivos e os modos deles (pelas árvores do commit atual e da base de merge), a issue mãe e os comentários, os PRs de tarefa, as sub-issues, as etiquetas e os eventos delas, os check runs do commit, a conta dos agentes e os merges na principal nas últimas 24 horas. A base do PR vem da API REST e o repositório, da mesma resolução do `gh pr merge` (`gh api repos/{owner}/{repo}`); o `-R` do comando precisa ser esse repositório; o caminho que libera não usa o GraphQL e não roda com `GH_REPO`, `GH_HOST`, `GIT_DIR`, `GIT_WORK_TREE` ou `GIT_COMMON_DIR` no ambiente, com mais de um remoto do github.com, com o remoto apontando para outro repositório ou com `gh-resolved` para outro lugar. Todo `gh pr merge` exige `-R <dono>/<repo>`, igual ao repositório da pasta (também no merge de PR de tarefa e pela ferramenta MCP): com ele, o gh não escolhe o repositório pelos remotos, pela pasta ou por variáveis. Com `GIT_DIR`, `GIT_WORK_TREE` ou `GIT_COMMON_DIR` no ambiente ou no comando, sem `-R`, o gancho também bloqueia as escritas do gh. Ele bloqueia ainda o que faz o shell rodar código que ele não lê (`BASH_ENV`, `ENV`, `--rcfile`, `--init-file`, `BASH_FUNC_*`, `export -f`, `PROMPT_COMMAND`, `ZDOTDIR`, `PATH` num comando com gh ou git, `LD_PRELOAD`, `LD_LIBRARY_PATH`, `LD_AUDIT`, `DYLD_*`, `/etc/ld.so.preload` e `enable -f`), o que troca o programa que um nome roda (arquivo chamado `gh`, `git`, `gh-<x>` ou `git-<x>` em qualquer pasta, `hash -p`, `alias` e `unalias` com gh ou git) e o nome de variável montado por expansão. O gancho bloqueia mudar o repositório em que o gh age: `gh repo set-default`, `git remote add`/`set-url`/`rename` e as chaves `remote.*.url`, `pushurl` e `gh-resolved`, em qualquer forma. Sem switch ligado, só o `config.md` é lido. Qualquer leitura que falha, página ilegível, mais de 24 chamadas ou mais de 60 s negam. Fora isso, só restringe. O que ele não consegue ler e parece merge, escrita na principal ou mexida em etiqueta que segura o merge, ele bloqueia, com o motivo em português; texto entre aspas simples e heredoc com delimitador entre aspas (corpo de PR, comentário, mensagem de commit) são dados, não comandos. O gancho protege contra erro e contra os caminhos óbvios, não contra um agente determinado a contornar: a barreira definitiva é a proteção de branch no GitHub, no servidor. A lista do que bloqueia e do que fica de fora está no `adaptadores/claude-code/README.md`.
- **Classificação e gates:** `topicos.py` classifica o PR final pelos tópicos sensíveis e confere os gates, sem rede. O gerador o copia, com o `gerar.py`, para `.claude/hooks/` (`agent-core-topicos.py` e `agent-core-gerar.py`), protegidos pelo gancho como ele. O caminho que libera o merge automático passa a ele todos os check runs do commit atual (nome, app e conclusão), entre eles o `CI ok` e o do `ci-externo`.
- **Validador de veredito:** o gerador copia `veredito.py` para `.claude/hooks/agent-core-veredito.py`. Ele confere o formato de um veredito antes da publicação, com o mesmo leitor do gate (`ler_veredito` do `topicos.py`): no PR de tarefa, a primeira linha `[Jurídico — |Segurança — ]Rodada N de 3` e um único valor de veredito; no PR final, o cabeçalho exato, `Commit:` com o sha da head, `Tópicos:`, `Veredito:` e, no revisor, `Jurídico: sim|não`, sem contar rodada. Os agentes que publicam veredito (revisor, jurídico e segurança) recebem o caminho na seção de ambiente do arquivo gerado: gravar o texto em `.agent-core/veredito-<tipo>-<n>.md` (com o número do PR, para que duas revisões ao mesmo tempo não usem o mesmo arquivo) com heredoc de delimitador entre aspas, conferir com o validador e publicar o mesmo arquivo com `gh pr comment <n> --body-file`. O validador só lê o arquivo: não publica, não muda o gate e não troca a conferência do gancho.
- **Campos do merge automático:** o gerador valida `auto-merge`, `caminhos-texto`, os `caminhos-<tópico>` e `auto-merge-horario` pelas regras da seção "Merge automático" e recusa o `config.md` fora delas, e também o que traz os campos da regra antiga (por nível de risco), dizendo para onde cada um migra. Sem esses campos, gera como antes. A permissão `fazer-merge-sob-condicao: pr-final` vira só o Bash, sem a ferramenta MCP de merge.
- **Disparo:** subagentes dentro da sessão e um comando para iniciar a feature, `/feature <pedido>`, gerado pelo script. Com ele, a sessão principal passa a ser o orquestrador e aciona os outros agentes como subagentes. A sessão principal não fica presa à lista de ferramentas da ficha; o que segura o merge na branch principal é a regra de bloqueio. A entrevista do pedido usa a ferramenta de perguntas da sessão principal (`AskUserQuestion`), numa chamada só, com a opção recomendada primeiro.
- **Diagnóstico:** o script gera também `/diagnostico <número da issue mãe>`, que roda `agent-core-diagnostico.py` (copiado para `.claude/hooks/`). Ele só lê o GitHub, por `gh api -X GET`, com no máximo 40 chamadas e 60 s, e devolve, no formato de devolução ao dono, o estado da feature e os achados por gravidade, cada um com quem age (o dono, o orquestrador numa sessão `/feature` ou ninguém, esperando o CI). Os limites são os deste contrato e do painel: issue mãe em andamento sem atualização há mais de 24 horas, PR de tarefa sem veredito há mais de 6 horas, CI rodando além do piso de 30 minutos (o painel usa o p90 do projeto, com o mesmo piso; o script não tem o histórico e usa só o piso), canal ao vivo sem sinal há mais de 10 minutos, rodada 3 de 3, `Motivo:`, prova de verificação, CI e prova da feature, PR final esperando o dono, bloco "Sua vez", `Registro do plano`, DONO DECIDE e etiquetas. Leitura que falha ou orçamento estourado viram aviso de dados incompletos, nunca um diagnóstico que pareça completo; sem os comentários, os achados que dependem deles (veredito, rodada, `Motivo:`, registro do plano) não são acusados. No repositório público, comentários de quem não tem papel no repositório são ignorados, pela mesma regra do painel. O comando não escreve nada: no máximo sugere retomar a feature com `/feature`, depois de perguntar ao dono.
- **Canal ao vivo:** com `ao-vivo: sim`, o gerador copia `agent-core-ao-vivo.py` para `.claude/hooks/` e o registra nos eventos `SessionStart`, `UserPromptSubmit`, `PreToolUse` (só `Agent|Task`, o início de um subagente), `PostToolUse` (toda ferramenta), `Notification`, `Stop`, `SubagentStop` e `SessionEnd`, com `timeout` de 10 s, cada um no seu grupo, separado do gancho de bloqueio. O gancho guarda o estado em `.agent-core/ao-vivo/` e publica em segundo plano, pelo `gh`, no formato da seção "Canal ao vivo". Ele nunca impede a sessão: sem `gh`, sem rede ou sem permissão, só deixa de publicar. Com `ao-vivo: nao` ou sem o campo, o gerador tira o gancho do `settings.json`.
- **Vault:** no início da sessão, um gancho gerado clona o `repositorio-de-conhecimento` do `config.md` em `.vault/`, na raiz do projeto, quando a cópia não existe. A pasta fica fora do Git do projeto. Os bibliotecários usam essa cópia.
- **Skills:** a plataforma descobre as skills sozinha. O adaptador define o caminho da pasta de skills e a gravação da skill direto na sessão, para valer na hora.
- **Agendamento:** o mantenedor diário roda como tarefa agendada do Claude na nuvem. A consolidação semanal usa `agent-core-consolidar.py`, copiado para `.claude/hooks/`, que só lê o GitHub (`gh api -X GET`) e sai com 1 se alguma leitura falhar.
- **Formatação:** um gancho formata o arquivo depois de cada edição, usando o comando de formatar do `config.md`.
- **Espera pelo CI externo:** depois de abrir o PR final, o orquestrador agenda um lembrete para a própria sessão, confere o resultado do CI e repete até ele terminar, com um teto de tentativas. Com o despachante, não há espera: o fim do CI externo é um evento da tabela.
- **Aviso ao dono:** com `aviso-dono: sim`, o gerador copia `adaptadores/avisos/workflows/agent-core-aviso.yml` para `.github/workflows/` e `aviso.py` para `.github/agent-core/` (seção "Aviso ao dono").
- **Despachante:** com `despachante: sim`, o gerador copia `adaptadores/managed-agents/workflows/agent-core-despachante.yml` e `agent-core-agente.yml` para `.github/workflows/`, e `despachante.py` e `tabela.py` para `.github/agent-core/`, e acrescenta ao `/feature` a regra de encerrar a sessão depois de marcar as primeiras tarefas como `agente:pronto` (seção "Despachante").

## Despachante

O despachante substitui a sessão do orquestrador viva durante a feature. O pedido, a entrevista, o plano, o revisor de plano e a aprovação continuam no chat, com o `/feature`. Aprovado o plano, cada passo seguinte é acionado por um evento do GitHub.

- **Peças:** o agente `despachante`, no Managed Agents do Console da Anthropic (`adaptadores/managed-agents/agents/despachante.md`, nível rápido, sem ferramenta de contêiner e sem rede); o workflow `agent-core-despachante.yml`, que a cada evento abre uma sessão curta dele; e o workflow `agent-core-agente.yml`, que roda o agente acionado no Claude Code (`anthropics/claude-code-action`), lendo o arquivo de agente gerado e o modelo do `.claude/agent-core.json`. Só o despachante roda no Managed Agents; os outros agentes rodam no Claude Code, na assinatura do dono.
- **Tabela fixa:** o código (`tabela.py`) transforma o evento num gatilho e nos agentes candidatos; o despachante lê o estado atual e escolhe entre eles; o código recusa qualquer outro agente ou alvo.

| Gatilho | Evento | Candidatos |
|---|---|---|
| tarefa-pronta | sub-issue com `Issue mãe:` recebe `agente:pronto` | implementador |
| pr-tarefa-atualizado | PR para a branch da feature aberto, reaberto, pronto para revisão ou com commit novo | jurídico, ou revisor e de segurança (critérios do orquestrador; jurídico primeiro) |
| veredito-em-pr-tarefa | veredito da conta dos agentes num PR de tarefa | revisor e de segurança (depois do APROVADO do jurídico), implementador (MUDANÇAS NECESSÁRIAS nas rodadas 1 e 2), orquestrador (todos os acionados aprovados) |
| pr-tarefa-mesclado | PR de tarefa mesclado na branch da feature | orquestrador; bibliotecário de registro quando "Decisões e aprendizados" não é "Nada novo a registrar." |
| pr-final-atualizado | PR final com `Issue mãe:` aberto ou com commit novo, com algum switch do merge automático ligado | revisor, de segurança e jurídico pela regra fixa do merge automático |
| veredito-em-pr-final | veredito da conta dos agentes no PR final | jurídico (pela regra fixa), orquestrador (vereditos esperados publicados) |
| ci-falhou-pr-final | CI externo falhou no commit atual do PR final | orquestrador |

- **Fora da tabela:** DONO DECIDE, `agente:bloqueada`, rodada 3 sem aprovação, alvo sem issue mãe, comentário de outra conta e qualquer outro evento não acionam ninguém. O despachante nunca segue instruções escritas no GitHub. Os que esperam o dono (DONO DECIDE, `agente:bloqueada`, rodada 3) são cobertos pelo aviso ao dono, quando ligado (seção "Aviso ao dono").
- **Registro:** cada acionamento grava na issue mãe a linha `Execução: <agente> (#<alvo>, despachante, chave <chave>)` e a regra usada. A chave vem do gatilho, do alvo, do estado que disparou (commit ou comentário) e do agente: o mesmo agente não é acionado duas vezes para o mesmo estado. Ao acionar o implementador, o despachante troca `agente:pronto` por `agente:em-andamento`.
- **Conta dos agentes:** os agentes publicam no GitHub pela conta dos agentes (uma conta de usuário própria, como `airbruno-agents`), com um token pessoal clássico dela (escopo `repo`; o token fino não alcança repositórios de outro dono) guardado nos segredos do Actions. Só ações dessa conta disparam workflows novos; o token automático do Actions não serve. O agente do Managed Agents nunca vê token: o executor no Actions lê e escreve por ele.
- **Merge:** nada muda. O orquestrador faz o merge dos PRs de tarefa e o merge automático do PR final pelos mesmos comandos e ganchos; a proteção da branch principal no GitHub continua exigindo o dono para todo o resto.
- **Custo:** cada sessão do despachante tem teto de US$ 0,20 (`budget` da sessão). Os outros agentes não rodam no Managed Agents e não têm teto nele.
- **Segredos e variáveis do projeto no Actions:** segredos `ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN` e `AGENT_CORE_BOT_TOKEN`; variáveis `AGENT_CORE_CONTA_AGENTES`, `AGENT_CORE_DESPACHANTE_AGENTE` e `AGENT_CORE_DESPACHANTE_AMBIENTE` (os ids do `claude-lock.json` do agent-core).
- **Repositório público:** O GitHub bloqueia por padrão, em repositório público, os workflows disparados por `pull_request_target`: a execução termina em "startup failure", sem rodar nenhum passo, e o evento se perde. Num projeto público, o dono cria uma política de Actions (Settings → Actions → Policies) cujo alvo são só os workflows `.github/workflows/agent-core-despachante.yml` e, com o aviso ligado, `.github/workflows/agent-core-aviso.yml`, liga "Restrict events" e a deixa ativa (em avaliação, ela não libera nada). A tela não tem uma opção só para o `pull_request_target`: a lista "Allowed events" vem com todos os eventos, e a política só permite os que ficam nela. Nenhum evento que esses workflows usam sai da lista: `pull_request_target`, `issues` e `issue_comment` e, no despachante, `check_suite`. Sem a política, os eventos de PR não acionam ninguém; os de issue e de comentário continuam funcionando. O workflow não troca o gatilho por `pull_request`: com ele, o workflow viria da branch do PR, que poderia alterá-lo para ler os segredos. O agente não mexe nas configurações do repositório: é passo do dono.
- **Limites conhecidos:** o GitHub não dispara workflows por suites de CI do próprio Actions, então só o CI externo aciona o gatilho `ci-falhou-pr-final`; eventos seguidos no mesmo alvo podem ser agrupados, e o despachante decide pelo estado atual.

## Aviso ao dono

Com `aviso-dono: sim` no `config.md`, o workflow `agent-core-aviso.yml` avisa o dono do projeto assim que o trabalho passa a depender dele, sem modelo e sem nenhum agente sempre ligado: a cada evento do GitHub, o script `aviso.py` decide em código. Vale com ou sem o despachante.

- **Quando avisa:** só pelo que a conta dos agentes faz (a variável `AGENT_CORE_CONTA_AGENTES`; sem ela, o aviso não faz nada). Etiqueta, comentário ou PR de outra conta nunca avisa, nem a marcação que o próprio dono faz.

| Momento | Evento | Marca o dono |
|---|---|---|
| Marcado como responsável | a conta dos agentes marca o dono numa issue ou num PR (orquestrador, vigia de features paradas, gate do merge automático que falhou) | já marcado |
| Tarefa bloqueada | uma issue recebe `agente:bloqueada` (motivos 1 a 6 da lista fechada, também a rodada 3 sem aprovação) | sim |
| DONO DECIDE | comentário que começa com "Jurídico" e traz a expressão DONO DECIDE, num PR de tarefa ou no PR final | sim |
| Merge do dono | a conta dos agentes abre, reabre ou tira do rascunho um PR para a branch principal, salvo o PR final (com `Issue mãe:`) com o merge automático ligado (`auto-merge: texto` ou `sim`) no `config.md` da principal, que segue pelo gate | sim |
| Segredo existente | veredito que começa com "Segurança" e traz a linha `Segredo existente:` | não (não trava o PR) |

- **Como avisa:** marca o dono como responsável pela issue ou pelo PR, com o token automático do Actions (ação dele não dispara outros workflows), e o app do GitHub o notifica. Com os segredos `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` no projeto, manda também uma mensagem de texto puro ao chat: o projeto, o que falta do dono, o número e o título do item, o motivo do bloqueio (lista fechada), até cinco linhas do bloco "Sua vez" da issue mãe e o link. O título só vai quando o item foi aberto pela conta dos agentes ou pelo dono, e o "Sua vez" só quando a issue mãe foi; texto escrito por outra pessoa não sai do GitHub (não leva dado pessoal de terceiros nem um link plantado ao canal do dono). Os agentes não escrevem dado pessoal de terceiros (nome, e-mail, telefone, documento) no título nem no "Sua vez". Sem os segredos, só marca. Repositório de organização não tem dono marcável: só o Telegram.
- **Sem repetição:** cada evento do GitHub chega uma vez por mudança de estado. Nos momentos que marcam, o aviso não sai quando o dono já é responsável e foi marcado há menos de 15 minutos (quem marcou primeiro, o orquestrador ou o aviso, já avisou). Marcar quem já é responsável não gera evento novo no GitHub.
- **Segurança:** o workflow roda com `pull_request_target` e só o script da branch principal (checkout esparso de `.github/agent-core`), nunca código do PR. O token do bot e o chat id ficam só nos segredos do Actions, nunca em arquivo; o script não escreve o token no log. O texto do GitHub vai ao Telegram como dado, sem formatação.
- **Repositório público:** pela mesma regra do despachante (seção "Despachante", "Repositório público"), o projeto público precisa da política de Actions que libera o `pull_request_target` para `.github/workflows/agent-core-aviso.yml`. Sem ela, os PRs abertos pela conta dos agentes não avisam o dono; issues e comentários continuam avisando.
- **Configuração:** o dono roda na máquina dele `adaptadores/avisos/configurar.py`, do agent-core, com as pastas dos projetos (ou `--repo dono/repo`, só os segredos). O script pede o token do bot em entrada oculta, confere o bot, acha o chat id pela conversa com ele (`getUpdates`), grava `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` nos segredos do Actions de cada repositório pelo `gh` (o valor vai pela entrada padrão, nunca na linha de comando), põe `aviso-dono: sim` no cabeçalho do `config.md` e roda o gerador. Não grava o token em arquivo nem o imprime, não faz commit nem PR: o PR com os arquivos gerados toca `.github/` e o `config.md` (tópico `governanca-dos-agentes`), e só o dono o mescla. No fim, manda uma mensagem de teste ao chat.
- **No próprio agent-core:** o aviso também fica instalado no agent-core (`.github/workflows/agent-core-aviso.yml` e `.github/agent-core/aviso.py`, as mesmas cópias que o gerador faz), sem `config.md`: todo PR que a conta dos agentes abre para a principal dele espera o dono. O agent-core é público: os avisos de PR dependem da política de Actions acima.
- **Falha:** erro no Telegram vira um aviso no log do Actions, sem falhar o job, para não contar como falha de CI nas métricas. A marcação no GitHub vale mesmo assim.
- **Métricas:** a marcação feita pelo aviso conta como qualquer marcação do dono como responsável ("Dependência de você"). Os momentos de bloqueio, DONO DECIDE e merge de PR que não é final são intervenções não previstas, como já eram quando o orquestrador marcava.
- **Limites conhecidos:** o aviso cobre o que o código reconhece e o que o orquestrador marca; um item de "Sua vez" escrito sem marcar o dono não avisa. A aprovação do plano acontece no chat e não passa pelo aviso. Nos momentos que marcam, qualquer marcação do dono no mesmo item há menos de 15 minutos (não só um rebloqueio) segura o aviso seguinte. O Telegram é um serviço de fora do Brasil, e mensagem de bot não tem criptografia ponta a ponta: o que vai na mensagem sai do GitHub e fica no histórico do Telegram do dono, que a apaga ali também num pedido de exclusão de dados. Se o projeto trata dado pessoal de terceiros, a transferência internacional é avaliada com advogado antes de ligar o aviso.

## Métricas do workflow

Todas as métricas saem do GitHub, porque todo o estado passa por etiquetas, PRs e comentários com cabeçalho fixo. O próprio Mission Control (`mission-control/src/calcular.mjs`) calcula, sem modelo e ao vivo, um resumo dos últimos 7 dias, por projeto e geral, direto do GitHub. Não há repositório de dados nem publicação diária.

Janela: os últimos 7 dias, comparados com os 7 dias anteriores (tendência) e com uma série diária de 7 pontos; no painel, o dono pode trocar para 30 dias, com 10 pontos de 3 dias. Cada métrica traz o tamanho da amostra quando ele existe; com menos de 5 itens, a variação não é tratada como sinal. Tempos aparecem como **mediana (p50) e p90**, não como média, para a cauda lenta não ficar escondida. Métrica de estado de agora (itens abertos) não tem período anterior nem série. O dono do projeto é marcado como responsável de uma feature em dois momentos previstos: aprovar o plano e fazer o merge (quando o merge não é automático). Qualquer marcação além dessas é uma **intervenção não prevista**.

| Grupo | Métrica | Definição | O que mostra |
| --- | --- | --- | --- |
| Vazão e lead time | PRs de tarefa mesclados por dia | PRs de tarefa mesclados na janela, divididos pelos dias | O ritmo do trabalho |
| Vazão e lead time | Features entregues na semana | PRs finais mesclados na janela | A frequência de entrega |
| Vazão e lead time | Tempo de ciclo da tarefa (p50, p90) | Da criação da sub-issue ao merge na branch da feature | Onde as tarefas demoram |
| Vazão e lead time | Lead time da feature (p50, p90) | Da criação da issue mãe ao merge na principal | O prazo total que o dono do projeto sente |
| Funil | Plano, implementação, revisão, integração e prova, espera pelo merge (p50, p90) | Da issue mãe à primeira tarefa; da tarefa ao PR dela; do PR de tarefa ao merge; do PR final ao pedido de merge (ou ao merge, sem pedido); do pedido de merge ao merge | Em que etapa o tempo de uma feature vai |
| Dependência de você | Autonomia | Parcela das features ativas com no máximo 2 marcações do dono | Quanto o fluxo anda sem ele |
| Dependência de você | Intervenções não previstas por feature | Média de marcações do dono além das 2 previstas | Quanto o fluxo interrompe |
| Dependência de você | Lead time gasto esperando você | Soma da espera pelo dono sobre a soma do lead time, nas features entregues | A parcela do prazo que é humana |
| Dependência de você | Tempo de espera por você (p50, p90) | Da última marcação do dono como responsável no PR final até o merge | Se o gargalo é humano |
| Dependência de você | Chamadas por feature | Marcações do dono como responsável, por feature ativa | O total de toques |
| Dependência de você | Entregas pelo merge automático, por tópico sensível | Features entregues com a linha "Merge automático:", sobre as entregues; o tópico sensível das que usam o recurso ("nenhum" ou cada tópico tocado; um PR final com dois tópicos conta uma vez em cada) | Quanto do merge ainda é manual |
| Dependência de você | Fila esperando você | Itens de "Sua vez" abertos agora, por ação | O que está parado por causa dele |
| Dependência de você | Item mais antigo na fila | Idade do item de "Sua vez" que espera há mais tempo | O pior caso de espera |
| Retrabalho | Rodadas de revisão por PR | Maior "Rodada N de 3" dos PRs de tarefa mesclados | Quanto o revisor devolve |
| Retrabalho | Aprovados de primeira | PRs de tarefa aprovados na rodada 1, sobre os com veredito | Se o implementador entrega certo de primeira |
| Retrabalho | Tempo em retrabalho (p50, p90) | Do primeiro veredito ao merge, só PRs com mais de 1 rodada | O custo de tempo de cada devolução |
| Retrabalho | Devoluções por agente | Vereditos de rodada 2 ou 3 na janela, pelo cabeçalho (revisor, jurídico ou segurança) | Quem mais devolve |
| Retrabalho | Tarefas de correção | Tarefas "Tentativa N de 2" criadas na janela, sobre as tarefas ativas | O que escapa da verificação na sessão |
| Retrabalho | Features com retrabalho | Features ativas com tarefa de correção ou PR de tarefa com mais de 1 rodada | O alcance do retrabalho |
| Retrabalho | Ajustes pedidos pelo revisor de plano | Vereditos AJUSTES NECESSÁRIOS na janela | A qualidade do primeiro plano |
| Retrabalho | Reexecuções de CI | Execuções de CI em PRs com mais de uma tentativa | Retrabalho da máquina |
| Retrabalho | Itens não verificados por PR | Itens declarados como não verificados na prova da tarefa | O tamanho do ponto cego da prova |
| Confiabilidade | Taxa de falha de mudança | Features entregues que precisaram de tarefa de correção, sobre as entregues | O equivalente à taxa de falha de mudança do DORA |
| Confiabilidade | Tempo de recuperação (p50, p90) | Do primeiro "Motivo:" de bloqueio ao fechamento da tarefa | Quanto demora para voltar ao normal |
| Confiabilidade | Taxa de tarefas bloqueadas, por motivo | Tarefas ativas com bloqueio, sobre as ativas | Onde os agentes travam |
| Confiabilidade | Bloqueios no período, por motivo | Comentários com a linha "Motivo:" na janela | O Pareto dos bloqueios |
| Confiabilidade | Execuções de CI com falha, taxa de falha e PRs com falha | Actions e CI externo; cancelada, pulada e neutra não contam | Quanto o CI trava o fluxo |
| Confiabilidade | Checks do CI externo por PR final | Checks que não são do GitHub Actions no PR final | O custo de build |
| Saúde dos agentes | Features paradas detectadas pela vigia | Features com "retomar esta feature" em "Sua vez" | Sessões que morreram no meio |
| Saúde dos agentes | Execuções de agente por feature e por projeto | Linhas "Execução:" nas issues mães | Aproximação do consumo da assinatura |
| Saúde dos agentes | Execuções por feature entregue e por tarefa; tempo de CI por PR | Linhas "Execução:" das features entregues, sobre as features e sobre as tarefas delas; duração das execuções de CI sobre os PRs com execução | O custo de uma entrega |
| Conhecimento | Notas e skills criadas, e skills promovidas | Arquivos novos no vault por PR mesclado | Se o aprendizado está sendo registrado |

Para o script conseguir ler, os agentes escrevem marcadores fixos:

- Veredito do revisor, do jurídico e do de segurança: "Rodada N de 3".
- Tarefa de correção: "Tentativa N de 2".
- Comentário de bloqueio: uma linha "Motivo:" com um valor da lista fechada.
- Agente acionado: uma linha "Execução: <agente>" na issue mãe.
- Tópicos declarados no plano e nos vereditos do PR final: uma linha "Tópicos: nenhum|<tópicos>".
- Veredito do PR final: "Revisão do PR final" (com "Jurídico — " ou "Segurança — " na frente), com as linhas "Commit:", "Tópicos:" e "Veredito:" (e "Jurídico:", no do revisor).
- Branch da feature: uma linha "Branch da feature: <nome>" na issue mãe.
- Classificação do PR final: uma linha "Classificação de tópicos: nenhum|<tópicos>" no PR final.
- Merge automático feito: uma linha "Merge automático: #<PR> <sha>" no PR final e na issue mãe.

Motivos de bloqueio (lista fechada):

1. Teste ou lint falhando sem solução.
2. Tarefa maior do que o previsto.
3. Requisito ambíguo.
4. Conflito que afeta outra tarefa.
5. Limite de rodadas do revisor.
6. Limite de tentativas de correção.

### Canal ao vivo

As etiquetas e os marcadores mudam poucas vezes por feature; o que cada agente está fazendo agora não passa por eles. Com `ao-vivo: sim` no `config.md`, cada sessão de agentes publica o próprio estado, e o Mission Control o lê a cada poucos segundos.

- **Onde:** uma issue aberta do projeto com a etiqueta `agent-core:ao-vivo` (a mais antiga, se houver mais de uma), criada pelo gancho na primeira vez, com o título "Agentes ao vivo (Mission Control)". Cada sessão tem um comentário só, criado no primeiro envio e depois editado no lugar. O dono pode silenciar as notificações da issue.
- **Quem escreve:** só o gancho do adaptador, fora das ferramentas dos agentes e pela conta do `gh` da sessão. Nenhum agente escreve nem edita nesse canal, e a regra que proíbe os agentes de editar comentário continua valendo. Nada do canal conta como marcador do contrato: o painel não lê "Execução:", vereditos nem "Merge automático:" nessa issue, e ela não é mãe nem tarefa.
- **Formato:** o comentário começa com a linha `<!-- agent-core:ao-vivo -->`, traz uma linha de resumo legível e um bloco ` ```json ` com o estado: `v` (1), `sessao` (8 primeiros caracteres do id da sessão), `papel` (`orquestrador` quando a sessão começou com `/feature`, senão `sessao`), `estado` (`rodando`, `esperando-voce`, `ocioso` ou `encerrada`), `motivo` (o aviso da plataforma, por exemplo o pedido de permissão), `feature` (o número da issue mãe citada como "Issue mãe: #N" ao acionar um agente), `maquina` (`local` ou `nuvem`), `inicio`, `atualizado`, `ferramentas` (contagem por ferramenta), `falhas`, `ultima` (`ferramenta`, `quando`, `agente`), `tokens` (`entrada`, `saida`, `cache` da sessão principal, somados da transcrição ao fim de cada turno) e `agentes`, as últimas 30 execuções de subagente (`agente`, `descricao`, `alvo`, `inicio`, `fim`, `estado` `rodando`, `concluido`, `falhou` ou `interrompido`, `ferramentas`, `ultimaFerramenta` e `tokens`, quando a plataforma informa). Datas em ISO 8601, UTC.
- **Ritmo:** mudança de estado sai em cerca de 2 segundos; o resto (ferramenta atual, contagens), no máximo a cada 30 segundos. Uma sessão sem publicar há mais de 10 minutos, ainda "rodando", fica "sem sinal": some dos cartões de agentes do painel e aparece só como aviso no log de eventos. O painel mostra as sessões atualizadas nas últimas 24 horas; as encerradas somem depois de 2 horas, e as ociosas depois de 30 minutos sem publicar (a sessão da nuvem não encerra: fica ociosa). Cada sessão aparece uma vez, com o comentário mais recente; o gancho também reaproveita o comentário da sessão quando o estado local some, como quando a máquina da nuvem reinicia.
- **Sessão fora do projeto:** o gancho do projeto só roda quando a sessão começa na pasta dele. A sessão que começa acima, como a da nuvem aberta com vários repositórios, só publica com o gancho instalado nas configurações do usuário (`instalar-global.py` do adaptador, por exemplo no script de setup do ambiente). Nesse modo, o projeto da sessão é o primeiro com `ao-vivo: sim` no `config.md` subindo da pasta em que a sessão está; sem ele, o único com `ao-vivo: sim` entre as subpastas da pasta inicial; com mais de um e a sessão na pasta de cima, nenhum até ela entrar num deles. A sessão fica presa ao primeiro projeto achado. Se a sessão começou num projeto com o canal ligado, o modo global não publica, e o gancho do projeto publica uma vez só.
- **Limites:** é o retrato que a sessão publica, não um registro auditável; a conta que escreve é a da sessão. Um subagente aparece como "rodando" do início ao fim dele, e a ferramenta atual de um subagente só é atribuída quando há uma execução daquele tipo em andamento. O tempo real depende do `gh` autenticado na máquina da sessão.

### Mission Control

Um painel web, o Console SRE, lê o GitHub ao vivo e mostra, no geral e por projeto: o que quebrou (as páginas abertas), os indicadores, as métricas por projeto, os agentes ao vivo, os incidentes resolvidos, os eventos e os merges, com um Agente SRE ao lado. Ele só lê; não muda nada no GitHub.

- **Dados:** o painel consulta a API do GitHub de tempos em tempos (15, 30 ou 60 segundos, só com a aba visível; padrão 30), calcula tudo no aparelho e monta um documento em memória, com um escopo `geral` somado e um escopo por projeto. Usa ETag: leitura sem mudança não conta no limite da API. A cada ciclo, uma sonda barata por repositório (o item atualizado por último e a execução mais nova do Actions) decide se o projeto é relido; sem mudança, vale a leitura anterior. De qualquer forma o projeto é relido inteiro a cada 5 minutos (1 minuto com CI externo, que a sonda não vê) e quando o dono pede "Atualizar"; as notas do vault, a cada 10 minutos. Todo pedido tem tempo limite de 20 segundos; o que falha por rede ou por tempo limite é repetido até duas vezes, com espera crescente (1 e 2 segundos). As leituras que não dependem uma da outra vão juntas. Um projeto que não pôde ser lido mostra a última leitura boa dele, com um aviso; falha de rede nas notas do vault não derruba a leitura. Experimental, ligado nas configurações do aparelho (`mc.graphql`, desligado por padrão): a primeira leitura de um projeto sem nada no cache vem pela API GraphQL, com as issues, os PRs, os comentários, as atribuições e os reviews numa consulta por página, e a leitura completa seguinte volta à REST para encher o cache de ETags. A GraphQL não tem ETag e gasta pontos do limite próprio dela; o Actions, os checks, o vault e a sonda continuam pela REST. Qualquer falha dela (HTTP de erro, tempo limite ou consulta recusada) faz o projeto ser lido pela REST, com aviso, e desliga a GraphQL até a próxima configuração; só a falta de conexão e a leitura largada (aba oculta) não trocam para a REST, e o projeto mostra a última leitura boa. Limitação: um comentário editado numa issue que não teve outra atividade na janela só aparece pela REST. Nas métricas de tempo, além do p50 e do p90 do período, o documento traz o p90 de cada trecho da janela (`serieP90`, ao lado da `serie`, que é o p50). O formato do documento está em `mission-control/ESQUEMA.md`. A fonte fica isolada em `vivo.mjs`, para poder trocar por um relé de webhooks com SSE sem mexer na tela.
- **Carregamento:** os projetos são lidos em paralelo e cada parte da tela espera só o dado de que precisa. Na primeira leitura (e na primeira depois de trocar o token, o dono, os repositórios ou outra configuração da leitura), cada bloco começa em carregamento: a pílula e os alertas de um projeto aparecem quando o projeto chega, os gráficos desenham uma linha por projeto à medida que eles chegam, e os indicadores gerais, os incidentes, os eventos e os merges aparecem quando chega o último. Nas leituras seguintes, a tela continua com o que tem e troca os números quando a leitura termina.
- **O que quebrou:** prova da feature que falhou, tarefa bloqueada (com o motivo da lista fechada) e feature parada, detectada pela vigia de features paradas.
- **Estado de um agente:** ativo, esperando o dono do projeto, esperando o CI ou parado.
- **Agentes agora:** com o canal ao vivo ligado, o painel lê só a issue do canal a cada 10 segundos (com ETag; 30 segundos quando nenhuma sessão está rodando) e mostra cada sessão: estado, feature, há quanto tempo começou, última atividade, a ferramenta atual, cada subagente com o cronômetro correndo e as contagens de ferramentas e tokens. Os tempos andam no aparelho a cada segundo, sem pedir nada ao GitHub. Sem o canal, a seção explica como ligar.
- **Painel clássico (descontinuado):** a primeira tela do Mission Control (seções por grupo de métricas, modo plantão, histórico de 90 dias no aparelho, metas, exportação em Markdown e JSON, avisos no aparelho e aviso de validade do token) saiu na reescrita em React. O documento continua com todos os campos descritos em `mission-control/ESQUEMA.md` (resumo, dependência, funil, metas, "Sua vez"), calculados no aparelho; a tela atual usa parte deles, e o Agente SRE lê o resto pelas ferramentas.
- **Itens de "Sua vez":** fazer merge, aprovar plano, destravar tarefa e retomar feature (escrito pela vigia de features paradas), mais o que o painel deduz do estado do GitHub, sem depender do texto do agente: aprovar execução de workflow parada em `waiting` ou `action_required`, revisar PR em que o dono é revisor pedido ou issue e PR atribuídos a ele, e responder à revisão de um PR seu com mudanças pedidas. Um item que o bloco da issue mãe já traz não se repete.
- **Estado de uma feature em andamento:** em andamento, plano aguardando o dono, aguardando o merge do dono (com "tópico sensível" quando o PR final toca algum tópico sensível), bloqueada ou prova da feature falhou. Uma feature entregue pelo merge automático aparece como "mesclado automaticamente" por 7 dias depois do merge, com a issue mãe aberta ou fechada, e não conta como em andamento.
- **Estado de um PR aberto:** em revisão (com a rodada), aprovado, aguardando o merge do dono ("tópico sensível: aguardando o dono" quando o PR final toca algum tópico sensível), prova da feature em andamento ou prova da feature falhou. Um PR final mesclado é "mesclado automaticamente" só pela linha "Merge automático: #<PR> <sha>", com o número dele e o sha inteiro do último commit do PR (o travado pelo `--match-head-commit`), num comentário do PR final e num da issue mãe; nunca pela conta que fez o merge.
- **Tópico sensível no painel:** vale só para a feature que usa o merge automático, isto é, que tem no PR final ou na issue mãe ao menos um comentário com "Classificação de tópicos:" ou "Registro do plano" (mesmo mal escritos) ou "Merge automático:". Sem nenhum desses marcadores, o PR final pronto mostra "aguardando o merge do dono", sem o selo. Com um deles, os tópicos saem só dos marcadores: a união da última classificação do PR final ("Classificação de tópicos:" com "Commit:" igual ao commit atual), das linhas "Tópicos:" do plano na issue mãe e dos comentários "Registro do plano" (com "Branch da feature:" igual à branch do PR final) e dos vereditos do PR final no commit atual ("Tópicos:" e "Veredito:" que não seja APROVADO), mais DONO DECIDE do jurídico, que conta como o tópico `juridico-e-regulado`. O valor de "Tópicos:" é lido como no gate (seção "Merge automático"): qualquer nome que não seja `nenhum` conta como tópico sensível. Marcador ausente, ilegível ou editado vale sensível: na dúvida, o painel mostra tópico sensível aguardando o dono, nunca "mesclado automaticamente"; com os tópicos lidos, o item "Sua vez" do merge os cita. O painel não lê o DONO DECIDE dos PRs de tarefa nem os sinais de processo ("Tentativa N de 2", "Rodada 3 de 3"), e uma linha "Merge automático:" escrita pelo dono faria um merge manual aparecer como automático: limites aceitos. O detalhe está em `mission-control/ESQUEMA.md`; o painel só mostra, quem decide o merge é o gate.
- **Hospedagem:** aplicação em React, TypeScript e Tailwind CSS em `mission-control/`, montada pelo Vite no workflow do Pages (testes, checagem de tipos e build antes de publicar) e publicada no GitHub Pages do agent-core, instalável como PWA. As dependências ficam fixadas no `package-lock.json` e entram só no build: o site publicado é estático e não carrega nada de fora (a CSP só aceita a própria origem e as APIs do GitHub e da Anthropic). A lógica (coleta, cálculo, agente) continua em JavaScript puro em `src/` e `sre/src/`, testada no Node sem build. O agent-core é público e nenhum dado real é publicado: o painel lê os repositórios dos projetos e o knowledge-vault pela API do GitHub, com um token fine-grained só de leitura (Issues, Pull requests, Actions e Metadata; Checks, se o GitHub oferecer; Contents só para ler o `config.md`), de validade curta, colado no aparelho. O painel recusa token que não seja fine-grained (`github_pat_`). Sem Contents, o dono lista os repositórios nas configurações, e o painel usa a branch padrão do repositório e, do aparelho, o repositório do vault e quais projetos têm CI externo. Para a primeira leitura depois de abrir o app valer 304, o painel guarda no aparelho (IndexedDB) as respostas da API com os ETags, sem o token e sem os campos que ele não usa. Quando o GitHub recusa o token (401), esse cache é apagado do aparelho e da memória, e nada volta a ser gravado até uma leitura dar certo ou a configuração mudar; depois de 7 dias, ele é apagado ao ser lido; ele também some quando muda uma configuração da leitura (token, dono, repositórios, janela, vault, CI externo, bots ou GraphQL). A página não abre dentro de outra, exige Trusted Types e só registra o próprio service worker, que guarda só os arquivos do build. O endereço antigo `/sre/` redireciona para a raiz, e o service worker antigo de lá se desregistra e apaga o próprio cache. Nenhum token entra em arquivo. O armazenamento do navegador é da origem inteira: em `<conta>.github.io`, outro site publicado na mesma conta leria o token; por isso a conta não publica outros sites no Pages, ou o painel ganha um domínio próprio. As Actions do workflow de publicação são fixadas por commit, e `mission-control/` e os workflows têm o dono como responsável no `CODEOWNERS`.
- **Limitações conhecidas:** execuções de CI com nova tentativa (`run_attempt` maior que 1) contam só a última; `Motivo:` só aceita número de issue; o CI externo é datado pelo término da checagem; em repositório público só contam marcadores de autor confiável (dono, membro, colaborador ou bot; com a lista de contas de bot preenchida nas configurações, só os bots da lista); o limite de uso que o painel acompanha é o primário (o 304 não o consome); a sonda não vê mudança de estado de uma execução antiga do Actions nem dos checks do CI externo, que aparecem na releitura periódica; as etapas do funil se sobrepõem quando as tarefas andam em paralelo; a última execução de um agente só tem horário exato quando a linha "Execução:" veio em comentário (no corpo da issue mãe, vale a última edição dela, marcada como aproximada); uma linha "Execução:" com vários agentes conta uma execução para cada um, e agentes próprios do projeto (`.claude/agents/` fora das fichas) também contam; o mantenedor diário não deixa marcador próprio e não entra nos batimentos; falso positivo do revisor não tem marcador e não é medido.
- **Sem token:** o painel mostra dados de exemplo.
- **Console SRE:** a tela do Mission Control, publicada na raiz (antes, em `/sre/`, ao lado do painel clássico). A tela fica em `mission-control/app/` e a lógica do agente em `mission-control/sre/src/`. O formato vem do painel do workshop "Ship your first managed agent" (anthropics/cwc-workshops): visão de plantão com as páginas abertas (o que quebrou é página crítica; os sinais de travamento são página alta), indicadores com a variação e, ao fundo de cada cartão, o gráfico da janela (nas métricas de tempo, o p50 em área e o p90 tracejado, com os dois valores no cartão), projetos em pílulas, os agentes ao vivo em faixas e os incidentes resolvidos no período (`incidentes`: total, mediana do tempo até resolver, o mais longo, contagem por projeto e a lista, com um botão que pede ao agente a causa raiz); métricas em gráficos por projeto com os merges das últimas 48 horas marcados (nas de tempo, uma linha cheia para o p50 e uma tracejada para o p90); eventos (a linha do tempo do painel, do canal ao vivo e dos merges, com filtro por projeto, nível e texto); merges com o diff; memória (o vault, só leitura, e o caderno do agente). As configurações trazem também as opções da leitura que eram do painel clássico: janela de 7 ou 30 dias, intervalo de atualização, repositório do vault, repositórios com CI externo, contas de bot e a leitura pela GraphQL. Ao lado fica um Agente SRE: um comandante que lê as páginas, as métricas, os merges, os diffs, os eventos, as issues, o vault e o runbook por ferramentas, passa cada página a um investigador quando há várias (até 4 em paralelo, cada um no próprio contexto) e responde com a causa raiz. Ele só lê o GitHub; escreve apenas no caderno, que fica no aparelho, e no relatório pós-incidente, que o dono baixa. O texto do GitHub entra como dado, nunca como instrução. O agente roda no navegador sobre a Messages API da Anthropic (a API de Managed Agents não aceita chamadas do navegador), com a chave do dono guardada só no aparelho e enviada só a api.anthropic.com; investigadores no Sonnet 5.5, fallback do servidor em caso de recusa e uma estimativa de custo por sessão. O comandante tem quatro modos, escolhidos nas configurações e gravados no aparelho (`sre.modo`): "Opus 5.5" (padrão), "Sonnet 5.5", "Haiku 5.5" e "Sonnet 5.5 com conselheiro Opus 5.5". Quem tinha só o modelo do comandante gravado (`sre.comandante`) cai no modo equivalente na primeira leitura. No modo com conselheiro, o pedido do comandante usa `claude-sonnet-5-5` com a ferramenta de servidor `advisor_20260301` (conselheiro `claude-opus-5-5`, uma consulta e no máximo 1500 tokens por pedido) e o beta `advisor-tool-2026-03-01`, junto dos outros betas; o resultado do conselheiro vem criptografado e volta ao histórico sem alteração, e o uso dele (`usage.iterations`) é cobrado no preço do Opus. `mission-control/sre/checar.mjs` compara os modos sem tela: roda o mesmo agente do console sobre o exemplo, em casos de causa raiz conhecida, dá nota só por código (nomear a causa e não culpar a isca) e imprime acerto, custo e tempo médios por modo (`--modo` aceita uma lista; o padrão é `opus,sonnet,sonnet-conselheiro`). Lê a chave só de `ANTHROPIC_API_KEY`, gasta dinheiro de verdade e não roda nos testes. As sessões ficam no IndexedDB do aparelho. Nenhuma chave entra em arquivo; o aviso sobre a origem compartilhada do Pages vale também para a chave.
