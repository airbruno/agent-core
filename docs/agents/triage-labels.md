# Etiquetas de triagem

As skills do Matt Pocock falam em cinco papéis canônicos de triagem. Esta tabela liga cada papel à etiqueta usada nas issues de `airbruno/agent-core`.

| Etiqueta em mattpocock/skills | Etiqueta neste repositório | Significado                                   |
| ----------------------------- | -------------------------- | --------------------------------------------- |
| `needs-triage`                | `needs-triage`             | O dono precisa avaliar esta issue             |
| `needs-info`                  | `needs-info`               | Esperando mais informação de quem abriu       |
| `ready-for-agent`             | `ready-for-agent`          | Especificada, pronta para um agente sozinho   |
| `ready-for-human`             | `ready-for-human`          | Precisa de implementação humana               |
| `wontfix`                     | `wontfix`                  | Não será feita                                |

Quando uma skill citar um papel (por exemplo, "apply the AFK-ready triage label"), use a etiqueta correspondente desta tabela.

Estas etiquetas ficam separadas das `agente:*` do fluxo `/feature` (`docs/CONTRATO.md`). Nunca use `agente:pronto` no lugar de `ready-for-agent`: ela aciona o despachante.
