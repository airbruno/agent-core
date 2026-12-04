# agent-core

Repositório central do Contrato Neutro de Agentes: fonte única das fichas, dos contratos e dos adaptadores.

O contrato completo está em [docs/CONTRATO.md](docs/CONTRATO.md) e o plano de implementação em [docs/PLANO.md](docs/PLANO.md).

## Estrutura

| Pasta | Conteúdo |
| --- | --- |
| `docs/` | O `CONTRATO.md` e o `PLANO.md`. |
| `fichas/` | As sete fichas neutras dos agentes e o `ESQUEMA.md`, que define o formato delas. |
| `contratos/` | Os formatos de entrada e de saída: issue mãe, sub-issue, resultado e devolução ao dono do projeto. |
| `adaptadores/claude-code/` | O adaptador do Claude Code: o script gerador, a tabela de tradução e o gancho de bloqueio. |
| `setup/` | A lista de perguntas do setup de um projeto. |

## Fichas

- [Orquestrador](fichas/orquestrador.md)
- [Revisor de plano](fichas/revisor-de-plano.md)
- [Implementador](fichas/implementador.md)
- [Revisor](fichas/revisor.md)
- [Bibliotecário de consulta](fichas/bibliotecario-de-consulta.md)
- [Bibliotecário de registro](fichas/bibliotecario-de-registro.md)
- [Mantenedor diário](fichas/mantenedor-diario.md)

## Estado

Feito: passo 1 do plano (estrutura, fichas e contratos, marcado como `v1`) e passo 2 (script gerador do adaptador do Claude Code). Próximo: passo 3, o template-repository.

## Regras

- Nenhum agente edita estas definições dentro de um projeto. Melhorias viram PR neste repositório.
- Cada projeto declara no `config.md` a versão do agent-core que usa, nunca "a mais recente".
