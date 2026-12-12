projeto: exemplo
plataforma: claude-code
versao-agent-core: v1
modelo-forte: opus
repositorio-de-conhecimento: airbruno/knowledge-vault
repositorio-de-skills: airbruno/claude-skills
ci-externo: xcode-cloud
comando-formatar: swiftformat .
comando-lint: swiftlint
comando-testar: swift test
branch-principal: main
arquivos-de-risco: App.xcodeproj/project.pbxproj, Package.resolved
pastas-sem-build: docs, .claude
auto-merge: nao
caminhos-texto: docs/
caminhos-financeiro: Sources/Pagamentos/**
caminhos-dependencias: Package.resolved
auto-merge-horario: 09:00-18:00 UTC-3

# Particularidades

Projeto de exemplo usado só nos testes do gerador.
