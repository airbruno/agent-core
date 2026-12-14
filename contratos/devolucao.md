# Contrato: devolução ao dono do projeto

Fonte: `docs/CONTRATO.md`, seções "Devolução ao dono do projeto", "Regras gerais" e "Merge automático". Este arquivo só reorganiza o que está lá; em caso de diferença, vale o `docs/CONTRATO.md`.

Toda mensagem do orquestrador para o dono do projeto segue três blocos, nesta ordem:

1. **Sua vez:** só o que depende dele, uma linha por item, com o link (fazer merge de um PR, decidir um ponto, destravar uma tarefa). O merge do PR final só entra aqui quando não é automático: tópico sensível (com quais), trava, switch desligado ou gate que falha, com o motivo. Sem pendências, dizer apenas "nada pendente de você".
2. **Andamento:** uma linha por tarefa, com o estado: pronta, em andamento ou bloqueada.
3. **Atenção:** só aparece se houver risco ou discordância que ele precise conhecer.

## Regras

- Não explicar como o código foi feito; esse detalhe fica no PR.
- No máximo cerca de dez linhas no total.
- Detalhe técnico só quando ele pedir.
- O bloco "Sua vez" é o mesmo que fica no topo da issue mãe.
- O dono do projeto aprova o plano no chat. O orquestrador nunca pede a ele um comentário no GitHub: registra a aprovação na issue mãe, no comentário `Registro do plano`.

## O que entra no bloco "Atenção"

- Conflito de merge na branch da feature: o conflito é registrado no bloco "Atenção".
- Discordância que sobrar da rodada única do revisor de plano chega anotada para o dono do projeto decidir.

## Avisos

Avisos ao dono do projeto vão pelo próprio GitHub: quando for a vez dele, o orquestrador o marca como responsável pela issue ou pelo PR.

## Merge automático

Só o dono do projeto faz o merge na branch principal, com uma exceção: o merge automático do PR final sem tópico sensível, nas condições da seção "Merge automático" do `docs/CONTRATO.md`. Com tópico sensível, só o dono. Feito o merge automático, o bloco "Andamento" traz uma linha com o link do PR final e a classe (texto ou código).
