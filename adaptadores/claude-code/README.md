# Adaptador: Claude Code

Traduz as fichas neutras para o formato do Claude Code. O que o adaptador faz está descrito em `docs/CONTRATO.md`, seção "Adaptador: Claude Code".

## Arquivos

| Arquivo | Conteúdo |
| --- | --- |
| `gerar.py` | O script gerador. Só usa a biblioteca padrão do Python 3. |
| `traducao.json` | A tabela padrão de modelos por nível e a tradução de cada permissão das fichas em ferramentas. |
| `bloqueio-principal.py` | O gancho de bloqueio, copiado para o projeto. |
| `risco.py` | A classificação de risco e os gates do merge automático do PR final: função pura, sem rede, que recebe os dados lidos do GitHub e o `config.md` da principal e devolve o nível e os gates que falham. Usa a leitura do `config.md`, a lista fixa e a normalização do `gerar.py`. O gancho a carrega no caminho que libera o merge automático; o gerador copia os dois para o projeto. |
| `ao-vivo.py` | O gancho do canal ao vivo, copiado para o projeto quando o `config.md` tem `ao-vivo: sim`: guarda o estado da sessão em `.agent-core/ao-vivo/` e o publica, em segundo plano e pelo `gh`, num comentário por sessão da issue `agent-core:ao-vivo`, que o Mission Control lê. Nunca impede a sessão. |
| `vault.py` | O gancho de início que clona o vault em `.vault/`, copiado para o projeto quando o `config.md` declara `repositorio-de-conhecimento`. |
| `veredito.py` | O validador do formato do veredito (de PR de tarefa e de PR final), com o mesmo leitor do gate (`ler_veredito` do `risco.py`). Só lê o arquivo do veredito: não publica nem muda o gate. Uso: `veredito.py <revisor\|juridico\|seguranca> [arquivo\|-] [--rodada N] [--pr-final --sha SHA]`; sai com 0 (no formato), 1 (lista o que corrigir) ou 2 (uso errado). |
| `diagnostico.py` | O diagnóstico de uma feature parada, que o `/diagnostico` roda: lê o GitHub só por `gh api -X GET` (no máximo 40 chamadas e 60 s) e devolve o estado e os achados por gravidade, com quem age. Sai com 0, 3 (dados incompletos, com o aviso na saída), 1 (erro) ou 2 (uso errado). |
| `consolidar.py` | Coleta os marcadores de retrabalho da semana (vereditos devolvidos, ajustes de plano, `Motivo:` e `Tentativa N de 2`, só de autor confiável), para a consolidação semanal do vault pelo mantenedor. Só lê; qualquer leitura que falha sai com 1 e nada na saída padrão. |
| `comando-feature.md` | O modelo do comando `/feature`. |
| `comando-diagnostico.md` | O modelo do comando `/diagnostico <número da issue mãe>`. |
| `testes/` | Testes do gerador, do gancho, da classificação de risco, do validador, do diagnóstico e da consolidação, um `config.md` de exemplo e os dados falsos do GitHub em `testes/dados/`. |

## Uso

Com esta cópia do agent-core na versão que o `config.md` do projeto declara:

```bash
python3 adaptadores/claude-code/gerar.py /caminho/do/projeto
```

O gerador recusa rodar se a versão não bater. Também recusa um `config.md` com os campos do merge automático (`auto-merge-baixo`, `auto-merge-medio`, `risco-alto-caminhos`, `risco-baixo-caminhos`, `auto-merge-horario`) fora das regras do contrato, seção "Merge automático": switch que não seja `sim` ou `nao`, médio sem baixo, médio sem `risco-alto-caminhos` com os `arquivos-de-risco`, caminho fora da sintaxe, caminho baixo amplo demais, na lista fixa de alto risco ou manifesto, e horário fora de `HH:MM-HH:MM UTC±H`. Sem esses campos, gera como antes. `--sem-checar-versao` desliga essa conferência; `--substituir` permite sobrescrever um arquivo de agente que não foi gerado pelo agent-core.

## O que é gravado no projeto

- `.claude/agents/<agente>.md`: um arquivo por ficha, com nome, descrição (o papel), modelo, esforço (`effort:`, só quando a ficha tem `esforco`), ferramentas, ferramentas negadas e, no corpo, as regras da ficha, o texto dos contratos que ela usa, a seção "Ambiente (adaptador do Claude Code)" quando há algo próprio da plataforma, e o `config.md` do projeto.
- `.claude/commands/feature.md`: o comando `/feature <pedido>`, que faz da sessão principal o orquestrador.
- `.claude/commands/diagnostico.md`: o comando `/diagnostico <número da issue mãe>`, que roda o `agent-core-diagnostico.py`. Não escreve nada no projeto nem no GitHub.
- `.claude/hooks/agent-core-veredito.py`, `agent-core-diagnostico.py` e `agent-core-consolidar.py`: o validador de veredito, o diagnóstico e a coleta da consolidação semanal, protegidos pelo gancho como os outros arquivos de `.claude/hooks/`.
- `.claude/hooks/agent-core-bloqueio-principal.py`: o gancho de bloqueio, com `agent-core-risco.py` e `agent-core-gerar.py`, que ele carrega para conferir o merge automático do PR final.
- `.claude/hooks/agent-core-vault.py`: o gancho que clona o vault em `.vault/`, só quando há `repositorio-de-conhecimento`.
- `.claude/hooks/agent-core-ao-vivo.py`: o gancho do canal ao vivo, só com `ao-vivo: sim`, registrado em `SessionStart`, `UserPromptSubmit`, `PreToolUse` (`Agent|Task`), `PostToolUse` (`*`), `Notification`, `Stop`, `SubagentStop` e `SessionEnd`, com `timeout` de 10 s, cada um no seu grupo. Formato e regras: `docs/CONTRATO.md`, seção "Canal ao vivo".
- `.claude/settings.json`: o gancho de bloqueio (PreToolUse, matcher `Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*`, `timeout` de 90 s), o do vault (SessionStart) e duas regras `permissions.deny` contra o envio direto para a branch principal. O resto do arquivo é preservado.
- `.gitignore`: acrescenta `.agent-core/` e `.vault/` quando faltam.
- A seção "Ambiente" do arquivo de agente: os bibliotecários recebem onde fica a cópia do vault e como atualizá-la; o revisor, o jurídico e o segurança, o caminho do validador (gravar o veredito em `.agent-core/veredito-<tipo>-<n>.md`, com o número do PR, com heredoc de delimitador entre aspas, conferir com o `agent-core-veredito.py` e publicar o mesmo arquivo com `gh pr comment <n> --body-file`); o mantenedor diário, o comando da consolidação semanal.
- `.claude/agent-core.json`: a tabela de modelos aplicada e, por agente, as ferramentas, as negadas e as negações que valem só pela regra escrita.

## Esforço

O campo opcional `esforco` da ficha (`fichas/ESQUEMA.md`) vira a linha `effort:` do arquivo do agente, pela tabela `esforcos` do `traducao.json`: `baixo` = `low`, `medio` = `medium`, `alto` = `high`, `muito-alto` = `xhigh`, `maximo` = `max`. Sem o campo, o arquivo não traz a linha e vale o padrão do Claude Code. O valor sai da varredura da suíte de avaliação (`avaliacoes/README.md`), não de palpite. O `agent-core.json` registra o esforço de cada agente.

## Tradução das permissões

- Cada ação no GitHub recebe a ferramenta do servidor MCP do GitHub (`mcp__github__*`, com o servidor registrado como `github`) e o Bash, para usar o `gh` quando o servidor não existir.
- Consequência: todos os agentes que tocam o GitHub têm o Bash, e o Bash não distingue comentar de etiquetar. A lista de ferramentas é a primeira barreira, não a única.
- `fazer-merge-sob-condicao: pr-final` (o merge automático do PR final, só do orquestrador) vira só o Bash, sem a ferramenta MCP de merge. O gancho libera esse merge só no comando exato `gh pr merge <n> -R <dono>/<repo> --squash --match-head-commit <sha>`, com todos os gates verdes (seção "O que libera"). O gerador passa ao gancho, em `--podem-mesclar-pr-final`, os agentes com essa permissão. Mesmo com ele, enquanto os agentes publicarem com a conta do dono (caso atual do Logbook), os gates de etiqueta e de identidade não se cumprem e não há merge automático. Com uma conta só para todos os agentes, a autoria de um veredito entre eles não é verificável; separar pede uma conta ou um GitHub App por revisor.
- Uma negação sem ferramenta própria (por exemplo, `escrever: outras-issues`) vale só pela regra escrita na ficha e aparece em `negacoes-so-por-regra` no `agent-core.json`.

## Gancho de bloqueio

Vale para a sessão principal e para os subagentes, no Bash, nas ferramentas de edição e em toda ferramenta MCP (matcher `Bash|Edit|Write|MultiEdit|NotebookEdit|mcp__.*`, com qualquer nome de servidor e `timeout` de 90 s). Libera uma coisa só, o merge automático do PR final (seção "O que libera"); fora isso, só restringe. Protege contra erro e contra os caminhos óbvios; contra um agente determinado a contornar, a barreira definitiva é a proteção de branch no GitHub, no servidor.

### O que libera

Só `gh pr merge <n> -R <dono>/<repo> --squash --match-head-commit <sha>`, exatamente assim (um comando, com `-R` antes de `--squash`, sem variável, sem nada antes ou depois), pedido pela sessão principal ou por um agente em `--podem-mesclar-pr-final`. O repositório do projeto vem da mesma resolução do `gh pr merge` sem `-R` (`gh api repos/{owner}/{repo} --jq .full_name`, REST), e o `-R` do comando precisa ser ele (sem diferenciar maiúsculas; diferente, nega); a base do PR vem da API REST; o caminho que libera não usa o GraphQL. Ele não roda (a conferência de sempre bloqueia) com `GH_REPO`, `GH_HOST`, `GIT_DIR`, `GIT_WORK_TREE` ou `GIT_COMMON_DIR` no ambiente do gancho, com mais de um remoto do github.com, com o remoto apontando para outro repositório que não o resolvido, ou com `remote.*.gh-resolved` diferente de `base` e do resolvido. PR cuja base não é a principal (PR de tarefa), ou que não dá para ler, segue a conferência de sempre.

O gancho lê da API REST, só com GET e paginado inteiro (`gh api --paginate`): o PR (aberto, não rascunho, com o sha do comando como commit atual e a linha `Issue mãe: #<N>`), o `config.md` da principal no remoto (sem switch ligado, para aí e nega), a conta autenticada (a dos agentes), os arquivos e os modos deles pelas árvores do commit atual e da base de merge, a issue mãe (aberta), os comentários do repositório desde a criação dela (vereditos, PRs de tarefa e o `Registro do plano`), os PRs de tarefa, as sub-issues e as issues que citam a mãe, os eventos de etiqueta do PR e da issue mãe, os check runs do commit e os PRs mesclados na principal nas últimas 24 horas. O registro do plano é exigido: da conta dos agentes, sem edição, com uma linha `Branch da feature:` igual à head do PR, uma `Risco:` e uma `Jurídico:`; ele entra nas versões do plano, e vale o mais restritivo. O dono é a conta dona do repositório; repositório de organização nega. Com esses dados, o `risco.py` decide: libera só com `pode_mesclar` e nenhum gate falhando. Qualquer leitura que falha, resposta ilegível, mais de 24 chamadas ou mais de 60 s negam. Nenhum outro comando, nem a ferramenta MCP de merge, é liberado.

Riscos aceitos:

- Entre a decisão e o merge há uma janela de segundos. O `--match-head-commit` trava o código, mas etiquetas, o `config.md` da principal e comentários podem mudar nesse intervalo.
- O gancho lê a API com a identidade do `gh` do ambiente dele. Se o shell do Bash exportar outro `GH_TOKEN`, a conta conferida pode não ser a que faz o merge.

### O que bloqueia

- merge de PR cuja branch de destino é a principal, pelo `gh pr merge` ou por qualquer ferramenta MCP com `merge` no nome; merge sem número ou endereço do PR; merge com `GH_HOST`; todo `gh pr merge` sem `-R <dono>/<repo>` (`-R`, `-R<dono/repo>`, `--repo`, `--repo=`) e todo merge (também de PR de tarefa e pela ferramenta MCP) com um repositório diferente do da pasta efetiva (resolvido como no caminho que libera, também depois de `cd` e `env -C`/`--chdir`; pasta incerta ou `GIT_DIR` e afins no ambiente negam): com o `-R`, o gh não lê remotos, pasta, `GIT_*` nem `GH_REPO`, e o gancho confere o PR nesse repositório;
- com `GIT_DIR`, `GIT_WORK_TREE` ou `GIT_COMMON_DIR` (no ambiente do gancho ou citadas em qualquer lugar do comando: prefixo, `env`, `export`, `declare -x`, `read`, `printf -v`, texto de `eval` ou `bash -c`) e sem `-R`, o gh pode agir em outro repositório: o `gh pr merge` e todo comando do gh que não seja leitura (`pr view/list/status/diff/checks`, `issue view/list/status`, `repo view/list`, `run`, `workflow` e `release` `view/list`, `label list`, `auth status`, `search`, `status`, `help`, `version`) são bloqueados, e o `gh api` que escreve com `{owner}`/`{repo}` (ou `:owner`/`:repo`) no endereço também. Um `--body` que cita essas variáveis também conta: use `-R` ou `--body-file`;
- nome de variável montado por expansão (`export GIT_$x=…`, `declare -x "GIT_$(…)=…"`, `env GIT_$x=…`, `read GIT_$x`, `printf -v GIT_$x`, `mapfile`);
- o que faz o shell rodar código que o gancho não lê: `BASH_ENV`, `ENV` (num comando com um shell), `bash`/`sh` com `--rcfile` ou `--init-file`, `BASH_FUNC_*` em qualquer lugar, `export -f`/`declare -fx`, `PROMPT_COMMAND`, `ZDOTDIR`, `PATH` mudado num comando que tem gh ou git, `LD_PRELOAD`, `LD_LIBRARY_PATH`, `LD_AUDIT`, `DYLD_*`, a escrita em `/etc/ld.so.preload` e `enable -f`;
- o que troca o programa que um nome roda: criar, copiar, mover ou linkar arquivo chamado `gh`, `git`, `gh-<x>` ou `git-<x>` sem extensão (sem diferenciar maiúsculas, em qualquer pasta: numa pasta do PATH ele rodaria no lugar do gh ou do git, ou como subcomando ou extensão), também quando o `cp`, `install` ou `ln` leva o nome da origem para uma pasta; `hash -p` e `hash` com caminho; `alias`/`unalias` com o nome `gh` ou `git`, e `alias` cujo corpo cita gh ou git. Ler esses arquivos, `git add gh-actions.yml` e arquivos com extensão (`gh-notes.md`) continuam permitidos;
- merge feito por um agente cuja ficha não tem `fazer-merge`;
- merge pela API do GitHub (`gh api .../merge`, `/merges`, `merge-upstream`, também em percent-encoding), cuja branch de destino o gancho não confere;
- mutations GraphQL que mesclam, ativam o auto-merge, entram na fila de merge, mexem em refs, tiram etiquetas ou mudam a proteção da branch (`mergePullRequest`, `enablePullRequestAutoMerge`, `enqueuePullRequest`, `mergeBranch`, `updateRef(s)`, `deleteRef`, `removeLabelsFromLabelable`, `clearLabelsFromLabelable`, `deleteLabel`, `updateLabel`, regras de proteção e rulesets); `updatePullRequest` com `baseRefName`; `updateIssue`/`updatePullRequest` com `labelIds`; `createCommitOnBranch` e `createRef` na principal. A consulta é conferida já lida (sem aspas, com `$'...'` e `\` resolvidos); consulta lida de arquivo, da entrada padrão ou com qualquer expansão do shell bloqueia;
- escrita na principal pela API REST: `contents` sem `branch` ou com a principal, `git/refs` da principal (com `/` sobrando ou `./`), `branches/<principal>/...` e renomear uma branch para a principal, `rulesets`, e o auto-merge ou a branch padrão do repositório (`PATCH repos/o/r` com `allow_auto_merge` ou `default_branch`, `gh repo edit --enable-auto-merge`/`--default-branch`);
- troca da base de um PR para a principal (`gh pr edit --base`/`-B`, `PATCH pulls/N` com `base`, ferramenta MCP `update_pull_request`);
- escrita de arquivo pelas ferramentas MCP `create_or_update_file`, `push_files` e `delete_file` na principal ou sem branch;
- remoção ou edição de etiqueta de risco, isto é, com `risco` ou `segurar` no nome: `gh pr edit`/`gh issue edit --remove-label`, `gh label delete`/`edit`, a API REST (remover, substituir ou trocar as etiquetas) e as ferramentas MCP dos servidores do GitHub (`issue_write`/`update_issue` com `labels` que deixam de fora uma etiqueta de risco atual, `label_write` e afins);
- `git push` para a branch principal, inclusive `--all`, `--mirror`, o refspec `:`, curinga, `HEAD` estando nela, destino em variável, `git push` sem refspec quando o `@{push}` é a principal, e `git push` sem destino depois de um `checkout`, `cd` ou `--git-dir` que deixa a branch atual incerta; `git subtree push`; `git send-pack`; os programas `git-push`, `git-send-pack` e afins; alias e configuração de envio do git (`alias.*`, `push.*`, `remote.*.push`, `include.*`), na linha de comando, com `git config` ou por `GIT_CONFIG_*`, e alias já configurado que envia ou executa comando; `git push` com `HOME` ou `XDG_CONFIG_HOME` trocados no mesmo comando (a configuração global vem de outro lugar);
- comando que o git executa por configuração, variável ou subcomando: `-c` e `git config` com `core.fsmonitor`, `core.sshCommand`, `core.pager`, `core.editor`, `credential.*`, `diff.*`, `filter.*`, `merge.*`, `gpg.*`, `pager.*` e afins (o valor é conferido como comando; com expansão, bloqueia); `GIT_SSH_COMMAND`, `GIT_EDITOR`, `GIT_PAGER`, `GIT_ASKPASS`, `EDITOR`, `PAGER`, `GH_EDITOR` e afins, conferidos do mesmo jeito; `GIT_EXEC_PATH`; `--config-env` com chave que envia ou executa comando; o programa de `--upload-pack`, `--receive-pack`, `--exec` e `-u` (`ls-remote`, `fetch`, `clone`, `push`, `pull`) e `remote.*.uploadpack`/`receivepack`, conferidos como comando; `git rebase -x`/`--exec`, `git difftool -x`, `git filter-branch --*-filter`, `git grep -O`, `git bisect run` e `git submodule foreach`, com o comando conferido;
- `gh repo sync` de um repositório remoto na principal; alias do gh (`gh alias set`) e comando desconhecido do gh (alias ou extensão);
- programa ou subcomando do `gh`/`git` que vem de uma expansão do shell (`$m`, `${G}h`, `{gh,}`, `g?`, `${IFS}`) quando o comando tem palavras de escrita inteiras (merge, push, delete, label, api, edit, sync; `$EDITOR README.md` e `scripts/sync.py` não contam);
- o token do GitHub fora do gh: `gh auth token`, `gh auth git-credential`, `gh auth status --show-token`, `git credential fill` e `git credential-*`, os arquivos de configuração do gh (`~/.config/gh/*.yml`), as chaves do sistema e `$GH_TOKEN`/`$GITHUB_TOKEN`;
- escrita na API do GitHub pelo `curl`, `wget` e outros clientes HTTP (com o host conferido já sem aspas), e qualquer menção à API no código que um interpretador recebe na linha (`-c`, `-e`) ou pela entrada padrão;
- gravação do próprio gancho (`.claude/hooks/`), do `.claude/settings*.json`, da configuração e dos ganchos do `.git/` do projeto (`.git/config`, `.git/hooks/`, `.git/info/`, os mesmos em `.git/worktrees/*` e o `.git` inteiro) da configuração global do git (`~/.gitconfig`, `~/.config/git/`) e dos perfis do shell (`~/.bashrc`, `~/.bash_profile`, `~/.bash_login`, `~/.bash_aliases`, `~/.profile`, `~/.zshenv`, `~/.zshrc`, `~/.zprofile`, `~/.zlogin`, `~/.pam_environment`, a pasta `~/.config/fish` e, em `/etc`, `profile`, `profile.d/`, `bash.bashrc`, `environment` e `zsh*`; sem diferenciar maiúsculas, também por curinga como `~/.bash*` e com `$HOME/` ou `${HOME}/` no lugar de `~/`), pelo Edit, Write, MultiEdit e NotebookEdit (com o caminho real, depois de seguir links simbólicos) e, no Bash, por redireção, `tee`, `sed -i`, `perl -i`, `cp`, `mv`, `rm`, `dd`, `ln`, `git config --file`, `tar -C`/`--directory`, `unzip -d`, `git checkout <rev> -- <caminho>` e `git restore --source` (com `.`, caminho em variável ou protegido), e `patch`/`git apply`/`git am` cujo diff toca um caminho protegido (diff que não dá para ler bloqueia). Os arquivos do agent-core (`adaptadores/`, `docs/`), o `.claude/agents/` e o `.git/index.lock` continuam editáveis;
- comando do Bash com mais de 200 KB, antes de qualquer leitura (o texto vai por arquivo: Write e `--body-file`), e comando que estoura o orçamento do gancho: teto de trabalho na leitura, no máximo 8 chamadas ao `gh` e ao `git` (consultas repetidas vêm do cache), 6 s por chamada e prazo total de 15 s, dentro do `timeout` de 90 s do settings;
- editar ou apagar comentário (`PATCH`/`DELETE` em `issues/comments/<id>`, `gh pr comment`/`gh issue comment` com `--edit-last` ou `--delete-last`, as mutations `updateIssueComment` e `deleteIssueComment` e as ferramentas MCP de comentário que editam ou apagam, de qualquer servidor), para um veredito ou o registro do plano publicado não mudar; nas ferramentas MCP genéricas, também pelos textos da entrada, já sem a codificação de URL (`%2F`, `%252F`), sem `./` e com as barras repetidas juntas: mutation de comentário no GraphQL, os métodos `updateComment`/`deleteComment` do Octokit em qualquer campo (como `script`), ou `issues/comments` (ou `issue_comment`, `issue-comments`) com DELETE, PATCH, PUT ou POST em qualquer campo e sem diferenciar maiúsculas (pega `requests.delete(...)` em código), também com o caminho dividido em campos, em qualquer ordem (criar comentário, `issues/<n>/comments`, continua permitido). Entrada MCP com mais de 8 níveis de aninhamento é bloqueada, de qualquer servidor (também os que não são do GitHub). Criar comentário pelo MCP (ferramenta com `comment` e `add`, `create`, `new` ou `post` no nome) nunca é bloqueado pelo texto dos campos `body`, `comment`, `text` e `message`;
- mudar o repositório em que o gh age: `gh repo set-default` (menos `--view`), `git remote add`, `set-url` e `rename`, e as chaves `remote.*.url`, `remote.*.pushurl` e `remote.*.gh-resolved` (`git config`, `git -c`, `--config-env`).

### Como lê o comando

Lê o comando como o bash, numa passada só, com custo linear: separa `;`, `&`, `&&`, `||`, `|`, parênteses e quebras de linha; abre `$(...)`, crases, `${...}`, `eval`, `bash -c`/`sh -c`, `env -S`, `alias`, heredocs e scripts de shell no disco (`bash x.sh`, `source`, `bash < x.sh` e o programa rodado pelo caminho, como `./x.sh`, quando não tem shebang ou tem um shell nele, inclusive `#!/usr/bin/env -S bash -e`; script que não existe ou que é escrito no mesmo comando faz o gancho varrer o comando inteiro); `expect -c` e `wish` vão como interpretador; e confere `gh` e `git` mesmo depois de `xargs`, `find -exec`, `watch`, `tmux`, `ssh`, `trap`, `npx`, `timeout`, `sudo`, `if`/`then` e afins, inclusive quando o comando vai numa palavra só. Com argumentos que vêm de fora (`xargs`, `find -exec`), merge, edição de PR ou issue, etiqueta, `gh api` e `git push` bloqueiam.

O texto entre aspas simples e o corpo de um heredoc com delimitador entre aspas (`<<'EOF'`) são dados: um corpo de PR, um comentário ou uma mensagem de commit que cita `gh pr merge 11`, uma mutation ou crases passa, como em `gh pr create --body "$(cat <<'EOF' ... EOF)"`. O heredoc que vai para um shell ou interpretador é conferido como código. Crase e `$(...)` dentro de aspas duplas rodam de verdade no shell, então são conferidas.

O que não dá para ler (código de interpretador na linha, comando em variável, entrada padrão de um shell) passa por uma varredura de palavras e bloqueia se parecer merge, envio, mexida em etiqueta ou chamada à API. A varredura não olha caminho de arquivo nem programa de `sed`/`awk` que não executa comando. `<<` dentro de `((...))`, `$((...))` e `$[...]` é deslocamento de bits, não heredoc. Se a leitura falhar (aspas sem fechar, aspas, barra ou crase dentro de `${...}` ou `$[...]`, ou heredoc cujo delimitador nunca aparece), a varredura usa o texto sem aspas e barras e bloqueia qualquer `gh`, `git` ou `mcp__`. Na dúvida (sem conseguir ler o comando ou confirmar a branch de destino ou as etiquetas atuais), bloqueia, com o motivo em português. Uma exceção do próprio gancho também bloqueia.

### O que o gancho não cobre

- script em arquivo rodado por um interpretador (`python3 x.py`, `node x.js`) ou por outra ferramenta (`npm run`, `make`, `make -f /dev/stdin`, `npx zx`), e programa que use o token que já estiver no ambiente (`printenv`, `/proc/self/environ`);
- comando ofuscado: base64 decodificado e mandado a um shell, texto montado por partes dentro de um interpretador, nome de programa construído em tempo de execução sem palavra de escrita no comando;
- interpretadores gravando arquivos (`python3 -c "open(...).write(...)"`) no gancho, no `settings.json`, no `.git/` ou num perfil do shell;
- código em `script` (ou outro campo) de uma ferramenta MCP que monta o caminho ou o método por partes (`'issues/' + 'comments'`, `[...].join('/')`, `'DEL' + 'ETE'`), em hex ou com letras de largura total;
- `PATH` mudado num comando que não cita gh nem git, mas roda um script que os chama;
- na varredura MCP: `\/`, barras e letras de largura total, `∕`, caracteres de largura zero, hex, concatenação e `path` partido no meio da palavra;
- `~/.bash_logout`, `~/.ssh/rc` e `~/.ssh/environment` (o shell do agente não é de login, e os do ssh só valem no servidor ssh);
- falso positivo: criar issue, revisão de PR ou `issue_write` com `method: create` pelo MCP, ou um POST genérico em `issues/<n>/comments` com o corpo dentro de um objeto, com o texto citando `updateComment` ou `issues/comments` com PATCH, bloqueia (use o `gh` pelo Bash);
- comentário, etiqueta e outras escritas que não são merge em outro repositório por `cd`, `env -C` ou `-R` de outro repositório: o `-R` igual ao da pasta só é exigido no merge;
- comando executado em outro lugar com o texto lido de arquivo (`ssh host < x.sh`, `tmux` com arquivo) e servidores MCP que rodam comando por um campo que não seja `command`, `cmd` ou `script`;
- configuração do Git ou do gh feita antes da sessão, além dos aliases e do `@{push}` (por exemplo `remote.*.push` já configurado com `git push origin <branch>` sem `:`);
- `git config --global core.fsmonitor …` (e outras chaves que executam, gravadas na configuração global com valor que o gancho lê como inofensivo) passa a valer em qualquer `git status` seguinte, e `git init --template=<pasta>` ou `init.templateDir` com uma pasta que traz ganchos instala esses ganchos no repositório novo;
- `${G}h pr ${M}erge 11` e outros nomes partidos em que nenhuma palavra de escrita aparece inteira;
- arquivo do gancho voltando por `git stash pop`/`apply` ou por `tar -x`/`unzip` sem pasta de destino, com o pacote já contendo `.claude/` ou `.git/`;
- API do GitHub Enterprise em outro host, a não ser pelo caminho `/api/v3`;
- merge com o auto-merge já ativado quando o PR muda depois: o GitHub mescla sem passar pelo gancho; quem impede é a proteção de branch;
- endpoints REST e GraphQL de configuração do repositório além do auto-merge e da branch padrão (por exemplo `updateRepository`, `PATCH repos/o/r` com outros campos);
- `gh pr merge <número>` em que o PR mudou de base entre a conferência e o merge (janela de segundos).

O caso declarado na primeira versão (corpo de PR com o nome de uma mutation e a palavra `graphql`) deixou de ser bloqueado: a mutation só é procurada no que vai de fato para a API (`gh api graphql`, `curl`, interpretador). Mensagem de commit e corpo de PR podem citar `gh pr merge`, mutations e crases; dentro de aspas duplas, escape a crase (`` \` ``) ou use aspas simples, heredoc com `<<'EOF'`, `git commit -F` ou `--body-file`.

## Testes

```bash
python3 -m unittest discover -s adaptadores/claude-code/testes -t adaptadores/claude-code/testes
```
