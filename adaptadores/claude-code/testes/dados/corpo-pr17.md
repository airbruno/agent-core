Closes #10

Parte de #9 (merge automático do PR final com parecer positivo). Tarefa 1 de 7.

## Resumo
Workflow novo `.github/workflows/ci.yml`. Roda em todo PR, no push para `main` e por `workflow_dispatch`:
- Job **Testes do adaptador**: `python3 -m unittest discover -s adaptadores/claude-code/testes -t adaptadores/claude-code/testes`.
- Job **Testes do Mission Control**: `node --test` em `mission-control/`, com Node 20 (`actions/setup-node@v4`).
- Job agregado **CI ok**, com nome estável para o gate usar depois. Depende dos dois jobs, roda sempre (`if: always()`) e só passa se os dois terminarem em `success`; falha, cancelamento ou job pulado deixam o check vermelho.

Sem segredo e sem deploy. `permissions: contents: read` no workflow inteiro, `persist-credentials: false` no checkout, timeout por job e `concurrency` por ref.

**Risco alto:** workflows são CI/CD. Só o dono mescla.

## Passos de teste
1. Abrir o PR e conferir que aparecem os checks "Testes do adaptador", "Testes do Mission Control" e "CI ok", todos verdes.
2. (Opcional) Num commit descartável, quebrar um assert de uma suíte e conferir que o job e o "CI ok" ficam vermelhos.
3. Local: `python3 -m unittest discover -s adaptadores/claude-code/testes -t adaptadores/claude-code/testes` e `cd mission-control && node --test`.

## Prova de verificação
- **Formatar:** o projeto não tem formatador.
- **Lint:** o projeto não tem comando de lint. O YAML foi lido sem erro, com os jobs `adaptador`, `mission-control` e `ci-ok`.
- **Testar:** adaptador, 33 testes OK (Python 3.13.18); Mission Control, 75 de 75 no Node v22.23.5 e no Node v20.20.2.
- **Não verificado na sessão:** a execução real do workflow no GitHub Actions (checks, comportamento do "CI ok" quando um job falha, `concurrency`) e o actionlint, que não rodou.

## Decisões e aprendizados
- `ci.yml` novo em vez de mexer em `mission-control-pages.yml` (filtrado por caminho e com deploy): este roda sem filtro, para o "CI ok" existir em todo PR. Os testes do Mission Control rodam duas vezes nos PRs que tocam `mission-control/**` (cerca de 1 s).
- Node 20 porque o `AGENTS.md` declara "20 ou mais novo"; o Pages segue no 22.
- `python3` do runner, sem `setup-python`: o gerador usa só a biblioteca padrão.
- Job agregado com `if: always()` e confere cada job pelo nome (`test "$X" = success`); um job novo em `needs` precisa de uma linha de conferência correspondente, senão passa sem ser conferido: sem o `always()`, um job que falhasse deixaria o "CI ok" como pulado, e um gate poderia ler pulado como "não falhou".
- `cancel-in-progress: true` também vale para push na `main`; o gate da tarefa 5 deve levar isso em conta ao ler o "CI ok" de commits da `main`.
- Versões de actions fixadas por tag maior, como no workflow existente.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_013oV2FH7T8iSB5R1TDjJ6FC
