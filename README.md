# agent-core

> **Congelado em 14 de dezembro de 2026, na versão `v10`.** O agent-core não recebe mais funcionalidades. Os projetos deixaram de usá-lo e passaram ao fluxo das skills do Matt Pocock (`mattpocock/skills`). Só entram correções de segurança, sempre por PR que o dono mescla. Os workflows que este repositório rodava em si mesmo (despachante, agente e aviso) foram retirados; as fontes continuam em `adaptadores/`. Para reativar, ver "Congelamento" no `docs/CONTRATO.md`.

Repositório central do Contrato Neutro de Agentes: fonte única das fichas, dos contratos e dos adaptadores.

O contrato completo está em [docs/CONTRATO.md](docs/CONTRATO.md) e o plano de implementação em [docs/PLANO.md](docs/PLANO.md).

## Estrutura

| Pasta | Conteúdo |
| --- | --- |
| `docs/` | O `CONTRATO.md`, o `PLANO.md` e o `MANAGED-AGENTS.md` (avaliação do Claude Managed Agents como hub; só o despachante foi adotado). Em `docs/agents/`, a configuração das skills do Matt Pocock (plugin em `.claude/settings.json`) para este repositório. |
| `fichas/` | As nove fichas neutras dos agentes e o `ESQUEMA.md`, que define o formato delas. |
| `contratos/` | Os formatos de entrada e de saída: issue mãe, sub-issue, resultado e devolução ao dono do projeto. |
| `adaptadores/claude-code/` | O adaptador do Claude Code: o script gerador, a tabela de tradução, o gancho de bloqueio, o validador de veredito, o `/diagnostico` e o script da consolidação semanal. |
| `adaptadores/managed-agents/` | O despachante: o agente e o ambiente do Managed Agents (para o `ant apply`), o executor e a tabela fixa que o GitHub Actions roda, e os dois workflows que o gerador copia para o projeto. |
| `adaptadores/avisos/` | O aviso ao dono: o workflow e o script que, com `aviso-dono: sim`, marcam o dono como responsável no GitHub e mandam a mensagem no Telegram quando o trabalho passa a depender dele. |
| `avaliacoes/` | A suíte de sondagem das fichas: situações fictícias com checagens por código, para medir cada ficha, comparar modelos e esforço e testar variantes dos prompts. |
| `setup/` | A lista de perguntas do setup de um projeto. |
| `mission-control/` | O Mission Control: o Console SRE (React, TypeScript e Tailwind, em `app/`), painel web só de leitura (PWA) que lê o GitHub ao vivo, com o Agente SRE (`sre/src/`), a lógica de coleta e cálculo (`src/`), o esquema do documento e um arquivo de exemplo. |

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

Painel em `mission-control/`, publicado pelo GitHub Pages em https://airbruno.github.io/agent-core/ (quando o Pages estiver ativo, com a fonte "GitHub Actions"). Sem token, mostra os dados de exemplo. Para ver os dados ao vivo, abra as configurações do painel e cole um token fine-grained só de leitura (Issues, Pull requests, Actions e Metadata: read; Checks, se o GitHub oferecer; Contents só para o painel ler o `config.md`, dispensável quando os repositórios são listados nas configurações), com acesso aos repositórios dos projetos e ao `knowledge-vault`, e validade curta. O armazenamento do navegador vale para a origem inteira: não publique outros sites no Pages da mesma conta, ou dê ao painel um domínio próprio. O token fica só no aparelho. A seção "Agentes agora" mostra o que cada sessão de agentes faz neste instante (subagentes rodando com o cronômetro, linha do tempo, ferramenta atual, pedidos de permissão), lida a cada 10 segundos do canal ao vivo, que o projeto liga com `ao-vivo: sim` no `config.md` (contrato, seção "Canal ao vivo"). O painel consulta o GitHub a cada 15, 30 (padrão) ou 60 segundos enquanto a aba está visível, usa ETag para não gastar o limite da API e calcula tudo no aparelho. As respostas, com os ETags, ficam guardadas no aparelho (IndexedDB) por até 7 dias, para o app reabrir sem baixar tudo de novo; em conexão lenta, a opção experimental "Primeira leitura pela API GraphQL" acelera a primeira leitura no aparelho. Não existe repositório de dados nem script diário. No iPhone, abra no Safari e use Compartilhar › Adicionar à Tela de Início; cole o token dentro do app instalado, que tem armazenamento próprio.

A tela é o Console SRE, no formato do painel do workshop "Ship your first managed agent" da Anthropic: páginas abertas, incidentes resolvidos com o MTTR, métricas com os merges marcados, eventos, merges com diff, memória e um Agente SRE ao lado, que investiga as páginas com investigadores em paralelo e escreve o relatório pós-incidente. Os projetos são lidos em paralelo: cada bloco da tela fica em carregamento até o dado dele chegar, e os de um projeto aparecem assim que ele chega. O painel clássico foi descontinuado; o endereço antigo `/sre/` leva para a raiz. O agente precisa de uma chave da API da Anthropic, colada nas configurações; ela fica só no aparelho e vai só para api.anthropic.com. Use uma chave de um workspace com limite de gasto. O comandante pode ser o Opus 5.5 (padrão), o Sonnet 5.5, o Haiku 5.5 ou o Sonnet 5.5 com o Opus 5.5 como conselheiro (a ferramenta `advisor`, em beta): a escolha está nas configurações, e o console mostra "consultou o conselheiro" na linha do tempo. Para medir se o conselheiro rende o que o Opus rende, e mais que o Sonnet sozinho, rode `ANTHROPIC_API_KEY=... node mission-control/sre/checar.mjs` (use `--modo`, `--repeticoes`, `--orcamento` e `--seco`); ele gasta dinheiro de verdade.

Feito em React, TypeScript e Tailwind CSS, com build pelo Vite (Node 20.19 ou mais novo). Rodar localmente: `cd mission-control && npm ci && npm run dev`. Testes da lógica: `npm test`; checagem de tipos e build: `npm run build`.

## Avaliação das fichas

A suíte em `avaliacoes/` roda cada ficha, no arquivo que o adaptador gera, contra situações fictícias e confere por código o que ela fez (contrato, seção "Avaliação das fichas"). Sem chave e sem custo:

```bash
python3 avaliacoes/rodar.py --listar
python3 avaliacoes/rodar.py --simular
python3 avaliacoes/rodar.py --seco
```

Com uma chave da API (gasta dinheiro; o `--seco` mostra uma estimativa): `ANTHROPIC_API_KEY=... python3 avaliacoes/rodar.py --repeticoes 3 --orcamento 40`. Detalhes em [avaliacoes/README.md](avaliacoes/README.md).

## Regras

- Nenhum agente edita estas definições dentro de um projeto. Melhorias viram PR neste repositório.
- Cada projeto declara no `config.md` a versão do agent-core que usa, nunca "a mais recente".
- Merge automático do PR final: só sem tópico sensível (lista fixa no contrato, com `financeiro` entre eles), com `auto-merge: texto` ou `auto-merge: sim` no `config.md` do projeto (desligado por padrão) e todos os gates verdes; com tópico sensível, só o dono. As regras estão no contrato, seção "Merge automático". Todo PR neste repositório toca o tópico `governanca-dos-agentes`: só o dono mescla. Enquanto os agentes publicarem com a conta do dono, não há merge automático; com uma conta só para todos os agentes, a autoria de um veredito entre eles não é verificável.
