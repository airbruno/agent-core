# Contrato: resultado de uma tarefa

Fonte: `docs/CONTRATO.md`, seções "Saída: o resultado de uma tarefa", "Verificação em dois níveis", "Merge automático" e "Fichas dos agentes". Este arquivo só reorganiza o que está lá; em caso de diferença, vale o `docs/CONTRATO.md`.

## As quatro partes

O implementador devolve quatro partes:

1. **PR vinculado** à sub-issue (`Closes #N`).
2. **Resumo** do que mudou.
3. **Passos de teste.**
4. **Prova de verificação:** o resultado dos comandos de verificação (formatar, lint e testar) e a declaração explícita do que não foi verificado na sessão, por exemplo a compilação. Os comandos ficam no `config.md`.

Sem a prova de verificação ou sem a declaração do que não foi verificado, o revisor recusa de imediato, sem revisar o código: o veredito é MUDANÇAS NECESSÁRIAS, com o cabeçalho `Rodada N de 3`, e conta rodada. O que ficou de fora da sessão é coberto pela prova da feature.

## Destino do PR

Os PRs de tarefa têm como destino a branch da feature, não a principal.

## Seção "Decisões e aprendizados"

O implementador preenche a seção "Decisões e aprendizados" do PR; sem nada novo, escreve "Nada novo a registrar.", que conta como preenchida. O bibliotecário de registro só roda se a seção trouxer alguma decisão ou aprendizado; com "Nada novo a registrar.", ninguém comenta o registro na issue mãe.

## Verificação em dois níveis

- **Prova da tarefa:** o que roda na sessão do agente, com os comandos de verificação do `config.md`.
- **Prova da feature:** o resultado de um CI externo no PR final para a branch principal, quando o projeto declara um no `config.md`.

## Veredito do revisor

O revisor devolve um veredito, APROVADO ou MUDANÇAS NECESSÁRIAS, com a lista de pontos, como comentário no PR.

- Cada veredito começa com a linha `Rodada N de 3`.
- A conferência de um conflito de merge usa outro cabeçalho e não entra na conta.
- Nenhum PR é marcado como pronto sem passar pelo revisor.
- Quando o orquestrador aciona o jurídico ou o de segurança, o veredito deles também vai ao PR ("Jurídico — Rodada N de 3", "Segurança — Rodada N de 3"), e o PR só entra na branch da feature com todos os vereditos acionados aprovados. O jurídico tem um terceiro veredito, DONO DECIDE.

## Veredito do PR final

Com algum switch do merge automático ligado, o PR final precisa de vereditos próprios, por regra fixa: o revisor e o de segurança sempre; o jurídico quando algum PR de tarefa da feature teve veredito do jurídico, quando o plano traz `Jurídico: sim`, ou quando o veredito do revisor no PR final traz `Jurídico: sim` ou não traz a linha `Jurídico:`.

- O veredito começa com a linha `Revisão do PR final` (`Jurídico — Revisão do PR final`, `Segurança — Revisão do PR final`), seguida das linhas `Commit: <sha revisado>`, `Risco: baixo|médio|alto` e `Veredito: APROVADO|MUDANÇAS NECESSÁRIAS` (o jurídico também `DONO DECIDE`). O revisor acrescenta `Jurídico: sim|não`, pelos critérios do jurídico aplicados ao diff inteiro; na dúvida, sim. Não conta rodada.
- O gate lê só a linha `Veredito:`, considera todos os vereditos do commit atual e o mais restritivo vence. Sem a linha `Risco:`, o PR final é alto risco. Qualquer veredito que não seja APROVADO deixa o PR final para o dono. Um commit novo no PR final pede vereditos novos.
- Só valem comentários da conta dos agentes. Um veredito já publicado não é editado: um veredito editado conta como alto.
- `Risco: alto` quando o diff toca qualquer item da lista de alto risco; na dúvida, alto:
  - **Financeiro:** pagamento, compra, assinatura, preço, cálculo de remuneração ou de valor pago ao usuário.
  - **Dados:** apagar, migrar ou perder dados, escrita em lote em banco de produção, mudança de esquema sem compatibilidade, remoção de coleção, de campo ou de função exportada.
  - **Acesso e segredos:** autenticação, regras de acesso, segredos, sessões, permissões do aparelho, dependências novas, manifestos e lockfiles.
  - **Entrega e produção:** o que o merge dispara em produção (deploy, build de distribuição, deploys manuais), configuração de deploy, workflows e scripts que o CI executa, tarefas agendadas, pastas nativas e de build, `arquivos-de-risco` do projeto.
  - **Efeito externo sem volta:** chamadas a serviços de terceiros com efeito colateral, notificações, rede nova para fora, dado pessoal em logs.
  - **Domínio regulado e legal do projeto,** declarado no corpo do `config.md`; DONO DECIDE do jurídico; dado pessoal novo; termos e política.
  - **Lista fixa,** sem diferenciar maiúsculas e minúsculas: as pastas `**/.claude/**`, `**/.agent-core/**`, `**/.github/**`, `**/.githooks/**`, `**/.husky/**`, `**/.vscode/**`, `**/.devcontainer/**`, `**/ci_scripts/**` e a pasta de skills do projeto; os arquivos `CLAUDE.md`, `AGENTS.md`, `.mcp.json`, `.gitattributes`, `.gitmodules` e `.npmrc`, em qualquer pasta; `config.md` na raiz; e o agent-core inteiro.
- `Risco: baixo` só quando o diff toca apenas texto (`.md` ou `.txt`, sem manifestos como `requirements*.txt`, `constraints*.txt` e `CMakeLists.txt`) sem nada de alto; o resto é `Risco: médio`.
