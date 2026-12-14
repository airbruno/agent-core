# Rastreador de issues: GitHub

Configuração das skills do Matt Pocock (plugin `mattpocock-skills`, em `.claude/settings.json`). As issues e as especificações deste repositório ficam nas issues do GitHub de `airbruno/agent-core`. Use o `gh` em todas as operações.

As issues destas skills convivem com as do fluxo `/feature` do agent-core, que seguem o `docs/CONTRATO.md` (issue mãe, sub-issues de tarefa e etiquetas `agente:*`). Uma issue criada por estas skills não recebe etiqueta `agente:*`: `agente:pronto` aciona o despachante. Onde as duas coisas divergirem, vale o `docs/CONTRATO.md`.

## Convenções

- **Criar uma issue**: `gh issue create --title "..." --body "..."`. Use heredoc para corpo com várias linhas.
- **Ler uma issue**: `gh issue view <número> --json number,title,body,labels,comments`.
- **Listar issues**: `gh issue list --state open --json number,title,body,labels,comments --jq '[.[] | {number, title, body, labels: [.labels[].name], comments: [.comments[].body]}]'`, com os filtros `--label` e `--state` que couberem.
- **Tornar uma issue sub-issue de outra**: `gh issue create --parent <mãe> ...`, ou depois `gh issue edit <mãe> --add-sub-issue <filha>` (`gh` 2.94+). Com `gh` mais antigo: `gh api --method POST repos/<dono>/<repo>/issues/<mãe>/sub_issues -F sub_issue_id=<id-no-banco-da-filha>` (o id do banco, como em **Bloqueio** abaixo). Sem sub-issues, ponha `Part of #<mãe>` no começo do corpo da filha.
- **Bloqueio**: as **dependências nativas** de issue do GitHub, a forma canônica e visível na interface. Crie a aresta com `gh issue create --blocked-by <n>,<n> ...` ou `gh issue edit <filha> --add-blocked-by <bloqueadora>` (`gh` 2.94+). Com `gh` mais antigo: `gh api --method POST repos/<dono>/<repo>/issues/<filha>/dependencies/blocked_by -F issue_id=<id-no-banco-da-bloqueadora>`, onde o id é o **id numérico do banco** (`gh api repos/<dono>/<repo>/issues/<n> --jq .id`, _não_ o `#número` nem o `node_id`). Onde não houver dependências, use a linha `Blocked by: #<n>, #<n>` no começo do corpo da filha. Uma issue está desbloqueada quando todas as bloqueadoras estão fechadas.
- **Contar bloqueadoras abertas**: `gh api repos/<dono>/<repo>/issues/<n> --jq .issue_dependencies_summary.blocked_by` (só as abertas; 0 quer dizer que pode começar). `gh issue view <n> --json blockedBy` também lista as fechadas; filtre com `--jq '[.blockedBy.nodes[] | select(.state == "OPEN")] | length'`.
- **Comentar numa issue**: `gh issue comment <número> --body "..."`
- **Pôr / tirar etiquetas**: `gh issue edit <número> --add-label "..."` / `--remove-label "..."`
- **Fechar**: publique a explicação com `gh issue comment <número> --body "..."` e depois `gh issue close <número>`. Numa issue já fechada, `gh issue close --comment` descarta o comentário e ainda sai com 0.

O repositório vem do `git remote -v`; o `gh` faz isso sozinho dentro do clone.

Abra issues só no repositório do dono. Nunca em `mattpocock/skills` (de onde vêm as skills). Antes do primeiro `gh issue create` da sessão, confira o alvo com `gh repo view --json nameWithOwner`.

## PRs como entrada da triagem

**PRs como entrada de pedidos: não.** _(Mude para `sim` se este repositório tratar PRs de fora como pedidos de funcionalidade; o `/triage` lê esta marcação.)_

Com `sim`, os PRs passam pelas mesmas etiquetas e estados das issues, com os equivalentes `gh pr`:

- **Ler um PR**: `gh pr view <número>`, depois `gh pr view <número> --comments` (fora de um terminal, `--comments` imprime só os comentários, sem o corpo), e `gh pr diff <número>` para o diff.
- **Listar PRs de fora para triagem**: `gh api --paginate 'repos/{owner}/{repo}/pulls?state=open' --jq '.[] | select(.author_association | IN("OWNER","MEMBER","COLLABORATOR") | not) | {number, title, author: .user.login, author_association, labels: [.labels[].name]}'`.
- **Comentar / etiquetar / fechar**: `gh pr comment`, `gh pr edit --add-label`/`--remove-label`, `gh pr close`.

O GitHub usa a mesma numeração para issues e PRs, então um `#42` solto pode ser qualquer um dos dois: tente `gh pr view 42` e, se falhar, `gh issue view 42`.

## Quando uma skill diz "publish to the issue tracker"

Crie uma issue no GitHub.

## Quando uma skill diz "fetch the relevant ticket"

Leia como em **Ler uma issue** acima.

## Operações do wayfinder

Usadas pelo `/wayfinder`. O **mapa** é uma issue só, com **issues filhas** como tickets.

- **Mapa**: uma issue com a etiqueta `wayfinder:map`, com o corpo Notes / Decisions-so-far / Fog. `gh issue create --label wayfinder:map`.
- **Ticket filho**: uma issue ligada ao mapa como sub-issue do GitHub (ver **Tornar uma issue sub-issue de outra**). Sem sub-issues, ponha a filha numa lista de tarefas no corpo do mapa e `Part of #<mapa>` no começo do corpo da filha. Etiquetas: `wayfinder:<tipo>` (`research`/`prototype`/`grilling`/`task`). Ao ser assumido, o ticket fica atribuído a quem conduz.
- **Bloqueio**: ver **Bloqueio** em Convenções.
- **Fronteira**: liste as sub-issues abertas do mapa sem responsável e sem bloqueadora aberta, na ordem do mapa; a primeira ganha. `gh api --paginate repos/{owner}/{repo}/issues/<mapa>/sub_issues --jq '.[] | select(.state == "open" and (.assignees | length) == 0 and .issue_dependencies_summary.blocked_by == 0) | "#\(.number) \(.title)"'`. Sem sub-issues, leia as filhas na lista de tarefas do mapa e descarte as que têm responsável ou issue aberta na linha `Blocked by`.
- **Assumir**: `gh issue edit <n> --add-assignee @me`, a primeira escrita da sessão.
- **Resolver**: `gh issue comment <n> --body "<resposta>"`, depois `gh issue close <n>` e então um ponteiro de contexto (resumo e link) sob o título `## Decisions so far` do mapa.
