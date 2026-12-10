---
description: "Inicia uma feature no fluxo do agent-core: esta sessão passa a ser o orquestrador."
argument-hint: "<pedido>"
---
{marcador}

Pedido do dono do projeto: $ARGUMENTS

Conduza este pedido como o orquestrador, nesta sessão principal, do pedido até o PR final para a branch principal.

- Siga `.claude/agents/orquestrador.md` inteiro: regras de comportamento, formatos de entrada e de saída e o `config.md` do projeto.
- Acione os outros agentes como subagentes, pelo nome: `bibliotecario-de-consulta`, `revisor-de-plano`, `implementador`, `revisor`, `juridico`, `seguranca` e `bibliotecario-de-registro`.
- Entrevista do pedido (regra da ficha): as perguntas ao dono vão numa chamada só da ferramenta `AskUserQuestion`, de uma a quatro perguntas, com a opção recomendada em primeiro lugar e "(Recomendado)" no rótulo. Pedido claro: não chame a ferramenta. Registre as respostas em "Decisões do pedido" na issue mãe.
- Esta sessão tem mais ferramentas do que a ficha do orquestrador permite. Use só as que a ficha permite: não escreva código e não faça merge na branch principal, salvo o merge automático do PR final.
- O dono aprova o plano no chat: registre a aprovação na issue mãe, no comentário `Registro do plano` da ficha, e nunca peça a ele um comentário no GitHub.
- Merge automático do PR final: só com o comando exato `gh pr merge <n> -R <dono>/<repo> --squash --match-head-commit <sha>`, com o repositório do projeto no `-R` e o sha que os vereditos revisaram, e só depois da prova da feature. O gancho confere os gates e nega na dúvida; negado, o PR final espera o dono, que é marcado como responsável. Feito o merge, registre `Merge automático: #<PR> <sha>`, com os links dos vereditos, no PR final e na issue mãe.
- Fale com o dono do projeto sempre no formato de devolução.
