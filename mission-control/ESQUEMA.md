# Esquema do documento do painel (`metricas.json`)

O Mission Control monta este documento em memória, a cada leitura ao vivo do GitHub (`src/calcular.mjs`); o arquivo de exemplo tem o mesmo formato. A tela só desenha o documento: o escopo `geral` já vem somado. Fonte das regras: `docs/CONTRATO.md`, seções "Métricas do workflow" e "Mission Control". Este arquivo não cria regra; em caso de diferença, vale o contrato.

Versão do esquema: `2`. Um arquivo com outro valor em `esquema` é recusado pelo painel (a versão 1 não é mais lida).

## Raiz

| Campo | Tipo | Valor |
| --- | --- | --- |
| `esquema` | número | Sempre `2` nesta versão. |
| `geradoEm` | texto | Data e hora do cálculo, a cada leitura do GitHub, ISO 8601 com fuso (`2026-12-04T10:00:00Z`). |
| `periodo` | objeto | `{"inicio": "AAAA-MM-DD", "fim": "AAAA-MM-DD", "dias": 7, "anterior": {"inicio": "AAAA-MM-DD", "fim": "AAAA-MM-DD"}}`: a janela do resumo e a janela anterior, usada na tendência. `dias` (opcional; sem ele, 7) é o tamanho da janela: 7 ou 30. |
| `exemplo` | booleano, opcional | `true` só no arquivo de exemplo; o painel mostra o selo "Dados de exemplo". |
| `projetos` | lista | `[{"id": "logbook", "nome": "logbook", "versao": "v6"}]`, na ordem dos botões. `versao` (opcional) é o `versao-agent-core` do `config.md`, mostrado na comparação entre projetos. `id` em minúsculas e kebab-case (`^[a-z0-9]+(-[a-z0-9]+)*$`); `geral` é reservado. |
| `escopos` | objeto | Uma chave `geral` e uma chave por `id` de projeto, cada uma com um escopo. |

## Escopo

Os campos são obrigatórios, menos `incidentes`, `atencao` e `batimentos`, acrescentados depois: um documento sem eles continua válido. Lista vazia é válida.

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
| `desde` | texto, opcional | Desde quando está quebrado, ISO 8601: a criação da tarefa de correção, o primeiro `Motivo:` do bloqueio ou a última atualização da feature parada. |

### `incidentes` (opcional)

O que quebrou e já foi resolvido na janela: tarefa que bloqueou e foi fechada, ou tarefa de correção fechada. Mesmos campos de `quebrou` (`tipo` só `tarefa-bloqueada` ou `prova-falhou`), sem `motivo`, `tentativa` e `desde`, mais `inicio` e `fim` (ISO 8601). O painel mostra a duração.

### `atencao` (opcional)

Sinais de travamento que o painel deduz sozinho, sem depender da vigia. Não são "o que quebrou".

| Campo | Tipo | Valor |
| --- | --- | --- |
| `tipo` | texto | `sem-atividade` (feature em andamento, sem esperar o dono, sem atualização na issue mãe, nas tarefas e nos PRs dela há mais de 24 horas), `revisao-sem-veredito` (PR de tarefa aberto há mais de 6 horas sem nenhum "Rodada N de 3") ou `ci-demorado` (execução do Actions em curso há mais que o p90 das concluídas, com piso de 30 minutos). |
| `projeto`, `titulo`, `detalhe`, `link` | texto | Como em `quebrou`. |
| `desde` | texto, opcional | Desde quando, ISO 8601. |

### `metricas`

Sete grupos: `vazao`, `funil`, `dependencia`, `retrabalho`, `confiabilidade`, `saude`, `conhecimento`. Cada grupo é uma lista de métricas; o `id` vem da tabela abaixo, uma métrica do contrato por linha. O painel ignora um `id` que não conhece e mostra "sem dados" para um `id` da tabela que não veio (`skills-criadas` e `skills-promovidas`, ainda sem fonte, somem enquanto vierem sem dados). As definições estão no `docs/CONTRATO.md`.

Cada métrica:

| Campo | Tipo | Valor |
| --- | --- | --- |
| `id` | texto | Da tabela abaixo. |
| `valor` | número ou `null` | `null` = sem dados. Nas métricas de tempo é a mediana. A unidade é a da tabela. |
| `p90` | número ou `null`, opcional | Percentil 90, só nas métricas de tempo; mesma unidade de `valor`. |
| `anterior` | número ou `null`, opcional | O `valor` dos 7 dias anteriores. Ausente nas métricas de estado de agora. |
| `serie` | lista de números ou `null`, opcional | O valor de cada trecho da janela, do mais antigo ao mais novo: 7 dias na janela de 7; 10 trechos de 3 dias na de 30. Ausente nas métricas de estado de agora. |
| `serieP90` | lista de números ou `null`, opcional | O `p90` de cada trecho da janela, nos mesmos trechos de `serie` (que nas métricas de tempo é o p50). Só nas métricas de tempo com `p90`; `null` no trecho sem dados. |
| `n` | número, opcional | Tamanho da amostra: quantos itens entraram na conta. Com `n` abaixo de 5, o painel mostra a variação sem cor e avisa "amostra pequena". |
| `itens` | lista, opcional | `[{"rotulo": "…", "link": "…"}]`, no máximo 20: os itens que compõem o número (PRs, issues, execuções), para o detalhamento. |
| `nota` | texto, opcional | Linha de apoio do cartão. |
| `detalhe` | lista, opcional | `[{"rotulo": "…", "valor": número}]`, para as métricas com detalhamento. |

| Grupo | `id` | Unidade de `valor` | `detalhe` | Tendência |
| --- | --- | --- | --- | --- |
| vazao | `prs-tarefa-por-dia` | PRs por dia | — | sim |
| vazao | `features-por-semana` | features | — | sim |
| vazao | `ciclo-tarefa` | horas (p50; `p90`) | — | sim |
| vazao | `ciclo-feature` | horas (p50; `p90`) | — | sim |
| funil | `etapa-plano` | horas (p50; `p90`) | — | sim |
| funil | `etapa-implementacao` | horas (p50; `p90`) | — | sim |
| funil | `etapa-revisao` | horas (p50; `p90`) | — | sim |
| funil | `etapa-prova` | horas (p50; `p90`) | — | sim |
| funil | `etapa-merge` | horas (p50; `p90`) | — | sim |
| dependencia | `autonomia` | fração de 0 a 1 | — | não |
| dependencia | `intervencoes-nao-previstas` | marcações por feature | — | não |
| dependencia | `parcela-espera-dono` | fração de 0 a 1 | — | sim |
| dependencia | `espera-pelo-dono` | horas (p50; `p90`) | — | sim |
| dependencia | `chamadas-por-feature` | marcações por feature | — | não |
| dependencia | `merge-automatico` | fração de 0 a 1 | por tópico sensível: `rotulo` = `nenhum` (PR final sem tópico) ou o nome de cada tópico que o PR final toca (um PR final com dois tópicos conta uma vez em cada); `ilegivel` quando um marcador não se lê | sim |
| dependencia | `fila-sua-vez` | itens | por ação: `rotulo` = a `acao` de "Sua vez" | não |
| dependencia | `item-mais-antigo` | horas | — | não |
| retrabalho | `rodadas-por-pr` | rodadas | — | sim |
| retrabalho | `aprovados-de-primeira` | fração de 0 a 1 | por projeto: `rotulo` = `id` do projeto, `valor` = fração | sim |
| retrabalho | `tempo-em-retrabalho` | horas (p50; `p90`) | — | sim |
| retrabalho | `rodadas-extras` | vereditos | por agente: `rotulo` = `revisor`, `juridico` ou `seguranca` | sim |
| retrabalho | `taxa-de-correcao` | fração de 0 a 1 | — | não |
| retrabalho | `features-com-retrabalho` | fração de 0 a 1 | — | não |
| retrabalho | `ajustes-revisor-de-plano` | ajustes | — | sim |
| retrabalho | `reexecucoes-de-ci` | execuções | — | sim |
| retrabalho | `nao-verificados-por-pr` | itens por PR | — | sim |
| confiabilidade | `taxa-falha-de-mudanca` | fração de 0 a 1 | — | sim |
| confiabilidade | `tempo-de-recuperacao` | horas (p50; `p90`) | — | sim |
| confiabilidade | `tarefas-bloqueadas` | fração de 0 a 1 | por motivo: `rotulo` = número do motivo (1 a 6) em texto | não |
| confiabilidade | `bloqueios-no-periodo` | comentários | por motivo: `rotulo` = número do motivo (1 a 6) em texto | sim |
| confiabilidade | `execucoes-ci-com-falha` | falhas | por projeto: `rotulo` = `id` do projeto | sim |
| confiabilidade | `taxa-falha-ci` | fração de 0 a 1 | — | sim |
| confiabilidade | `prs-com-falha-de-ci` | PRs | — | sim |
| confiabilidade | `ci-externo-por-feature` | checks por PR final | — | não |
| saude | `features-paradas` | features | — | não |
| saude | `execucoes-por-feature` | execuções | — | não |
| saude | `execucoes-por-projeto` | execuções | por projeto: `rotulo` = `id` do projeto | não |
| saude | `execucoes-por-feature-entregue` | execuções | — | sim |
| saude | `execucoes-por-tarefa` | execuções | — | sim |
| saude | `ci-por-pr` | horas | — | sim |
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
| `estado` | texto | `em-andamento`, `aguardando-plano`, `aguardando-merge`, `topico-sensivel` (aguardando o merge do dono, com o PR final com tópico sensível), `bloqueada`, `prova-falhou` ou `mesclado-automaticamente` (entregue; não conta como em andamento). Ver "Tópico sensível e merge automático". |
| `detalhe` | texto, opcional | Por exemplo o motivo do bloqueio, "Tentativa 1 de 2" ou "PR final #55". |
| `atividade` | texto, opcional | Última atualização da issue mãe, das tarefas ou dos PRs da feature, ISO 8601. |
| `previsao` | objeto, opcional | `{"p50": horas, "p90": horas}`: tarefas que faltam vezes o tempo de ciclo da tarefa do projeto (mediana e p90), como se andassem uma por vez. Só com tarefas faltando e com o ciclo medido. |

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
| `agente` | texto | Nome da ficha: `orquestrador`, `revisor-de-plano`, `implementador`, `revisor`, `juridico`, `seguranca`, `bibliotecario-de-consulta`, `bibliotecario-de-registro` ou `mantenedor-diario`; ou o nome, em kebab-case, de um agente próprio do projeto (um arquivo em `.claude/agents/` que não é ficha, como o `regulatorio` do Logbook). |
| `alvo` | texto | Em que está trabalhando, por exemplo "feature #41". |
| `estado` | texto | `ativo`, `esperando-voce`, `esperando-ci`, `parado` ou `inativo` (seria `ativo`, mas o alvo não tem atividade há mais de 6 horas). |
| `atividade` | texto, opcional | Última atualização do alvo (a feature, a tarefa ou o PR), ISO 8601. |

### `batimentos` (opcional)

A última execução de cada agente, pelas linhas "Execução:" das issues mães lidas (corpo e comentários). Cada agente citado conta uma vez por trecho: "Execução: revisor, regulatorio e juridico (#429)" são três execuções. Vários trechos "Execução:" na mesma linha contam separados; o que está entre parênteses e o que vem depois de um travessão ou de um ponto é comentário. Só valem nomes de ficha e os agentes próprios do projeto (`.claude/agents/*.md` no repositório, quando a plataforma é `claude-code`). As fichas vêm primeiro, na ordem do contrato; os agentes próprios depois, em ordem alfabética.

| Campo | Tipo | Valor |
| --- | --- | --- |
| `agente` | texto | Nome da ficha ou do agente próprio do projeto (ver `agentes`). |
| `execucoes` | número | Quantas vezes o agente aparece nos trechos "Execução:". |
| `ultima` | texto ou `null` | A execução mais nova, ISO 8601: a data do comentário; para uma linha no corpo da issue mãe, que não guarda horário por linha, a última atualização da mãe. |
| `aproximada` | `true`, opcional | `ultima` veio do corpo da issue mãe: é a última edição dela, não a hora exata da execução. |
| `issue` | número, opcional | A issue mãe da execução mais nova. |
| `projeto` | texto, opcional | Só no escopo `geral`: o projeto dessa issue mãe. |

### `prs`

PRs abertos.

| Campo | Tipo | Valor |
| --- | --- | --- |
| `projeto` | texto | `id` do projeto. |
| `numero` | número | Número do PR. |
| `titulo` | texto | Título do PR. |
| `link` | texto | URL do PR. |
| `tipo` | texto | `tarefa` ou `final`. |
| `estado` | texto | `em-revisao`, `aprovado`, `aguardando-merge`, `topico-sensivel` (só PR final; aguardando o merge do dono), `prova-pendente` ou `prova-falhou`. |
| `rodada` | número, opcional | N de "Rodada N de 3", em PR de tarefa. |
| `prova` | texto | Resumo da prova de verificação, por exemplo "Lint e testes ok; compilação não verificada". |
| `aberto`, `atividade` | texto, opcional | Quando o PR foi aberto e a última atualização dele, ISO 8601. |

### `issues`

Issues abertas por estado, uma linha por projeto. No escopo de um projeto, só a linha dele.

| Campo | Tipo | Valor |
| --- | --- | --- |
| `projeto` | texto | `id` do projeto. |
| `pronto`, `emAndamento`, `revisao`, `aguardandoMerge`, `bloqueada` | número | Contagem por etiqueta `agente:*`. |
| `paradaHa` | objeto, opcional | Por estado com issues, as horas desde a última atualização da issue mais parada: `{"emAndamento": 9}`. |

## Tópico sensível e merge automático

Os dois estados saem só dos marcadores do contrato (seção "Merge automático") no PR final e na issue mãe, nunca da conta que fez o merge: a conta dos agentes pode ser a mesma do dono. Só contam comentários de autor confiável e intactos (`updated_at` igual a `created_at`; sem as datas, conta como editado). Na dúvida, o estado é o conservador: tópico sensível aguardando o dono, nunca "mesclado automaticamente".

- Uma feature usa o merge automático quando o PR final ou a issue mãe têm, num comentário, ao menos um marcador dele: uma classificação de tópicos ou um registro do plano (os dois mesmo mal escritos, como em negrito) ou uma linha `Merge automático:`, legível ou não, editado ou não. Sem nenhum, o PR final pronto fica `aguardando-merge`, sem o selo de tópico sensível; com um só, vale a regra conservadora inteira abaixo. Os vereditos do PR final não contam como marcador.
- `topico-sensivel`: o PR final aberto, com a prova verde, de uma feature que usa o merge automático, que toca algum tópico sensível ou tem algum marcador que não se lê. Os tópicos são a união de:
  - a última classificação do PR final (comentário que começa com `Classificação de tópicos: nenhum|<tópicos>`, com uma linha `Commit:` igual ao commit atual). Sem classificação, de outro commit, ilegível, ou com alguma classificação editada: sensível;
  - o plano: as linhas `Tópicos:` do corpo da issue mãe (sem nenhuma: sensível) e cada comentário `Registro do plano`, que precisa ter a primeira linha exatamente `Registro do plano`, uma linha `Tópicos:`, uma `Jurídico:` e uma `Branch da feature:` igual à branch do PR final (sem as crases em volta, como no gancho). Sem registro, ou com um registro editado ou malformado: sensível;
  - os vereditos do PR final ("Revisão do PR final", com "Jurídico — " ou "Segurança — " na frente): no commit atual, os `Tópicos:` contam, e um `Veredito:` que não seja `APROVADO` é sensível; um veredito editado ou sem `Commit:`, `Tópicos:` legível e `Veredito:`, de qualquer commit, é sensível. `DONO DECIDE` num comentário do jurídico conta como o tópico `juridico-e-regulado`;
  - PR final sem issue mãe: sensível.
  - A leitura de um valor de `Tópicos:` é a do gate: `nenhum` não dá tópico (a menos que o texto cite um da lista); fora isso, a primeira palavra de cada item separado por vírgula é um tópico, da lista fixa ou qualquer outro nome (todo nome conta como sensível), mais os da lista citados em qualquer ponto. Vazio ou sem nome: ilegível. A lista fixa: `financeiro`, `dados-pessoais`, `integridade-de-dados`, `acesso-e-segredos`, `dependencias`, `producao-e-ci`, `efeito-externo`, `juridico-e-regulado`, `governanca-dos-agentes`. No painel, o item "Sua vez" do PR final cita os tópicos, quando se leem.
- `mesclado-automaticamente`: o PR final mesclado com a linha `Merge automático: #<PR> <sha>` (o número dele e o sha inteiro do último commit do PR, o `head`, que o merge travou com `--match-head-commit`; no começo de uma linha) num comentário do PR final e num da issue mãe. Faltou uma das duas, ou o número ou o sha não batem: não é "mesclado automaticamente".

Uma feature `mesclado-automaticamente` sai da lista 7 dias depois do merge do PR final, com a issue mãe aberta ou fechada.

Os tópicos mostrados são informativos; quem decide o merge é o gate, em código. Limites aceitos:

- O painel não lê o DONO DECIDE dos PRs de tarefa nem os sinais de processo (`Tentativa N de 2`, `Rodada 3 de 3`), que o gate conta como trava: nesses casos, um PR final pode aparecer sem o selo de tópico sensível e mesmo assim esperar o dono.
- O painel não distingue a conta dos agentes da do dono: uma linha `Merge automático:` escrita pelo dono, no PR final e na issue mãe, faria um merge manual aparecer como automático.

## Só de apresentação

Calculados no aparelho a partir do documento, sem campo próprio nele:

- **Metas (SLO).** Uma meta por métrica, na unidade da tabela (fração ou horas); o lado sai da direção da métrica (no mínimo, quando maior é melhor; no máximo, quando menor é melhor). Padrão: autonomia 80%, espera por você 8 h, item mais antigo na fila 24 h, lead time da feature 72 h, aprovados de primeira 70%, taxa de falha de mudança 15%, tempo de recuperação 12 h, tarefas bloqueadas 10%, taxa de falha do CI 10%, features paradas 0. O dono troca nas configurações do aparelho (`id = valor`, uma por linha). Situação: dentro; perto do limite (até 10% abaixo de uma meta mínima ou 25% acima de uma máxima); fora. Nas frações, o painel mostra quanto do orçamento de erro foi usado (o que a meta permite errar).
- **Funil.** A mediana de cada etapa sobre a soma delas; a mais longa é o gargalo.
- **Projetos lado a lado.** No escopo geral, uma linha por projeto com a versão do agent-core e os indicadores principais.
- **Histórico.** Um resumo por dia (issues abertas por estado e os indicadores do resumo, só números), guardado no aparelho por até 90 dias. Os indicadores só entram com a janela de 7 dias.
- **Exportação.** O escopo em Markdown ou o documento em JSON.

## De onde vem

- Ao vivo: o painel lê o GitHub (repositórios dos projetos e `knowledge-vault`) com o token do aparelho e monta o documento. Não existe arquivo real, nem repositório de dados.
- Exemplo: `mission-control/exemplo/metricas.json`, publicado junto com o painel e mostrado sem token. Só dados inventados.

## Canal ao vivo (fora do documento)

A seção "Agentes agora" não vem deste documento: o painel lê, a cada 10 segundos, os comentários da issue `agent-core:ao-vivo` de cada projeto, no formato do `docs/CONTRATO.md`, seção "Canal ao vivo", e os valida campo a campo em `src/aovivo.mjs` (sessão fora do formato é ignorada; campo fora do formato vira vazio). A situação mostrada é o `estado` publicado, mais `sem-sinal`, deduzida pelo painel quando uma sessão "rodando" não publica há mais de 10 minutos; a sessão sem sinal não aparece nos cartões, só como aviso no log de eventos. O que vem do canal não entra nas métricas, no histórico nem na última leitura guardada no aparelho.
