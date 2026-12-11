# agent-core

Finalidade, estrutura e estado atual: ver [README.md](README.md).

- A fonte da verdade é o `docs/CONTRATO.md`. As fichas e os contratos não inventam campos nem regras; onde o contrato estiver em aberto, perguntar ao dono do projeto.
- O formato das fichas está em `fichas/ESQUEMA.md`. Os verbos e os alvos de permissão são listas fechadas; para acrescentar um, mudar primeiro o esquema.
- Mudou uma regra em uma ficha ou em um contrato: mudar também o `docs/CONTRATO.md`, no mesmo PR.
- Toda mudança entra por PR. Só o dono do projeto faz o merge na branch principal.
- O gerador do adaptador do Claude Code é Python 3 só com a biblioteca padrão, sem instalação. Os scripts copiados rodam no `python3` da máquina do dono: nada que exija Python mais novo que o 3.11 (o CI testa no 3.11 e no 3.13). Testes: `python3 -m unittest discover -s adaptadores/claude-code/testes -t adaptadores/claude-code/testes`.
- Mudou uma ficha ou o `ESQUEMA.md`: rodar os testes, que leem as fichas de verdade.
- Despachante (`adaptadores/managed-agents/`): a tabela e os testes são Python 3 só com a biblioteca padrão; só o executor usa o SDK `anthropic`, importado dentro da função, no GitHub Actions. Testes, sem rede e sem chave: `python3 -m unittest discover -s adaptadores/managed-agents/testes -t adaptadores/managed-agents/testes`. Criar ou mudar o agente no Console (`ant apply`) só com o dono aprovando o plano do `--dry-run`.
- Suíte de avaliação das fichas (`avaliacoes/`): Python 3 só com a biblioteca padrão. Testes, sem rede e sem chave: `python3 -m unittest discover -s avaliacoes/testes -t avaliacoes/testes`. Mudou uma ficha, um contrato ou o adaptador: rodar também esses testes, que montam as fichas e conferem os roteiros das sondas. A rodada de verdade (`avaliacoes/rodar.py` com `ANTHROPIC_API_KEY`) gasta dinheiro: só com o dono pedindo, com `--seco` antes, `--orcamento` sempre e só as sondas da ficha em questão (regras em "Quando rodar", no contrato). Sondas usam só dados fictícios.
- Mission Control (`mission-control/`): HTML, CSS e JavaScript puros, sem build e sem dependências. Ele lê o GitHub ao vivo e calcula as métricas no aparelho (`src/calcular.mjs`); não há repositório de dados. O formato do documento está em `mission-control/ESQUEMA.md`; mudou o esquema, mudar também o `docs/CONTRATO.md`. Testes da lógica: `cd mission-control && node --test` (Node 20 ou mais novo). Os testes rodam no workflow do Pages, no PR e antes de cada publicação. Nada de token em arquivo; nenhum dado real entra neste repositório, que é público.
