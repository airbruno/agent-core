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
| `mission-control/` | O Mission Control: painel web só de leitura (PWA), o esquema do `metricas.json` e um arquivo de exemplo. |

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

Mission Control: o painel (passo 6a do plano) lê dados de exemplo. Falta o script de métricas (passo 6b), que gera o `metricas.json` real.

## Mission Control

Painel em `mission-control/`, publicado pelo GitHub Pages em https://airbruno.github.io/agent-core/ (quando o Pages estiver ativo, com a fonte "GitHub Actions"). Sem token, mostra os dados de exemplo. Para ver os dados reais, abra as configurações do painel e cole um token fine-grained só de leitura (Contents: read) restrito ao repositório privado de dados, com validade curta. O token fica só no aparelho. No iPhone, abra no Safari e use Compartilhar › Adicionar à Tela de Início; cole o token dentro do app instalado, que tem armazenamento próprio.

Rodar localmente: `python3 -m http.server 8765 -d mission-control` e abrir http://localhost:8765/.

## Regras

- Nenhum agente edita estas definições dentro de um projeto. Melhorias viram PR neste repositório.
- Cada projeto declara no `config.md` a versão do agent-core que usa, nunca "a mais recente".
