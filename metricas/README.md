# Script de métricas

Gera o `metricas.json` que o Mission Control mostra, no formato de `mission-control/ESQUEMA.md`. Calcula sem modelo e só lê o GitHub.

## Uso

```bash
python3 metricas/metricas.py --saida metricas.json
```

- `--dono`: dono dos repositórios (padrão `airbruno`).
- `--repos`: lista de repositórios a consultar, separados por vírgula (por exemplo `logbook,jarvis`). Use numa sessão na nuvem, que só aceita consultas por repositório. Sem a opção, o script lista os repositórios da conta.
- `--fim`: último dia do resumo (padrão: hoje, em UTC). O período são os 7 dias até ele.
- Token: `GH_TOKEN` ou `GITHUB_TOKEN`; sem eles, `gh auth token`. A conta precisa ler os projetos e o `knowledge-vault`.

Depois de gerar, o arquivo vai para o repositório privado `airbruno/mission-control-dados`, no caminho `metricas.json`. Nunca para o agent-core, que é público.

## Quem roda

O mantenedor diário, uma vez por dia, a partir da `main` do agent-core e com `--repos`: ele roda o script e publica o `metricas.json` direto no repositório de dados, com commit, sem PR.

## Projetos

Entram os repositórios do dono que têm `config.md` na raiz com `versao-agent-core`. Ficam de fora os repositórios-modelo (como o template-repository) e os `config.md` com `projeto: <PREENCHER>`.

## De onde sai cada número

- Marcadores fixos do contrato: "Rodada N de 3", "Tentativa N de 2", "Motivo:" e "Execução: <agente>".
- Issue mãe: a que tem as seções "Sua vez" e "Objetivo". Sub-issue: a que tem "Critério de pronto".
- PR de tarefa: base diferente da branch principal. PR final: base na principal e ligado a uma issue mãe. PRs para a principal sem issue mãe (de antes do agent-core) ficam de fora.
- Tempos de ciclo: da criação da sub-issue (ou da issue mãe) ao merge.
- Espera pelo dono: da última marcação dele como responsável no PR final até o merge.
- Notas criadas: arquivos `.md` acrescentados por PRs mesclados no `knowledge-vault`, na pasta do projeto.
- Sem fonte ainda (`null`, "sem dados" no painel): conflitos de merge, skills criadas e skills promovidas.

## Testes

```bash
python3 -m unittest discover -s metricas/testes -t metricas/testes
```

Um dos testes passa o resultado pelo validador do próprio painel (`mission-control/src/dados.mjs`) quando há `node`.
