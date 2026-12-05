# Adaptador: Claude Code

Traduz as fichas neutras para o formato do Claude Code. O que o adaptador faz está descrito em `docs/CONTRATO.md`, seção "Adaptador: Claude Code".

## Arquivos

| Arquivo | Conteúdo |
| --- | --- |
| `gerar.py` | O script gerador. Só usa a biblioteca padrão do Python 3. |
| `traducao.json` | A tabela padrão de modelos por nível e a tradução de cada permissão das fichas em ferramentas. |
| `bloqueio-principal.py` | O gancho de bloqueio, copiado para o projeto. |
| `vault.py` | O gancho de início que clona o vault em `.vault/`, copiado para o projeto quando o `config.md` declara `repositorio-de-conhecimento`. |
| `comando-feature.md` | O modelo do comando `/feature`. |
| `testes/` | Testes do gerador e do gancho, e um `config.md` de exemplo. |

## Uso

Com esta cópia do agent-core na versão que o `config.md` do projeto declara:

```bash
python3 adaptadores/claude-code/gerar.py /caminho/do/projeto
```

O gerador recusa rodar se a versão não bater. `--sem-checar-versao` desliga essa conferência; `--substituir` permite sobrescrever um arquivo de agente que não foi gerado pelo agent-core.

## O que é gravado no projeto

- `.claude/agents/<agente>.md`: um arquivo por ficha, com nome, descrição (o papel), modelo, ferramentas, ferramentas negadas e, no corpo, as regras da ficha, o texto dos contratos que ela usa e o `config.md` do projeto.
- `.claude/commands/feature.md`: o comando `/feature <pedido>`, que faz da sessão principal o orquestrador.
- `.claude/hooks/agent-core-bloqueio-principal.py`: o gancho de bloqueio.
- `.claude/hooks/agent-core-vault.py`: o gancho que clona o vault em `.vault/`, só quando há `repositorio-de-conhecimento`.
- `.claude/settings.json`: o gancho de bloqueio (PreToolUse, matcher `Bash|mcp__.*`), o do vault (SessionStart) e duas regras `permissions.deny` contra o envio direto para a branch principal. O resto do arquivo é preservado.
- `.gitignore`: acrescenta `.agent-core/` e `.vault/` quando faltam.
- Os bibliotecários recebem, no arquivo de agente, onde fica a cópia do vault e como atualizá-la.
- `.claude/agent-core.json`: a tabela de modelos aplicada e, por agente, as ferramentas, as negadas e as negações que valem só pela regra escrita.

## Tradução das permissões

- Cada ação no GitHub recebe a ferramenta do servidor MCP do GitHub (`mcp__github__*`, com o servidor registrado como `github`) e o Bash, para usar o `gh` quando o servidor não existir.
- Consequência: todos os agentes que tocam o GitHub têm o Bash, e o Bash não distingue comentar de etiquetar. A lista de ferramentas é a primeira barreira, não a única.
- Uma negação sem ferramenta própria (por exemplo, `escrever: outras-issues`) vale só pela regra escrita na ficha e aparece em `negacoes-so-por-regra` no `agent-core.json`.

## Gancho de bloqueio

Vale para a sessão principal e para os subagentes, no Bash e em toda ferramenta MCP (matcher `Bash|mcp__.*`, com qualquer nome de servidor). Só restringe: nada no gancho libera um merge. Bloqueia:

- merge de PR cuja branch de destino é a principal, pelo `gh pr merge` ou pela ferramenta MCP;
- merge feito por um agente cuja ficha não tem `fazer-merge`;
- merge pela API do GitHub (`gh api .../merge`, `/merges`), cuja branch de destino o gancho não confere;
- mutations GraphQL que mesclam, ativam o auto-merge, entram na fila de merge, mexem em refs, tiram etiquetas ou mudam a proteção da branch (`mergePullRequest`, `enablePullRequestAutoMerge`, `enqueuePullRequest`, `mergeBranch`, `updateRef(s)`, `deleteRef`, `removeLabelsFromLabelable`, `clearLabelsFromLabelable`, `deleteLabel`, `updateLabel`, regras de proteção e rulesets), `updatePullRequest` com `baseRefName`, `createCommitOnBranch` na principal, e consulta GraphQL lida de arquivo ou de variável;
- escrita na principal pela API REST: `contents` sem `branch` ou com a principal, `git/refs` da principal, `branches/<principal>/...` (proteção, renomear) e `rulesets`;
- troca da base de um PR para a principal (`gh pr edit --base`, `PATCH pulls/N` com `base`, ferramenta MCP `update_pull_request`);
- escrita de arquivo pelas ferramentas MCP `create_or_update_file`, `push_files` e `delete_file` na principal ou sem branch;
- remoção ou edição de etiqueta de risco, isto é, com `risco` ou `segurar` no nome: `gh pr edit`/`gh issue edit --remove-label`, `gh label delete`/`edit`, a API REST (remover, substituir ou trocar as etiquetas) e as ferramentas MCP (`issue_write`/`update_issue` com `labels` que deixam de fora uma etiqueta de risco atual, `label_write` e afins);
- `git push` para a branch principal, inclusive `--all`, `--mirror`, o refspec `:`, curinga, `HEAD` estando nela, destino em variável e `git push` sem refspec quando o `@{push}` é a principal; `git send-pack`; alias e configuração de envio do git (`alias.*`, `push.*`, `remote.*.push`), na linha de comando ou com `git config`, e alias já configurado que envia ou executa comando;
- `gh repo sync` de um repositório remoto na principal; alias do gh (`gh alias set`) e comando desconhecido do gh (alias ou extensão);
- o token do GitHub fora do gh: `gh auth token`, `gh auth status --show-token`, `git credential fill`, o `hosts.yml` do gh, as chaves do sistema e `$GH_TOKEN`/`$GITHUB_TOKEN`;
- escrita na API do GitHub pelo `curl`, `wget` e outros clientes HTTP, e qualquer menção à API por um interpretador (Python, Node, Ruby, Perl e afins).

Lê o comando como o shell: separa `;`, `&`, `&&`, `||`, `|`, parênteses e quebras de linha, abre `$(...)`, crases, `eval`, `bash -c`/`sh -c`, `env -S`, `alias` e scripts de shell no disco, e confere `gh` e `git` mesmo depois de `xargs`, `find -exec`, `timeout`, `sudo`, `if`/`then` e afins. Com argumentos que vêm de fora (`xargs`, `find -exec`), merge, edição de PR ou issue, etiqueta, `gh api` e `git push` bloqueiam. O que não dá para ler (código de interpretador, comando em variável, entrada padrão de um shell) passa por uma varredura de palavras e bloqueia se parecer merge, envio, mexida em etiqueta ou chamada à API.

Na dúvida (sem conseguir ler o comando ou confirmar a branch de destino ou as etiquetas atuais), bloqueia, com o motivo em português. Não é uma fronteira de segurança: a proteção de branch no GitHub continua sendo a barreira definitiva. O que o gancho não cobre:

- script em arquivo rodado por um interpretador (`python3 x.py`, `node x.js`) ou por outra ferramenta (`npm run`, `make`), e programa que use o token que já estiver no ambiente;
- comando ofuscado (base64, texto montado por partes num interpretador);
- configuração do Git ou do gh feita antes da sessão, além dos aliases e do `@{push}`;
- texto de PR ou comentário com o nome de uma mutation GraphQL e a palavra `graphql` é bloqueado por engano; nesse caso, passe o texto por arquivo (`--body-file`).

## Testes

```bash
python3 -m unittest discover -s adaptadores/claude-code/testes -t adaptadores/claude-code/testes
```
