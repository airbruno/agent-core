# Plano de implementação

A implementação acontece em sessões do Claude Code nos repositórios, na ordem abaixo. Cada passo termina em um PR para o Bruno aprovar. O que está sendo implementado é o CONTRATO.md.

## Passos

1. **agent-core:** criar o repositório com pastas para as sete fichas neutras, os contratos (issue mãe, sub-issue, resultado, devolução ao dono do projeto), o adaptador do Claude Code e a lista de perguntas do setup. Marcar a versão 1.
2. **Script gerador do adaptador:** lê as fichas e o `config.md` do projeto e gera os arquivos de agente, a tabela de modelos aplicada e a regra de bloqueio de merge na branch principal.
3. **template-repository:** vira o esqueleto inicial, com o `config.md`, o gancho de início de sessão que puxa o agent-core na versão marcada e os modelos de issue.
4. **Repositório de teste:** pequeno, com uma feature de exemplo que percorre o fluxo do pedido até o PR. Junto com este passo, o teste do Claude Duet (abaixo).
5. **Logbook:** rodar o setup e aplicar os ajustes específicos dele (abaixo).
6. **Métricas e Mission Control:** o painel web que lê o GitHub ao vivo e calcula as métricas no aparelho. Dividido em duas partes:
   - **6a. Painel (feito):** o Mission Control em `mission-control/`, lendo um `metricas.json` de exemplo no formato de `mission-control/ESQUEMA.md`.
   - **6b. Métricas ao vivo (feito):** o painel coleta e calcula (`coletar.mjs`, `calcular.mjs`) direto do GitHub, com ETag e atualização a cada 15 a 60 segundos. Substitui o script diário e o repositório privado `mission-control-dados`. Evolução prevista: relé de webhooks com SSE, trocando só a fonte em `vivo.mjs`.

## Teste do Claude Duet

No repositório de teste, enviar um pedido ao Duet por mensagem e conferir três coisas:

- Se ele repassa o pedido à sessão do orquestrador no Claude Code.
- Se avisa o Bruno quando for a vez dele.
- Se consegue acompanhar o GitHub.

Só depois disso o Duet entra no fluxo dos projetos reais.

## Fork do despachante

O despachante entrou como opção por projeto (`despachante: sim` no `config.md`), sem fork: um agente de nível rápido no Claude Managed Agents, preso a uma tabela fixa de disparo, acionado pelo GitHub Actions a cada evento. Cada agente acionado roda numa sessão própria do Claude Code no Actions. As regras estão no `docs/CONTRATO.md`, seção "Despachante"; os arquivos, em `adaptadores/managed-agents/`.

## Ordem decidida para o hub sempre ligado

1. Implementar o agent-core e o adaptador do Claude Code. Feito.
2. Despachante no Claude Managed Agents, com o GitHub Actions como campainha (decisão do dono, dezembro de 2026: o teste do Claude Duet como despachante foi pulado). Implementado em `adaptadores/managed-agents/`; falta o primeiro teste real.
3. O Claude Duet fica como alternativa de porta de entrada, não como pré-requisito. Um hub próprio (VPS, OpenMausBot) só se o despachante falhar.

A compilação local no Mac pode ser testada isolada, só com o aplicativo no Mac e sem VPS, antes de qualquer decisão sobre servidor.

## Ajustes específicos do Logbook

- Adotar a branch por feature: uma build de TestFlight por feature, em vez de uma por tarefa.
- Criar no Xcode Cloud um fluxo leve de teste, só com testes unitários e um simulador, que roda no PR para a branch principal. Ele compila e testa, sem gerar pacote de distribuição, e é a prova da feature.
- Manter a build de TestFlight só no merge para a branch principal.
- Aplicar o filtro por arquivos, para que mudança só em documentação ou em configuração de agentes não dispare build (a confirmar no Xcode Cloud).
- No `config.md`: `ci-externo: xcode-cloud`.
- Confirmar quais comandos de verificação rodam na sessão em Linux: formatar, lint e os testes da lógica pura. A compilação fica declarada como não verificada na sessão.
- Verificar no primeiro teste real quanto do erro do Xcode Cloud o agente consegue ler pelo GitHub.
