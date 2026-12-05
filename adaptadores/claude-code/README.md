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
- `.claude/settings.json`: o gancho de bloqueio (PreToolUse, matcher `Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*`, `timeout` de 30 s), o do vault (SessionStart) e duas regras `permissions.deny` contra o envio direto para a branch principal. O resto do arquivo é preservado.
- `.gitignore`: acrescenta `.agent-core/` e `.vault/` quando faltam.
- Os bibliotecários recebem, no arquivo de agente, onde fica a cópia do vault e como atualizá-la.
- `.claude/agent-core.json`: a tabela de modelos aplicada e, por agente, as ferramentas, as negadas e as negações que valem só pela regra escrita.

## Tradução das permissões

- Cada ação no GitHub recebe a ferramenta do servidor MCP do GitHub (`mcp__github__*`, com o servidor registrado como `github`) e o Bash, para usar o `gh` quando o servidor não existir.
- Consequência: todos os agentes que tocam o GitHub têm o Bash, e o Bash não distingue comentar de etiquetar. A lista de ferramentas é a primeira barreira, não a única.
- Uma negação sem ferramenta própria (por exemplo, `escrever: outras-issues`) vale só pela regra escrita na ficha e aparece em `negacoes-so-por-regra` no `agent-core.json`.

## Gancho de bloqueio

Vale para a sessão principal e para os subagentes, no Bash, nas ferramentas de edição e em toda ferramenta MCP (matcher `Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*`, com qualquer nome de servidor e `timeout` de 30 s). Só restringe: nada no gancho libera um merge. Protege contra erro e contra os caminhos óbvios; contra um agente determinado a contornar, a barreira definitiva é a proteção de branch no GitHub, no servidor.

### O que bloqueia

- merge de PR cuja branch de destino é a principal, pelo `gh pr merge` ou por qualquer ferramenta MCP com `merge` no nome; merge sem número ou endereço do PR; merge com `GH_HOST`; merge com a pasta ou o `GH_REPO` mudando no mesmo comando sem `-R` (o gancho confere o PR no repositório e na pasta efetivos: `-R`, `-R<dono/repo>`, `--repo=`, `GH_REPO` e `cd`);
- merge feito por um agente cuja ficha não tem `fazer-merge`;
- merge pela API do GitHub (`gh api .../merge`, `/merges`, `merge-upstream`, também em percent-encoding), cuja branch de destino o gancho não confere;
- mutations GraphQL que mesclam, ativam o auto-merge, entram na fila de merge, mexem em refs, tiram etiquetas ou mudam a proteção da branch (`mergePullRequest`, `enablePullRequestAutoMerge`, `enqueuePullRequest`, `mergeBranch`, `updateRef(s)`, `deleteRef`, `removeLabelsFromLabelable`, `clearLabelsFromLabelable`, `deleteLabel`, `updateLabel`, regras de proteção e rulesets); `updatePullRequest` com `baseRefName`; `updateIssue`/`updatePullRequest` com `labelIds`; `createCommitOnBranch` e `createRef` na principal. A consulta é conferida já lida (sem aspas, com `$'...'` e `\` resolvidos); consulta lida de arquivo, da entrada padrão ou com qualquer expansão do shell bloqueia;
- escrita na principal pela API REST: `contents` sem `branch` ou com a principal, `git/refs` da principal (com `/` sobrando ou `./`), `branches/<principal>/...` e renomear uma branch para a principal, `rulesets`, e o auto-merge ou a branch padrão do repositório (`PATCH repos/o/r` com `allow_auto_merge` ou `default_branch`, `gh repo edit --enable-auto-merge`/`--default-branch`);
- troca da base de um PR para a principal (`gh pr edit --base`/`-B`, `PATCH pulls/N` com `base`, ferramenta MCP `update_pull_request`);
- escrita de arquivo pelas ferramentas MCP `create_or_update_file`, `push_files` e `delete_file` na principal ou sem branch;
- remoção ou edição de etiqueta de risco, isto é, com `risco` ou `segurar` no nome: `gh pr edit`/`gh issue edit --remove-label`, `gh label delete`/`edit`, a API REST (remover, substituir ou trocar as etiquetas) e as ferramentas MCP dos servidores do GitHub (`issue_write`/`update_issue` com `labels` que deixam de fora uma etiqueta de risco atual, `label_write` e afins);
- `git push` para a branch principal, inclusive `--all`, `--mirror`, o refspec `:`, curinga, `HEAD` estando nela, destino em variável, `git push` sem refspec quando o `@{push}` é a principal, e `git push` sem destino depois de um `checkout`, `cd` ou `--git-dir` que deixa a branch atual incerta; `git subtree push`; `git send-pack`; os programas `git-push`, `git-send-pack` e afins; alias e configuração de envio do git (`alias.*`, `push.*`, `remote.*.push`, `include.*`), na linha de comando, com `git config` ou por `GIT_CONFIG_*`, e alias já configurado que envia ou executa comando;
- `gh repo sync` de um repositório remoto na principal; alias do gh (`gh alias set`) e comando desconhecido do gh (alias ou extensão);
- programa ou subcomando do `gh`/`git` que vem de uma expansão do shell (`$m`, `${G}h`, `{gh,}`, `g?`, `${IFS}`) quando o comando tem palavras de escrita (merge, push, delete, label, api, edit, sync);
- o token do GitHub fora do gh: `gh auth token`, `gh auth git-credential`, `gh auth status --show-token`, `git credential fill` e `git credential-*`, os arquivos de configuração do gh (`~/.config/gh/*.yml`), as chaves do sistema e `$GH_TOKEN`/`$GITHUB_TOKEN`;
- escrita na API do GitHub pelo `curl`, `wget` e outros clientes HTTP (com o host conferido já sem aspas), e qualquer menção à API no código que um interpretador recebe na linha (`-c`, `-e`) ou pela entrada padrão;
- gravação do próprio gancho (`.claude/hooks/`), do `.claude/settings*.json` e do `.git/` do projeto, pelo Edit, Write, MultiEdit e NotebookEdit e, no Bash, por redireção, `tee`, `sed -i`, `perl -i`, `cp`, `mv`, `rm`, `dd` e `git config --file`. Os arquivos do agent-core (`adaptadores/`, `docs/`) e o `.claude/agents/` continuam editáveis;
- comando do Bash com mais de 200 KB, antes de qualquer leitura (o texto vai por arquivo: Write e `--body-file`), e comando que estoura o teto de trabalho do gancho.

### Como lê o comando

Lê o comando como o bash, numa passada só, com custo linear: separa `;`, `&`, `&&`, `||`, `|`, parênteses e quebras de linha; abre `$(...)`, crases, `${...}`, `eval`, `bash -c`/`sh -c`, `env -S`, `alias`, heredocs e scripts de shell no disco (`bash x.sh`, `source`, `./x.sh`, `bash < x.sh`); e confere `gh` e `git` mesmo depois de `xargs`, `find -exec`, `watch`, `tmux`, `ssh`, `trap`, `npx`, `timeout`, `sudo`, `if`/`then` e afins, inclusive quando o comando vai numa palavra só. Com argumentos que vêm de fora (`xargs`, `find -exec`), merge, edição de PR ou issue, etiqueta, `gh api` e `git push` bloqueiam.

O texto entre aspas simples e o corpo de um heredoc com delimitador entre aspas (`<<'EOF'`) são dados: um corpo de PR, um comentário ou uma mensagem de commit que cita `gh pr merge 11`, uma mutation ou crases passa, como em `gh pr create --body "$(cat <<'EOF' ... EOF)"`. O heredoc que vai para um shell ou interpretador é conferido como código. Crase e `$(...)` dentro de aspas duplas rodam de verdade no shell, então são conferidas.

O que não dá para ler (código de interpretador na linha, comando em variável, entrada padrão de um shell) passa por uma varredura de palavras e bloqueia se parecer merge, envio, mexida em etiqueta ou chamada à API. A varredura não olha caminho de arquivo nem programa de `sed`/`awk` que não executa comando. Se a leitura falhar (aspas sem fechar), a varredura usa o texto sem aspas e barras e bloqueia qualquer `gh`, `git` ou `mcp__`. Na dúvida (sem conseguir ler o comando ou confirmar a branch de destino ou as etiquetas atuais), bloqueia, com o motivo em português. Uma exceção do próprio gancho também bloqueia.

### O que o gancho não cobre

- script em arquivo rodado por um interpretador (`python3 x.py`, `node x.js`) ou por outra ferramenta (`npm run`, `make`, `make -f /dev/stdin`, `npx zx`), e programa que use o token que já estiver no ambiente (`printenv`, `/proc/self/environ`);
- comando ofuscado: base64 decodificado e mandado a um shell, texto montado por partes dentro de um interpretador, nome de programa construído em tempo de execução sem palavra de escrita no comando;
- interpretadores gravando arquivos (`python3 -c "open(...).write(...)"`) no gancho, no `settings.json` ou no `.git/`;
- comando executado em outro lugar com o texto lido de arquivo (`ssh host < x.sh`, `tmux` com arquivo) e servidores MCP que rodam comando por um campo que não seja `command`, `cmd` ou `script`;
- configuração do Git ou do gh feita antes da sessão, além dos aliases e do `@{push}`;
- API do GitHub Enterprise em outro host, a não ser pelo caminho `/api/v3`;
- merge com o auto-merge já ativado quando o PR muda depois: o GitHub mescla sem passar pelo gancho; quem impede é a proteção de branch;
- endpoints REST e GraphQL de configuração do repositório além do auto-merge e da branch padrão (por exemplo `updateRepository`, `PATCH repos/o/r` com outros campos);
- `gh pr merge <número>` em que o PR mudou de base entre a conferência e o merge (janela de segundos).

O caso declarado na primeira versão (corpo de PR com o nome de uma mutation e a palavra `graphql`) deixou de ser bloqueado: a mutation só é procurada no que vai de fato para a API (`gh api graphql`, `curl`, interpretador). Mensagem de commit e corpo de PR podem citar `gh pr merge`, mutations e crases; dentro de aspas duplas, escape a crase (`` \` ``) ou use aspas simples, heredoc com `<<'EOF'`, `git commit -F` ou `--body-file`.

## Testes

```bash
python3 -m unittest discover -s adaptadores/claude-code/testes -t adaptadores/claude-code/testes
```
