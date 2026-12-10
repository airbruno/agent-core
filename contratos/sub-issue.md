# Contrato: sub-issue (tarefa)

Fonte: `docs/CONTRATO.md`, seções "Sub-issue (tarefa)", "Regras de divisão", "Etiquetas de estado" e "Métricas do workflow". Este arquivo só reorganiza o que está lá; em caso de diferença, vale o `docs/CONTRATO.md`.

Uma tarefa = uma issue = uma branch = um PR.

## Campos

- **Título claro.**
- **Contexto.**
- **Critério de pronto.**
- **Arquivos que provavelmente serão tocados.**
- **Dependências:** "Depende de #N".
- **Issue mãe:** a linha `Issue mãe: #N`.
- **Branch da feature:** a linha `Branch da feature: <nome>`, a branch em que o PR da tarefa entra.

## Regras de divisão

- Dividir por área de código, sem sobreposição.
- Tarefas que tocam os mesmos arquivos não rodam em paralelo.
- Tarefas com dependência rodam em sequência.
- Tarefas independentes podem ir para vários implementadores em paralelo.

## Etiquetas de estado

- `agente:pronto`
- `agente:em-andamento`
- `agente:revisao`
- `agente:aguardando-merge`
- `agente:bloqueada`

Toda mudança de estado passa por etiqueta no GitHub, mesmo com o orquestrador vivo.

Transições que o contrato descreve:

- Ao acionar o implementador, o orquestrador aplica `agente:em-andamento`.
- Ao abrir o PR, o implementador atualiza a etiqueta da issue para `agente:revisao`.
- Se o PR for aprovado, o revisor troca a etiqueta para `agente:aguardando-merge`.
- Se travar, o implementador marca a issue como `agente:bloqueada`.
- Sem aprovação depois da terceira rodada, o revisor (ou o jurídico, ou o de segurança, que contam as próprias rodadas) marca a issue como `agente:bloqueada` e comenta nela com a linha `Motivo: 5`.

## Comentário de bloqueio

O comentário de bloqueio traz uma linha `Motivo:` com um valor da lista fechada:

1. Teste ou lint falhando sem solução.
2. Tarefa maior do que o previsto.
3. Requisito ambíguo.
4. Conflito que afeta outra tarefa.
5. Limite de rodadas do revisor.
6. Limite de tentativas de correção.

## Tarefa de correção

Quando a prova da feature falha no PR final, a tarefa de correção é uma sub-issue nova na mesma feature, com o erro no contexto e a linha `Tentativa N de 2`.
