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
- `.claude/settings.json`: o gancho de bloqueio (PreToolUse), o do vault (SessionStart) e duas regras `permissions.deny` contra o envio direto para a branch principal. O resto do arquivo é preservado.
- `.gitignore`: acrescenta `.agent-core/` e `.vault/` quando faltam.
- Os bibliotecários recebem, no arquivo de agente, onde fica a cópia do vault e como atualizá-la.
- `.claude/agent-core.json`: a tabela de modelos aplicada e, por agente, as ferramentas, as negadas e as negações que valem só pela regra escrita.

## Tradução das permissões

- Cada ação no GitHub recebe a ferramenta do servidor MCP do GitHub (`mcp__github__*`, com o servidor registrado como `github`) e o Bash, para usar o `gh` quando o servidor não existir.
- Consequência: todos os agentes que tocam o GitHub têm o Bash, e o Bash não distingue comentar de etiquetar. A lista de ferramentas é a primeira barreira, não a única.
- Uma negação sem ferramenta própria (por exemplo, `escrever: outras-issues`) vale só pela regra escrita na ficha e aparece em `negacoes-so-por-regra` no `agent-core.json`.

## Gancho de bloqueio

Vale para a sessão principal e para os subagentes. Bloqueia:

- merge de PR cuja branch de destino é a principal, pelo `gh pr merge` ou pela ferramenta MCP;
- merge feito por um agente cuja ficha não tem `fazer-merge`;
- merge pela API do GitHub (`gh api .../merge`), cuja branch de destino o gancho não confere;
- `git push` para a branch principal, inclusive `--all`, `--mirror` e `HEAD` estando nela.

Na dúvida (sem conseguir ler o comando ou confirmar a branch de destino), bloqueia. Não é uma fronteira de segurança: a proteção de branch no GitHub continua sendo a barreira definitiva.

## Testes

```bash
python3 -m unittest discover -s adaptadores/claude-code/testes -t adaptadores/claude-code/testes
```
