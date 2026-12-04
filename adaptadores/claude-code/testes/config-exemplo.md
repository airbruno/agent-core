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

# Particularidades

Projeto de exemplo usado só nos testes do gerador.
