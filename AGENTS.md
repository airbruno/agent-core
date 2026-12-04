# agent-core

Finalidade, estrutura e estado atual: ver [README.md](README.md).

- A fonte da verdade é o `docs/CONTRATO.md`. As fichas e os contratos não inventam campos nem regras; onde o contrato estiver em aberto, perguntar ao dono do projeto.
- O formato das fichas está em `fichas/ESQUEMA.md`. Os verbos e os alvos de permissão são listas fechadas; para acrescentar um, mudar primeiro o esquema.
- Mudou uma regra em uma ficha ou em um contrato: mudar também o `docs/CONTRATO.md`, no mesmo PR.
- Toda mudança entra por PR. Só o dono do projeto faz o merge na branch principal.
- O gerador do adaptador do Claude Code é Python 3 só com a biblioteca padrão, sem instalação. Testes: `python3 -m unittest discover -s adaptadores/claude-code/testes -t adaptadores/claude-code/testes`.
- Mudou uma ficha ou o `ESQUEMA.md`: rodar os testes, que leem as sete fichas de verdade.
