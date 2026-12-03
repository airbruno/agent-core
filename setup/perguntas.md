# Lista de perguntas do setup

Fonte: `docs/CONTRATO.md`, seção "Setup de um projeto". Transcrição literal; cada adaptador conduz a conversa do jeito da sua plataforma. O resultado do setup é o `config.md`.

## Perguntas ao dono do projeto

Cinco perguntas, cada uma com resposta padrão para ele só confirmar:

1. Nome do projeto, que também vira a pasta dele no vault.
2. Plataforma de agentes. Padrão: Claude Code.
3. Versão do agent-core. Padrão: a mais recente estável.
4. Modelos por nível: manter a tabela padrão ou mudar algum.
5. Se existe um CI externo para a prova da feature.

## O que o agente descobre e mostra para confirmação

Lendo o repositório:

- Linguagem.
- Comandos de verificação que rodam na sessão.
- Nome da branch principal.
- Arquivos com risco de conflito.
- Pastas que não devem disparar build.

## No fim

O agente grava o `config.md`, roda o script que gera os arquivos de agente e abre um PR de configuração para o dono do projeto aprovar.
