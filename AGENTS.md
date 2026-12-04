# agent-core

Finalidade, estrutura e estado atual: ver [README.md](README.md).

- A fonte da verdade é o `docs/CONTRATO.md`. As fichas e os contratos não inventam campos nem regras; onde o contrato estiver em aberto, perguntar ao dono do projeto.
- O formato das fichas está em `fichas/ESQUEMA.md`. Os verbos e os alvos de permissão são listas fechadas; para acrescentar um, mudar primeiro o esquema.
- Mudou uma regra em uma ficha ou em um contrato: mudar também o `docs/CONTRATO.md`, no mesmo PR.
- Toda mudança entra por PR. Só o dono do projeto faz o merge na branch principal.
- O gerador do adaptador do Claude Code é Python 3 só com a biblioteca padrão, sem instalação. Testes: `python3 -m unittest discover -s adaptadores/claude-code/testes -t adaptadores/claude-code/testes`.
- Mudou uma ficha ou o `ESQUEMA.md`: rodar os testes, que leem as fichas de verdade.
- Script de métricas (`metricas/`): Python 3 só com a biblioteca padrão; só lê o GitHub. Testes: `python3 -m unittest discover -s metricas/testes -t metricas/testes`.
- Mission Control (`mission-control/`): HTML, CSS e JavaScript puros, sem build e sem dependências. O formato dos dados está em `mission-control/ESQUEMA.md`; mudou o esquema, mudar também o `docs/CONTRATO.md`. Testes da lógica: `cd mission-control && node --test` (Node 20 ou mais novo). Os testes rodam no workflow do Pages, no PR e antes de cada publicação. Nada de token em arquivo; o `metricas.json` real nunca entra neste repositório, que é público.
