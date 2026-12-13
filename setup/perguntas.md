# Lista de perguntas do setup

Fonte: `docs/CONTRATO.md`, seção "Setup de um projeto". Transcrição literal; cada adaptador conduz a conversa do jeito da sua plataforma. O resultado do setup é o `config.md`.

## Perguntas ao dono do projeto

Sete perguntas, cada uma com resposta padrão para ele só confirmar:

1. Nome do projeto, que também vira a pasta dele no vault.
2. Plataforma de agentes. Padrão: Claude Code.
3. Versão do agent-core. Padrão: a mais recente estável.
4. Modelos por nível: manter a tabela padrão ou mudar algum.
5. Se existe um CI externo para a prova da feature.
6. Merge automático do PR final, com o parecer positivo dos revisores: não, só baixo risco, ou baixo e médio risco. Padrão: não. Alto risco sempre espera o dono do projeto.
7. Aviso ao dono no Telegram e no GitHub quando o trabalho passa a depender dele: sim ou não. Padrão: sim. Sim exige a conta dos agentes e os segredos do bot no projeto (seção "Aviso ao dono").

## O que o agente descobre e mostra para confirmação

Lendo o repositório:

- Linguagem.
- Comandos de verificação que rodam na sessão.
- Nome da branch principal.
- Arquivos com risco de conflito.
- Pastas que não devem disparar build.
- Com o merge automático ligado na pergunta 6: os caminhos de alto risco (o que o merge dispara em produção, financeiro, dados, acesso, regulado) e os de baixo risco. O agente não pergunta o horário: `auto-merge-horario` fica sem uso, e sem ele não há restrição de horário.

## No fim

O agente grava o `config.md` (com a resposta da pergunta 6 nos campos `auto-merge-baixo` e `auto-merge-medio`, e a da pergunta 7 no campo `aviso-dono`), roda o script que gera os arquivos de agente e abre um PR de configuração para o dono do projeto aprovar.

Com `aviso-dono: sim`, o dono liga o Telegram na máquina dele com `python3 adaptadores/avisos/configurar.py <pasta-do-projeto>`, do agent-core: o script acha o chat do bot e grava os segredos no projeto. O agente do setup nunca pede nem vê o token do bot.
