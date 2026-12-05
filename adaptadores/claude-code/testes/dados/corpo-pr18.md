Closes #11

Parte de #9 (merge automático do PR final com parecer positivo). Tarefa 2 de 7.

## Resumo
O gancho `bloqueio-principal.py` fecha as brechas que a revisão do plano (#9) encontrou:
- Vê o Bash e toda ferramenta MCP, com o matcher `Bash|mcp__.*` gerado pelo `gerar.py`.
- Bloqueia as mutations GraphQL de merge, auto-merge, fila, refs, etiquetas e proteção.
- Bloqueia a escrita na principal pela API REST (`contents`, `git/refs`, `branches`, `rulesets`).
- Bloqueia a troca da base de um PR para a principal (`gh pr edit`, `PATCH pulls`, MCP `update_pull_request`).
- Bloqueia a escrita de arquivo na principal pelas ferramentas MCP.
- Bloqueia a remoção ou edição de etiqueta com `risco` ou `segurar` no nome (gh, REST, MCP).
- Bloqueia curl, wget e interpretadores na API do GitHub, e o token do GitHub fora do `gh`.
- Pega o merge escondido em `xargs`, `eval`, `$(...)`, crases, `bash -c`, palavras-chave, prefixos, aliases do bash, do gh e do git, e scripts de shell.

O comando passa a ser lido como o shell lê: aspas, `$'...'`, separadores, redireções e heredoc. O que não dá para ler passa por uma varredura de palavras e bloqueia se parecer perigoso, com o motivo em português. **O gancho só restringe; não libera merge nenhum.** O caminho que libera é a #14. A seção do adaptador em `docs/CONTRATO.md` e o README do adaptador descrevem o comportamento novo e o que fica de fora.

**Risco alto:** o gancho é o que impede o merge na principal. Só o dono mescla.

## Passos de teste
1. `python3 -m unittest discover -s adaptadores/claude-code/testes -t adaptadores/claude-code/testes`
2. `cd mission-control && node --test`
3. Opcional: `echo '{"tool_name":"mcp__github__update_pull_request","tool_input":{"owner":"a","repo":"b","pullNumber":10,"base":"main"}}' | python3 adaptadores/claude-code/bloqueio-principal.py --branch-principal main --podem-mesclar orquestrador` deve sair com código 2 e o motivo.

## Prova de verificação
- **Testes do adaptador:** `Ran 57 tests` / `OK` (eram 33; os antigos não mudaram).
- **Mission Control:** 75 de 75 passaram.
- Os testes novos contra o gancho anterior: `FAILED (failures=16)`, todos nas classes `TestBrecha*`; os do gerador com o `gerar.py` anterior: 1 falha e 1 erro.
- Sondagem extra, só de avaliação: 89 comandos de contorno e de uso comum, 0 divergências.
- **Formatar e lint:** o agent-core não declara comando para eles.

## Não verificado na sessão
- O gancho rodando de verdade dentro do Claude Code num projeto gerado: o matcher `mcp__.*` disparando para as ferramentas MCP e o tempo por chamada no uso real.
- As chamadas reais ao `gh` e ao `git` (`gh issue view --json labels`, `git rev-parse @{push}`); nos testes, esses resolvedores são falsos.
- Proteção de branch no GitHub.

## O que não foi fechado (declarado no README do adaptador)
Script em arquivo rodado por interpretador ou outra ferramenta (`python3 x.py`, `node x.js`, `npm run`, `make`) e programa que use o token já presente no ambiente; comando ofuscado (base64 mandado a um interpretador); configuração do Git ou do `gh` feita antes da sessão; API de GitHub Enterprise em outro host; o merge depois de ativado, se o PR mudar depois; endpoints REST de configuração do repositório (`PATCH repos/o/r`, ex.: `allow_auto_merge`). A barreira definitiva continua sendo a proteção de branch no GitHub.

## Decisões e aprendizados
- Um tokenizador próprio, que respeita aspas, `$'...'`, redireções e heredoc, fecha de uma vez as brechas que a divisão por regex e `shlex` deixavam passar.
- `gh` e `git` são procurados em qualquer posição do comando; fora da cabeça o comando é "opaco" e merge, edição, etiqueta, `api` e `push` bloqueiam. Comando desconhecido do `gh` só bloqueia na cabeça, para não pegar `grep gh` e `which gh`.
- `issue_write` por MCP substitui o conjunto de etiquetas inteiro: o gancho lê as etiquetas atuais e bloqueia só se uma de risco sumir; se não der para ler, bloqueia.
- Varredura de palavras só no que não dá para ler (código de interpretador, variável, entrada padrão de shell); fora de `bash -c` literal e de corpo de PR, para evitar falso positivo. Falso positivo conhecido: corpo de PR ou comentário que cita uma mutation junto da palavra `graphql` é bloqueado; usar `--body-file`.
- curl e afins: toda escrita na API do GitHub fora do `gh` é bloqueada, sem classificar o endpoint; os agentes usam o `gh`, que o gancho confere.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_013oV2FH7T8iSB5R1TDjJ6FC
