# agent-core

Repositório central do Contrato Neutro de Agentes: fonte única das fichas, dos contratos e dos adaptadores.

O contrato completo está em [docs/CONTRATO.md](docs/CONTRATO.md) e o plano de implementação em [docs/PLANO.md](docs/PLANO.md).

## Estrutura

| Pasta | Conteúdo |
| --- | --- |
| `docs/` | O `CONTRATO.md` e o `PLANO.md`. |
| `fichas/` | As nove fichas neutras dos agentes e o `ESQUEMA.md`, que define o formato delas. |
| `contratos/` | Os formatos de entrada e de saída: issue mãe, sub-issue, resultado e devolução ao dono do projeto. |
| `adaptadores/claude-code/` | O adaptador do Claude Code: o script gerador, a tabela de tradução e o gancho de bloqueio. |
| `setup/` | A lista de perguntas do setup de um projeto. |
| `mission-control/` | O Mission Control: painel web só de leitura (PWA) que lê o GitHub ao vivo, o esquema do documento e um arquivo de exemplo. Em `sre/`, o Console SRE com o Agente SRE. |

## Fichas

- [Orquestrador](fichas/orquestrador.md)
- [Revisor de plano](fichas/revisor-de-plano.md)
- [Implementador](fichas/implementador.md)
- [Revisor](fichas/revisor.md)
- [Jurídico](fichas/juridico.md)
- [Segurança](fichas/seguranca.md)
- [Bibliotecário de consulta](fichas/bibliotecario-de-consulta.md)
- [Bibliotecário de registro](fichas/bibliotecario-de-registro.md)
- [Mantenedor diário](fichas/mantenedor-diario.md)

## Estado

Feito: passos 1 a 5 do plano (estrutura, gerador, template, repositório de teste e Logbook) e o painel do passo 6a. Passo 6b: métricas calculadas ao vivo pelo próprio painel, sem repositório de dados.

## Mission Control

Painel em `mission-control/`, publicado pelo GitHub Pages em https://airbruno.github.io/agent-core/ (quando o Pages estiver ativo, com a fonte "GitHub Actions"). Sem token, mostra os dados de exemplo. Para ver os dados ao vivo, abra as configurações do painel e cole um token fine-grained só de leitura (Issues, Pull requests, Actions e Metadata: read; Checks, se o GitHub oferecer; Contents só para o painel ler o `config.md`, dispensável quando os repositórios são listados nas configurações), com acesso aos repositórios dos projetos e ao `knowledge-vault`, e validade curta. O armazenamento do navegador vale para a origem inteira: não publique outros sites no Pages da mesma conta, ou dê ao painel um domínio próprio. O token fica só no aparelho. A seção "Agentes agora" mostra o que cada sessão de agentes faz neste instante (subagentes rodando com o cronômetro, linha do tempo, ferramenta atual, pedidos de permissão), lida a cada 10 segundos do canal ao vivo, que o projeto liga com `ao-vivo: sim` no `config.md` (contrato, seção "Canal ao vivo"). O painel consulta o GitHub a cada 15, 30 (padrão) ou 60 segundos enquanto a aba está visível, usa ETag para não gastar o limite da API e calcula tudo no aparelho. Não existe repositório de dados nem script diário. No iPhone, abra no Safari e use Compartilhar › Adicionar à Tela de Início; cole o token dentro do app instalado, que tem armazenamento próprio.

Console SRE: uma segunda versão do painel em https://airbruno.github.io/agent-core/sre/ (pasta `mission-control/sre/`), no formato do painel do workshop "Ship your first managed agent" da Anthropic: páginas abertas, incidentes resolvidos com o MTTR, métricas com os merges marcados, eventos, merges com diff, memória e um Agente SRE ao lado, que investiga as páginas com investigadores em paralelo e escreve o relatório pós-incidente. Usa os mesmos dados e o mesmo token do painel clássico, que continua em `/` para comparação. O agente precisa de uma chave da API da Anthropic, colada nas configurações do console; ela fica só no aparelho e vai só para api.anthropic.com. Use uma chave de um workspace com limite de gasto.

Rodar localmente: `python3 -m http.server 8765 -d mission-control` e abrir http://localhost:8765/ (clássico) ou http://localhost:8765/sre/ (console).

## Regras

- Nenhum agente edita estas definições dentro de um projeto. Melhorias viram PR neste repositório.
- Cada projeto declara no `config.md` a versão do agent-core que usa, nunca "a mais recente".
- Merge automático do PR final: só com risco baixo ou médio, com o switch do nível ligado no `config.md` do projeto (`auto-merge-baixo`, `auto-merge-medio`, desligados por padrão) e todos os gates verdes; alto risco só com o dono. As regras estão no contrato, seção "Merge automático". Todo PR neste repositório é de alto risco: só o dono mescla. Enquanto os agentes publicarem com a conta do dono, não há merge automático; com uma conta só para todos os agentes, a autoria de um veredito entre eles não é verificável.
