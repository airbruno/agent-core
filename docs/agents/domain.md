# Documentação do domínio

Como as skills do Matt Pocock devem usar a documentação do domínio deste repositório ao explorar o código. O agent-core tem um contexto só e já tem onde guardar vocabulário e decisões: as skills usam esses lugares, e não criam `GLOSSARY.md`, `GLOSSARY-MAP.md` nem `docs/adr/`.

## Antes de explorar, leia

- **O glossário**: a seção "Vocabulário" do `docs/CONTRATO.md`. Ela faz o papel do `GLOSSARY.md`.
- **As regras**: o resto do `docs/CONTRATO.md`, a fonte da verdade do projeto, e o `fichas/ESQUEMA.md`, que fecha os verbos e os alvos de permissão das fichas.
- **As decisões**: ficam no vault, o repositório de conhecimento descrito no `docs/CONTRATO.md` (notas de decisões, bugs e padrões). Leia as notas que tocam a área em que vai mexer, quando o vault estiver ao alcance; se não estiver, siga em silêncio.

## Use o vocabulário do contrato

Quando o texto nomear um conceito do domínio (título de issue, proposta de refatoração, hipótese, nome de teste), use o termo como está definido no "Vocabulário" do `docs/CONTRATO.md`. Não troque por sinônimos.

Se o conceito ainda não estiver lá, é um sinal: ou a linguagem está sendo inventada (reconsidere) ou falta um termo de verdade. Um termo novo entra no "Vocabulário" do `docs/CONTRATO.md`, por PR, nunca num `GLOSSARY.md` à parte. Quando o `/domain-modeling` (pelo `/grill-with-docs` ou pelo `/improve-codebase-architecture`) resolver um termo, é lá que ele vai.

## Decisões vão para o vault, não para ADRs

Este repositório não usa `docs/adr/`. Uma decisão que o `/domain-modeling` ou outra skill registraria como ADR vai na seção "Decisões e aprendizados" do PR, de onde o bibliotecário de registro a grava no vault, como manda o `docs/CONTRATO.md`. Se a decisão muda uma regra, a regra muda também no `docs/CONTRATO.md`, no mesmo PR.

## Aponte os conflitos

Se o seu resultado contradiz o `docs/CONTRATO.md` ou uma decisão do vault, diga isso abertamente em vez de passar por cima:

> _Contradiz a seção "Merge automático" do CONTRATO, mas vale reabrir porque…_

Onde o contrato estiver em aberto, pergunte ao dono do projeto.
