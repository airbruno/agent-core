# Variante `enxuta`

Hipótese: os três agentes que publicam veredito carregam contratos que não usam. O `revisor`, o `juridico` e o
`seguranca` recebem hoje o texto inteiro de `contratos/resultado.md`, `contratos/sub-issue.md` e
`contratos/issue-mae.md`, cerca de 12 mil caracteres. Os formatos de veredito (de tarefa e do PR final) estão todos no
`resultado.md`.

Nesta variante:

- o `revisor` fica com `resultado.md` e `sub-issue.md`, de onde vem o critério de pronto que ele confere, e perde o
  `issue-mae.md`;
- o `juridico` e o `seguranca` ficam só com o `resultado.md`.

As trocas estão em `trocas.json` e se aplicam sobre as fichas atuais. Se uma ficha mudar e a troca não se aplicar
mais, a montagem falha (`test_variantes_existentes_montam`), em vez de medir uma variante velha.

Para medir, rode as sondas das três fichas nas duas variantes, com a mesma configuração, e compare a taxa de acerto e
o custo:

```bash
python3 avaliacoes/rodar.py --ficha revisor --ficha juridico --ficha seguranca --saida avaliacoes/resultados/atual
```

```bash
python3 avaliacoes/rodar.py --variante enxuta --ficha revisor --ficha juridico --ficha seguranca --comparar avaliacoes/resultados/atual/resumo.json
```

A variante só vira ficha se a taxa não cair além da tolerância da comparação e o custo cair. Mudar as fichas é mudar o
contrato: o PR leva as fichas e o `docs/CONTRATO.md` juntos.
