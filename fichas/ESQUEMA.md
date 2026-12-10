# Esquema da ficha neutra

Cada agente tem um arquivo em `fichas/<agente>.md`. O arquivo tem um cabeçalho YAML, que o script gerador lê sem interpretar texto livre, e um corpo em markdown com o texto das instruções.

Os cinco campos da ficha são os do `docs/CONTRATO.md`, seção "Ficha neutra do agente". O campo `agente` é só o identificador do arquivo.

## Cabeçalho

| Campo | Campo do contrato | Formato |
| --- | --- | --- |
| `agente` | (identificador) | Nome do arquivo, sem a extensão. |
| `papel` | 1. Papel e objetivo | Uma frase. |
| `recebe` | 2. Recebe e devolve | `descricao` (texto) e, quando o formato é um dos contratos, `contratos` (lista de caminhos em `contratos/`). |
| `devolve` | 2. Recebe e devolve | Igual a `recebe`. |
| `nivel-de-modelo` | 4. Nível de modelo | `rapido`, `equilibrado` ou `forte`. Nunca o nome de um modelo. |
| `esforco` | 4. Nível de modelo (opcional) | `baixo`, `medio`, `alto`, `muito-alto` ou `maximo`. Sem o campo, vale o padrão da plataforma. Muda só pela medida da suíte de avaliação (`avaliacoes/`). |
| `permissoes` | 3. Permissões | Listas `permitido` e `negado`, cada item um par `verbo: alvo`. |

O campo 5, "Regras de comportamento", é o corpo do arquivo.

Os campos vêm nesta ordem. `esforco` é o único opcional; quando existe, vem logo depois de `nivel-de-modelo`.

## Permissões

Cada item é um par `verbo: alvo`, com um modificador opcional `via: pr`.

- O que não está em `permitido` é negado.
- `negado` registra as proibições que o contrato escreve de forma explícita, e prevalece sobre `permitido`.
- `via: pr` significa que a ação só pode acontecer por meio de um PR, nunca direto.

### Verbos (lista fechada)

| Verbo | Significado |
| --- | --- |
| `ler` | Ler o alvo. |
| `escrever` | Criar ou editar o alvo. Inclui criar issue, criar branch, abrir PR e marcar o responsável. |
| `executar` | Rodar o alvo. |
| `comentar` | Escrever comentário no alvo. |
| `etiquetar` | Aplicar ou trocar etiqueta no alvo. |
| `fazer-merge` | Fazer merge no alvo. |
| `fazer-merge-sob-condicao` | Fazer o merge do alvo só nas condições do merge automático (`docs/CONTRATO.md`, seção "Merge automático"), conferidas em código no instante do merge. Não é `fazer-merge`: um `negado` de `fazer-merge` continua valendo para todo o resto. |
| `acionar` | Disparar o alvo. |

### Alvos (lista fechada)

| Alvo | Significado |
| --- | --- |
| `repositorio` | O repositório do projeto, inteiro. |
| `codigo` | O código do projeto. |
| `branch-da-tarefa` | A branch da tarefa. |
| `branch-da-feature` | A branch da feature. |
| `branch-principal` | A branch principal do projeto. |
| `issues` | As issues do projeto: a issue mãe e as sub-issues. |
| `issue-mae` | A issue mãe da feature. |
| `sub-issue-da-tarefa` | A sub-issue da tarefa que o agente recebeu. |
| `outras-issues` | Qualquer issue que não seja a da tarefa que o agente recebeu. |
| `pr-da-tarefa` | O PR da tarefa. |
| `pr-final` | O PR que leva a feature para a branch principal. |
| `vault` | O repositório de conhecimento. |
| `indice-do-vault` | O índice do vault, gerado pelo CI. |
| `pasta-de-skills` | A pasta de skills do projeto. |
| `todos-os-repositorios` | Todos os repositórios. |
| `agentes` | Os outros agentes. |
| `comandos-de-verificacao` | Os comandos de verificação do `config.md`. |
| `atualizacao-do-vault` | A atualização da cópia do vault. |
| `web` | Páginas públicas da web, para consultar fontes oficiais. |
| `qualquer` | Qualquer alvo. |

## Corpo

- `# <Nome do agente>`
- `## Permissões (texto do contrato)`: a frase de permissões do contrato, para o agente ler.
- `## Regras de comportamento`: o texto das instruções.
- Outras seções só quando o contrato traz texto a mais sobre o agente.
