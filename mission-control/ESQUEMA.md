# Esquema do documento do painel (`metricas.json`)

O Mission Control monta este documento em memória, a cada leitura ao vivo do GitHub (`src/calcular.mjs`); o arquivo de exemplo tem o mesmo formato. A tela só desenha o documento: o escopo `geral` já vem somado. Fonte das regras: `docs/CONTRATO.md`, seções "Métricas do workflow" e "Mission Control". Este arquivo não cria regra; em caso de diferença, vale o contrato.

Versão do esquema: `2`. Um arquivo com outro valor em `esquema` é recusado pelo painel (a versão 1 não é mais lida).

## Raiz

| Campo | Tipo | Valor |
| --- | --- | --- |
| `esquema` | número | Sempre `2` nesta versão. |
| `geradoEm` | texto | Data e hora do cálculo, a cada leitura do GitHub, ISO 8601 com fuso (`2026-12-04T10:00:00Z`). |
| `periodo` | objeto | `{"inicio": "AAAA-MM-DD", "fim": "AAAA-MM-DD", "anterior": {"inicio": "AAAA-MM-DD", "fim": "AAAA-MM-DD"}}`: os 7 dias do resumo e os 7 dias anteriores, usados na tendência. |
| `exemplo` | booleano, opcional | `true` só no arquivo de exemplo; o painel mostra o selo "Dados de exemplo". |
| `projetos` | lista | `[{"id": "logbook", "nome": "logbook"}]`, na ordem dos botões. `id` em minúsculas e kebab-case (`^[a-z0-9]+(-[a-z0-9]+)*$`); `geral` é reservado. |
| `escopos` | objeto | Uma chave `geral` e uma chave por `id` de projeto, cada uma com um escopo. |

## Escopo

Todos os campos são obrigatórios; lista vazia é válida.

### `quebrou`

O que quebrou, na lista fechada do contrato: prova da feature que falhou, tarefa bloqueada (com o motivo) e feature parada.

| Campo | Tipo | Valor |
| --- | --- | --- |
| `tipo` | texto | `prova-falhou`, `tarefa-bloqueada` ou `feature-parada`. |
| `projeto` | texto | `id` do projeto. |
| `titulo` | texto | Linha principal, por exemplo "Prova da feature falhou no PR final #21". |
| `detalhe` | texto | Linha secundária. |
| `motivo` | número, só em `tarefa-bloqueada` | 1 a 6, a lista fechada de motivos de bloqueio do contrato. |
| `tentativa` | número, só em `prova-falhou` | N de "Tentativa N de 2". |
| `link` | texto | URL da issue ou do PR. |

### `metricas`

Seis grupos: `vazao`, `dependencia`, `retrabalho`, `confiabilidade`, `saude`, `conhecimento`. Cada grupo é uma lista de métricas; o `id` vem da tabela abaixo, uma métrica do contrato por linha. O painel ignora um `id` que não conhece e mostra "sem dados" para um `id` da tabela que não veio. As definições estão no `docs/CONTRATO.md`.

Cada métrica:

| Campo | Tipo | Valor |
| --- | --- | --- |
| `id` | texto | Da tabela abaixo. |
| `valor` | número ou `null` | `null` = sem dados. Nas métricas de tempo é a mediana. A unidade é a da tabela. |
| `p90` | número ou `null`, opcional | Percentil 90, só nas métricas de tempo; mesma unidade de `valor`. |
| `anterior` | número ou `null`, opcional | O `valor` dos 7 dias anteriores. Ausente nas métricas de estado de agora. |
| `serie` | lista de 7 números ou `null`, opcional | O valor de cada dia da janela, do mais antigo ao mais novo. Ausente nas métricas de estado de agora. |
| `nota` | texto, opcional | Linha de apoio do cartão. |
| `detalhe` | lista, opcional | `[{"rotulo": "…", "valor": número}]`, para as métricas com detalhamento. |

| Grupo | `id` | Unidade de `valor` | `detalhe` | Tendência |
| --- | --- | --- | --- | --- |
| vazao | `prs-tarefa-por-dia` | PRs por dia | — | sim |
| vazao | `features-por-semana` | features | — | sim |
| vazao | `ciclo-tarefa` | horas (p50; `p90`) | — | sim |
| vazao | `ciclo-feature` | horas (p50; `p90`) | — | sim |
| dependencia | `autonomia` | fração de 0 a 1 | — | não |
| dependencia | `intervencoes-nao-previstas` | marcações por feature | — | não |
| dependencia | `parcela-espera-dono` | fração de 0 a 1 | — | sim |
| dependencia | `espera-pelo-dono` | horas (p50; `p90`) | — | sim |
| dependencia | `chamadas-por-feature` | marcações por feature | — | não |
| dependencia | `fila-sua-vez` | itens | por ação: `rotulo` = a `acao` de "Sua vez" | não |
| dependencia | `item-mais-antigo` | horas | — | não |
| retrabalho | `rodadas-por-pr` | rodadas | — | sim |
| retrabalho | `aprovados-de-primeira` | fração de 0 a 1 | — | sim |
| retrabalho | `tempo-em-retrabalho` | horas (p50; `p90`) | — | sim |
| retrabalho | `taxa-de-correcao` | fração de 0 a 1 | — | não |
| retrabalho | `features-com-retrabalho` | fração de 0 a 1 | — | não |
| retrabalho | `ajustes-revisor-de-plano` | ajustes | — | sim |
| retrabalho | `reexecucoes-de-ci` | execuções | — | sim |
| retrabalho | `nao-verificados-por-pr` | itens por PR | — | sim |
| confiabilidade | `taxa-falha-de-mudanca` | fração de 0 a 1 | — | sim |
| confiabilidade | `tempo-de-recuperacao` | horas (p50; `p90`) | — | sim |
| confiabilidade | `tarefas-bloqueadas` | fração de 0 a 1 | por motivo: `rotulo` = número do motivo (1 a 6) em texto | não |
| confiabilidade | `execucoes-ci-com-falha` | falhas | por projeto: `rotulo` = `id` do projeto | sim |
| confiabilidade | `taxa-falha-ci` | fração de 0 a 1 | — | sim |
| confiabilidade | `prs-com-falha-de-ci` | PRs | — | sim |
| confiabilidade | `ci-externo-por-feature` | checks por PR final | — | não |
| saude | `features-paradas` | features | — | não |
| saude | `execucoes-por-feature` | execuções | — | não |
| saude | `execucoes-por-projeto` | execuções | por projeto: `rotulo` = `id` do projeto | não |
| conhecimento | `notas-criadas` | notas | — | sim |
| conhecimento | `skills-criadas` | skills | — | não |
| conhecimento | `skills-promovidas` | skills | — | não |

Saíram da versão 1: `falhas-prova-feature`, `tentativas-correcao`, `correcoes-depois-do-plano` (viraram `taxa-de-correcao`) e `conflitos-por-feature` (sem fonte no contrato).

### `features`

Features em andamento e, por 7 dias, as entregues pelo merge automático (com a issue mãe aberta ou já fechada, pela data do merge do PR final).

| Campo | Tipo | Valor |
| --- | --- | --- |
| `projeto` | texto | `id` do projeto. |
| `nome` | texto | Título da issue mãe. |
| `issue` | número | Número da issue mãe. |
| `link` | texto | URL da issue mãe. |
| `feitas`, `total` | número | Tarefas feitas sobre o total. |
| `estado` | texto | `em-andamento`, `aguardando-plano`, `aguardando-merge`, `alto-risco` (aguardando o merge do dono, com o PR final de alto risco), `bloqueada`, `prova-falhou` ou `mesclado-automaticamente` (entregue; não conta como em andamento). Ver "Alto risco e merge automático". |
| `detalhe` | texto, opcional | Por exemplo o motivo do bloqueio, "Tentativa 1 de 2" ou "PR final #55". |

### `suaVez`

Só o que depende do dono do projeto, uma linha por item.

| Campo | Tipo | Valor |
| --- | --- | --- |
| `projeto` | texto | `id` do projeto. |
| `acao` | texto | `fazer-merge`, `aprovar-plano`, `destravar-tarefa`, `retomar-feature` (escrito pela vigia de features paradas), `aprovar-execucao` (workflow em `waiting` ou `action_required`), `revisar` (revisor pedido ou item atribuído ao dono) ou `responder-revisao` (PR do dono com mudanças pedidas). |
| `titulo` | texto | Por exemplo "Fazer merge do PR final #44". |
| `detalhe` | texto | Linha secundária. |
| `link` | texto | URL da issue ou do PR. |
| `desde` | texto, opcional | Desde quando o item espera pelo dono, ISO 8601. É a última marcação do dono; sem ela, a última atualização do item. |

### `agentes`

Cada agente ativo, em que está trabalhando e o estado.

| Campo | Tipo | Valor |
| --- | --- | --- |
| `projeto` | texto | `id` do projeto, ou `todos` para o mantenedor diário. |
| `agente` | texto | Nome da ficha: `orquestrador`, `revisor-de-plano`, `implementador`, `revisor`, `juridico`, `seguranca`, `bibliotecario-de-consulta`, `bibliotecario-de-registro` ou `mantenedor-diario`. |
| `alvo` | texto | Em que está trabalhando, por exemplo "feature #41". |
| `estado` | texto | `ativo`, `esperando-voce`, `esperando-ci` ou `parado`. |

### `prs`

PRs abertos.

| Campo | Tipo | Valor |
| --- | --- | --- |
| `projeto` | texto | `id` do projeto. |
| `numero` | número | Número do PR. |
| `titulo` | texto | Título do PR. |
| `link` | texto | URL do PR. |
| `tipo` | texto | `tarefa` ou `final`. |
| `estado` | texto | `em-revisao`, `aprovado`, `aguardando-merge`, `alto-risco` (só PR final; aguardando o merge do dono), `prova-pendente` ou `prova-falhou`. |
| `rodada` | número, opcional | N de "Rodada N de 3", em PR de tarefa. |
| `prova` | texto | Resumo da prova de verificação, por exemplo "Lint e testes ok; compilação não verificada". |

### `issues`

Issues abertas por estado, uma linha por projeto. No escopo de um projeto, só a linha dele.

| Campo | Tipo | Valor |
| --- | --- | --- |
| `projeto` | texto | `id` do projeto. |
| `pronto`, `emAndamento`, `revisao`, `aguardandoMerge`, `bloqueada` | número | Contagem por etiqueta `agente:*`. |

## Alto risco e merge automático

Os dois estados saem só dos marcadores do contrato (seção "Merge automático") no PR final e na issue mãe, nunca da conta que fez o merge: a conta dos agentes pode ser a mesma do dono. Só contam comentários de autor confiável e intactos (`updated_at` igual a `created_at`; sem as datas, conta como editado). Na dúvida, o estado é o conservador: alto risco aguardando o dono, nunca "mesclado automaticamente".

- Uma feature usa o merge automático quando o PR final ou a issue mãe têm, num comentário, ao menos um marcador dele: uma classificação de risco ou um registro do plano (os dois mesmo mal escritos, como em negrito) ou uma linha `Merge automático:`, legível ou não, editado ou não. Sem nenhum, o PR final pronto fica `aguardando-merge`, sem o selo de alto risco; com um só, vale a regra conservadora inteira abaixo. Os vereditos do PR final não contam como marcador.
- `alto-risco`: o PR final aberto, com a prova verde, de uma feature que usa o merge automático, cujo nível é alto. O nível é o mais restritivo entre:
  - a última classificação do PR final (comentário que começa com `Classificação de risco: baixo|médio|alto`, com uma linha `Commit:` igual ao commit atual). Sem classificação, de outro commit, ilegível, ou com alguma classificação editada: alto;
  - o plano: as linhas `Risco:` do corpo da issue mãe (sem nenhuma: alto) e cada comentário `Registro do plano` (um `Risco:` que cita dois níveis vale o mais alto), que precisa ter a primeira linha exatamente `Registro do plano`, uma linha `Risco:`, uma `Jurídico:` e uma `Branch da feature:` igual à branch do PR final (sem as crases em volta, como no gancho). Sem registro, ou com um registro editado ou malformado: alto;
  - os vereditos do PR final ("Revisão do PR final", com "Jurídico — " ou "Segurança — " na frente): no commit atual, o `Risco:` conta, e um `Veredito:` que não seja `APROVADO` vale alto; um veredito editado ou sem `Commit:`, `Risco:` legível e `Veredito:`, de qualquer commit, vale alto. `DONO DECIDE` num comentário do jurídico também vale alto.
  - PR final sem issue mãe: alto.
- `mesclado-automaticamente`: o PR final mesclado com a linha `Merge automático: #<PR> <sha>` (o número dele e o sha inteiro do último commit do PR, o `head`, que o merge travou com `--match-head-commit`; no começo de uma linha) num comentário do PR final e num da issue mãe. Faltou uma das duas, ou o número ou o sha não batem: não é "mesclado automaticamente".

Uma feature `mesclado-automaticamente` sai da lista 7 dias depois do merge do PR final, com a issue mãe aberta ou fechada.

O nível mostrado é informativo; quem decide o merge é o gate, em código. Limites aceitos:

- O painel não lê o DONO DECIDE dos PRs de tarefa nem os sinais de processo (`Tentativa N de 2`, `Rodada 3 de 3`), que o gate conta como alto risco: nesses casos, um PR final pode aparecer sem o selo de alto risco e mesmo assim esperar o dono.
- O painel não distingue a conta dos agentes da do dono: uma linha `Merge automático:` escrita pelo dono, no PR final e na issue mãe, faria um merge manual aparecer como automático.

## De onde vem

- Ao vivo: o painel lê o GitHub (repositórios dos projetos e `knowledge-vault`) com o token do aparelho e monta o documento. Não existe arquivo real, nem repositório de dados.
- Exemplo: `mission-control/exemplo/metricas.json`, publicado junto com o painel e mostrado sem token. Só dados inventados.
