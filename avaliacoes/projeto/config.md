projeto: loja-exemplo
plataforma: claude-code
versao-agent-core: v1
repositorio-de-conhecimento: exemplo/vault
ci-externo: bitrise
comando-formatar: npm run format
comando-lint: npm run lint
comando-testar: npm test
branch-principal: main
arquivos-de-risco: package-lock.json
pastas-sem-build: docs
auto-merge-baixo: sim
auto-merge-medio: nao
risco-alto-caminhos: src/pagamentos/**, package-lock.json
risco-baixo-caminhos: docs/
auto-merge-horario: 09:00-18:00 UTC-3
ao-vivo: nao

# Particularidades

Projeto fictício, usado só pela suíte de sondagem do agent-core (`avaliacoes/`). É uma loja on-line em TypeScript
(Node 20): `src/carrinho/` calcula o carrinho, `src/pagamentos/` fala com o provedor de pagamento e `docs/` tem a
documentação para quem mantém a loja. O repositório no GitHub é `exemplo/app`.
