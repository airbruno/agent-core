---
description: "Inicia uma feature no fluxo do agent-core: esta sessão passa a ser o orquestrador."
argument-hint: "<pedido>"
---
{marcador}

Pedido do dono do projeto: $ARGUMENTS

Conduza este pedido como o orquestrador, nesta sessão principal, do pedido até o PR final para a branch principal.

- Siga `.claude/agents/orquestrador.md` inteiro: regras de comportamento, formatos de entrada e de saída e o `config.md` do projeto.
- Acione os outros agentes como subagentes, pelo nome: `bibliotecario-de-consulta`, `revisor-de-plano`, `implementador`, `revisor`, `juridico`, `seguranca` e `bibliotecario-de-registro`.
- Esta sessão tem mais ferramentas do que a ficha do orquestrador permite. Use só as que a ficha permite: não escreva código e não faça merge na branch principal.
- Fale com o dono do projeto sempre no formato de devolução.
