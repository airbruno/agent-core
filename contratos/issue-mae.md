# Contrato: issue mãe (feature)

Fonte: `docs/CONTRATO.md`, seções "Entrada: o trabalho a fazer", "Branch por feature", "Merge automático", "Fichas dos agentes" e "Métricas do workflow". Este arquivo só reorganiza o que está lá; em caso de diferença, vale o `docs/CONTRATO.md`.

Uma issue mãe por feature pedida. O trabalho é organizado em três níveis: issue mãe da feature, sub-issues de tarefa e PR.

## Campos

- **Sua vez:** no topo, só o que depende do dono do projeto, sempre atualizado. É o mesmo bloco "Sua vez" da devolução ao dono do projeto (`contratos/devolucao.md`).
- **Objetivo:** o pedido, nas palavras do dono do projeto.
- **Decisões do pedido:** as perguntas que o orquestrador fez ao dono do projeto antes do plano, cada uma com a resposta; sem perguntas, "Nenhuma: o pedido estava claro."
- **Critério de aceite:** o que define a feature inteira como pronta.
- **Tarefas:** a lista de sub-issues, com a ordem de dependência.
- **Estado atual:** em que pé está o trabalho.

## Retomada

Qualquer orquestrador, em qualquer plataforma, deve conseguir retomar o trabalho lendo apenas a issue mãe.

## O que mais é registrado na issue mãe

- **Entrevista do pedido:** antes do plano, o orquestrador pergunta ao dono, numa rodada só e com no máximo quatro perguntas fechadas, o que o pedido deixa em aberto e muda o plano; cada pergunta traz a opção recomendada. Pedido claro, nenhuma pergunta. As respostas ficam no campo "Decisões do pedido".
- **Plano:** o orquestrador escreve o plano na issue mãe e o envia ao revisor de plano antes de mostrá-lo ao dono do projeto.
- **Tópicos:** o plano declara os tópicos sensíveis que a feature toca na linha `Tópicos: nenhum|<tópicos>` (`financeiro`, `dados-pessoais`, `integridade-de-dados`, `acesso-e-segredos`, `dependencias`, `producao-e-ci`, `efeito-externo`, `juridico-e-regulado` e `governanca-dos-agentes`), com o motivo, e a linha `Jurídico: sim` quando a feature toca o critério do jurídico. Sem a linha `Tópicos:`, a feature fica para o dono (a issue mãe nasce com ela). Vale a união do texto atual e dos registros do plano. Dividir um pedido em várias features para tirar uma parte de um tópico é proibido; o revisor de plano aponta.
- **Branch da feature:** o orquestrador registra a branch da feature na linha `Branch da feature: <nome>`. O gate só trata como PR final o PR com essa head, no mesmo repositório (não de um fork), e a base na principal.
- **Veredito do revisor de plano:** PLANO APROVADO ou AJUSTES NECESSÁRIOS, com a lista de pontos, como comentário na issue mãe.
- **Execuções:** a cada agente acionado, o orquestrador registra uma linha `Execução: <agente>` na issue mãe.
- **Vigia de features paradas:** o mantenedor diário, ao encontrar uma issue mãe em andamento sem atualização há mais de 24 horas, marca o dono do projeto como responsável e escreve "retomar esta feature" no bloco "Sua vez".

## Branch por feature

Cada issue mãe tem a sua branch de feature.

- Os PRs de tarefa têm como destino a branch da feature, não a principal.
- Depois da aprovação do revisor, o PR de tarefa entra na branch da feature sem passar pelo dono do projeto.
- Com todas as tarefas prontas, um único PR leva a feature para a branch principal. O dono do projeto faz esse merge, salvo o merge automático, nas condições da seção "Merge automático" do `docs/CONTRATO.md`.
- Assim, a entrega do projeto (build de distribuição, publicação) dispara uma vez por feature, e não uma vez por tarefa.

## Prova da feature

O resultado de um CI externo no PR final para a branch principal, quando o projeto declara um no `config.md`.

- Se a prova da feature falhar no PR final, o orquestrador abre uma tarefa de correção como sub-issue nova na mesma feature, com o erro no contexto e a linha `Tentativa N de 2`. Na terceira falha, a feature vira bloqueada.
- O orquestrador só pede o merge do PR final, ou faz o merge automático, depois que a prova da feature passar.

## Merge automático

O PR final sem tópico sensível pode entrar na branch principal sem o dono, com todos os gates verdes; com tópico sensível, só com o dono. O texto completo (switch, tópicos, lista fixa, travas e gates) está no `docs/CONTRATO.md`, seção "Merge automático". O que fica registrado:

- **Etiquetas:** etiquetas com `risco`, `segurar` ou `sensivel` no nome (`risco:alto`, `segurar`, `sensível`) na issue mãe ou no PR final seguram o merge automático; a remoção delas só vale feita pela conta do dono.
- **Registro do plano:** o dono aprova o plano no chat; o orquestrador registra na issue mãe, pela conta dos agentes, o comentário `Registro do plano`, com `Branch da feature:`, `Tópicos:` e `Jurídico:`. Imutável: editado, incompleto, de outra branch ou ausente, nada mescla sozinho. A issue mãe fica aberta até o merge.
- **PR final:** traz no corpo a linha `Issue mãe: #<N>`.
- **Merge automático feito:** pelo comando exato `gh pr merge <n> -R <dono>/<repo> --squash --match-head-commit <sha>`, com o repositório do projeto no `-R` e o sha revisado; a linha `Merge automático: #<PR> <sha>`, com os links dos vereditos, na issue mãe e no PR final.
