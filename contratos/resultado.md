# Contrato: resultado de uma tarefa

Fonte: `docs/CONTRATO.md`, seções "Saída: o resultado de uma tarefa", "Verificação em dois níveis" e "Fichas dos agentes". Este arquivo só reorganiza o que está lá; em caso de diferença, vale o `docs/CONTRATO.md`.

## As quatro partes

O implementador devolve quatro partes:

1. **PR vinculado** à sub-issue (`Closes #N`).
2. **Resumo** do que mudou.
3. **Passos de teste.**
4. **Prova de verificação:** o resultado dos comandos de verificação (formatar, lint e testar) e a declaração explícita do que não foi verificado na sessão, por exemplo a compilação. Os comandos ficam no `config.md`.

Sem a prova de verificação ou sem a declaração do que não foi verificado, a revisão não começa. O que ficou de fora da sessão é coberto pela prova da feature.

## Destino do PR

Os PRs de tarefa têm como destino a branch da feature, não a principal.

## Seção "Decisões e aprendizados"

O implementador preenche a seção "Decisões e aprendizados" do PR. O bibliotecário de registro só roda se essa seção estiver preenchida.

## Verificação em dois níveis

- **Prova da tarefa:** o que roda na sessão do agente, com os comandos de verificação do `config.md`.
- **Prova da feature:** o resultado de um CI externo no PR final para a branch principal, quando o projeto declara um no `config.md`.

## Veredito do revisor

O revisor devolve um veredito, APROVADO ou MUDANÇAS NECESSÁRIAS, com a lista de pontos, como comentário no PR.

- Cada veredito começa com a linha `Rodada N de 3`.
- A conferência de um conflito de merge usa outro cabeçalho e não entra na conta.
- Nenhum PR é marcado como pronto sem passar pelo revisor.
- Quando o orquestrador aciona o jurídico ou o de segurança, o veredito deles também vai ao PR ("Jurídico — Rodada N de 3", "Segurança — Rodada N de 3"), e o PR só entra na branch da feature com todos os vereditos acionados aprovados. O jurídico tem um terceiro veredito, DONO DECIDE.
