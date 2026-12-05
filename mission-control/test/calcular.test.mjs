import { test } from 'node:test';
import assert from 'node:assert/strict';
import { montar, secao, contarNaoVerificados, classificarAcao } from '../src/calcular.mjs';
import { lerCabecalhoConfig } from '../src/coletar.mjs';
import { validar } from '../src/dados.mjs';

const dt = (dia, hora = 12) => new Date(Date.UTC(2026, 11, dia, hora));
const FIM = dt(4, 18);

const issue = (numero, corpo, { aberta = true, criada = 1, fechada = null, etiquetas = [] } = {}) => ({
  numero, titulo: `Issue ${numero}`, corpo, aberta, criada: dt(criada), fechada: fechada ? dt(fechada) : null,
  atualizada: dt(4), etiquetas, link: `https://github.com/airbruno/x/issues/${numero}`, atribuidos: [],
});
const pr = (numero, corpo, base, { aberto = false, mesclado = null, titulo = null } = {}) => ({
  numero, titulo: titulo ?? `PR ${numero}`, corpo, aberto, criado: dt(2), mesclado: mesclado ? dt(mesclado) : null,
  base, sha: `sha${numero}`, link: `https://github.com/airbruno/x/pull/${numero}`, tipo: base === 'main' ? 'final' : 'tarefa',
  autor: 'agente', rascunho: false, atribuidos: [], revisores: [],
});

const MAE = `## Sua vez
- Fazer merge do PR final [#7](https://github.com/airbruno/x/pull/7)

## Objetivo
Algo.

## Tarefas
- #3 lógica
- #4 tela

## Execuções
- Execução: bibliotecario-de-consulta
- Execução: revisor-de-plano
`;
const TAREFA = '## Contexto\nx\n\n## Critério de pronto\ny\n';
const PR_TAREFA = `Closes #3

## Prova de verificação
- **Testar:** 10 passaram
- **Não verificado na sessão:** a tela no navegador; o build nativo
`;

const projeto = () => ({
  id: 'teste', repo: 'airbruno/x', cfg: { 'branch-principal': 'main', 'ci-externo': 'xcode-cloud' },
  issues: [
    issue(2, MAE, { criada: 1 }),
    issue(3, TAREFA, { aberta: false, criada: 2, fechada: 3 }),
    issue(4, TAREFA, { criada: 2, etiquetas: ['agente:bloqueada'] }),
    issue(5, `${TAREFA}\nTentativa 1 de 2\n`, { criada: 3 }),
  ],
  prs: [
    pr(6, PR_TAREFA, 'feature/2-x', { mesclado: 3 }),
    pr(7, 'Feature #2', 'main', { aberto: true, titulo: 'Feature #2: x' }),
    pr(8, 'Closes #4\n\n## Prova de verificação\n- Lint ok', 'feature/2-x', { aberto: true }),
  ],
  comentarios: {
    6: [{ corpo: 'Rodada 1 de 3\nMUDANÇAS NECESSÁRIAS', criado: dt(3, 9) }, { corpo: 'Rodada 2 de 3\nAPROVADO', criado: dt(3, 10) }],
    4: [{ corpo: 'Bloqueada.\nMotivo: 2', criado: dt(3) }],
    2: [{ corpo: 'AJUSTES NECESSÁRIOS\n- ponto', criado: dt(2) }, { corpo: 'Execução: implementador', criado: dt(2) }],
  },
  eventos: { 7: [{ evento: 'assigned', criado: dt(4), atribuido: 'airbruno' }], 2: [{ evento: 'assigned', criado: dt(2), atribuido: 'airbruno' }] },
  checks: { 7: [{ app: 'xcode-cloud', estado: 'in_progress', conclusao: null }, { app: 'github-actions', estado: 'completed', conclusao: 'success' }] },
});

const metrica = (doc, escopo, grupo, id) => doc.escopos[escopo].metricas[grupo].find((m) => m.id === id);
const notas = [{ arquivo: 'teste/decisao.md', mesclado: dt(3) }, { arquivo: 'outro/x.md', mesclado: dt(3) }];

test('marcadores: seção, config e itens não verificados', () => {
  assert.match(secao(MAE, 'Tarefas'), /#3/);
  assert.equal(lerCabecalhoConfig('projeto: x\nversao-agent-core: v3\n\n# corpo: y')['versao-agent-core'], 'v3');
  assert.equal(contarNaoVerificados(PR_TAREFA), 2);
  assert.equal(contarNaoVerificados('**Não verificado na sessão:** nada'), 0);
  assert.equal(contarNaoVerificados('sem a linha'), null);
  assert.equal(classificarAcao('Retomar esta feature'), 'retomar-feature');
});

test('documento: raiz, projetos e escopos', () => {
  const { doc } = montar([projeto()], notas, FIM, FIM, 'airbruno');
  assert.deepEqual(doc.periodo, { inicio: '2026-11-28', fim: '2026-12-04' });
  assert.deepEqual(doc.projetos, [{ id: 'teste', nome: 'teste' }]);
  assert.deepEqual(Object.keys(doc.escopos).sort(), ['geral', 'teste']);
  assert.equal(doc.geradoEm, '2026-12-04T18:00:00Z');
  assert.deepEqual(validar(doc), []);
});

test('métricas de um projeto', () => {
  const { doc } = montar([projeto()], notas, FIM, FIM, 'airbruno');
  const v = (g, id, e = 'teste') => metrica(doc, e, g, id).valor;
  assert.equal(v('vazao', 'prs-tarefa-por-dia'), 0.1);
  assert.equal(v('vazao', 'ciclo-tarefa'), 24);
  assert.equal(v('qualidade', 'rodadas-por-pr'), 2);
  assert.equal(v('qualidade', 'aprovados-de-primeira'), 0);
  const bloq = metrica(doc, 'teste', 'qualidade', 'tarefas-bloqueadas');
  assert.equal(bloq.valor, 0.33);
  assert.deepEqual(bloq.detalhe, [{ rotulo: '2', valor: 1 }]);
  assert.equal(v('qualidade', 'falhas-prova-feature'), 1);
  assert.equal(v('qualidade', 'nao-verificados-por-pr'), 2);
  assert.equal(v('planejamento', 'ajustes-revisor-de-plano'), 1);
  assert.equal(v('atencao', 'chamadas-por-feature'), 2);
  assert.equal(v('saude', 'execucoes-por-feature'), 3);
  assert.equal(v('saude', 'ci-externo-por-feature'), 1);
  assert.equal(v('conhecimento', 'notas-criadas'), 1);
  assert.equal(v('conhecimento', 'notas-criadas', 'geral'), 1);
  assert.equal(v('planejamento', 'conflitos-por-feature'), null);
});

test('listas de um projeto', () => {
  const { doc } = montar([projeto()], notas, FIM, FIM, 'airbruno');
  const e = doc.escopos.teste;
  assert.deepEqual(new Set(e.quebrou.map((q) => q.tipo)), new Set(['prova-falhou', 'tarefa-bloqueada']));
  assert.equal(e.features[0].feitas, 1);
  assert.equal(e.features[0].total, 2);
  assert.equal(e.features[0].estado, 'bloqueada');
  assert.equal(e.suaVez[0].acao, 'fazer-merge');
  assert.equal(e.suaVez[0].link, 'https://github.com/airbruno/x/pull/7');
  const prs = Object.fromEntries(e.prs.map((p) => [p.numero, p]));
  assert.equal(prs[7].estado, 'prova-pendente');
  assert.equal(prs[8].estado, 'em-revisao');
  assert.equal(e.agentes.find((a) => a.agente === 'orquestrador').estado, 'esperando-ci');
  assert.deepEqual(e.issues, [{ projeto: 'teste', pronto: 0, emAndamento: 0, revisao: 0, aguardandoMerge: 0, bloqueada: 1 }]);
});

test('bloqueada sem motivo vira aviso e sai de "o que quebrou"', () => {
  const p = projeto();
  delete p.comentarios[4];
  const { doc, avisos } = montar([p], [], FIM, FIM, 'airbruno');
  assert.ok(!doc.escopos.teste.quebrou.some((q) => q.tipo === 'tarefa-bloqueada'));
  assert.equal(avisos.length, 1);
});

test('fora do período não conta; sem projeto com CI externo a métrica fica sem dados', () => {
  const p = projeto();
  p.cfg = { 'branch-principal': 'main' };
  p.prs[0].mesclado = new Date(Date.UTC(2026, 10, 20));
  const { doc } = montar([p], [], FIM, FIM, 'airbruno');
  assert.equal(metrica(doc, 'teste', 'vazao', 'prs-tarefa-por-dia').valor, 0);
  assert.equal(metrica(doc, 'teste', 'saude', 'ci-externo-por-feature').valor, null);
});

test('o escopo geral soma os projetos', () => {
  const a = projeto();
  const b = { ...projeto(), id: 'outro', repo: 'airbruno/y' };
  const { doc } = montar([a, b], [], FIM, FIM, 'airbruno');
  assert.equal(doc.escopos.geral.features.length, 2);
  assert.equal(doc.escopos.geral.issues.length, 2);
  assert.equal(metrica(doc, 'geral', 'saude', 'execucoes-por-projeto').valor, 6);
  assert.deepEqual(validar(doc), []);
});

test('métricas de CI: Actions e CI externo, só execuções concluídas no período', () => {
  const p = projeto();
  const run = (id, conclusao, pr, criado = 3) => ({ id, nome: 'CI', estado: 'completed', conclusao, sha: `s${id}`, ramo: 'b', pr, criado: dt(criado), link: `https://github.com/airbruno/x/actions/runs/${id}` });
  const antes = new Date(Date.UTC(2026, 10, 20));
  p.runs = [run(1, 'failure', 8), run(2, 'failure', 8), run(3, 'success', 8), run(4, 'cancelled', 8), run(5, 'success', 6), { ...run(6, 'failure', 6), criado: antes }, run(7, 'timed_out', null)];
  p.checks[7] = [{ app: 'xcode-cloud', estado: 'completed', conclusao: 'failure' }, { app: 'github-actions', estado: 'completed', conclusao: 'failure' }];
  const { doc } = montar([p], [], FIM, FIM, 'airbruno');
  const v = (id) => metrica(doc, 'teste', 'saude', id);
  assert.equal(v('execucoes-ci-com-falha').valor, 4); // 2 + timed_out + xcode-cloud; a falha de novembro fica fora
  assert.deepEqual(v('execucoes-ci-com-falha').detalhe, [{ rotulo: 'teste', valor: 4 }]);
  assert.equal(v('taxa-falha-ci').valor, 0.67); // 4 falhas em 6 concluídas
  assert.equal(v('prs-com-falha-de-ci').valor, 3); // PR 8, sha da execução sem PR e PR 7
});

test('sem execuções, as falhas de CI ficam em zero e a taxa sem dados', () => {
  const { doc } = montar([projeto()], [], FIM, FIM, 'airbruno');
  assert.equal(metrica(doc, 'teste', 'saude', 'execucoes-ci-com-falha').valor, 0);
  assert.equal(metrica(doc, 'teste', 'saude', 'taxa-falha-ci').valor, null);
});

test('espera por você: derivados, sem repetir o bloco "Sua vez"', () => {
  const p = projeto();
  p.prs[1].atribuidos = ['airbruno'];                       // o PR final #7 já está no bloco
  p.prs.push({ ...pr(9, 'x', 'feature/2-x', { aberto: true }), revisores: ['airbruno'] });
  p.prs.push({ ...pr(10, 'x', 'feature/2-x', { aberto: true }), autor: 'airbruno' });
  p.reviews = { 10: [{ usuario: 'rev', estado: 'CHANGES_REQUESTED', quando: dt(3) }] };
  p.issues.push({ ...issue(11, 'algo'), atribuidos: ['airbruno'] });
  p.aguardando = [{ id: 5, nome: 'Deploy', estado: 'waiting', conclusao: null, sha: 's', ramo: 'main', pr: null, criado: dt(4), link: 'https://github.com/airbruno/x/actions/runs/5' }];
  const { doc } = montar([p], [], FIM, FIM, 'airbruno');
  const vez = doc.escopos.teste.suaVez;
  const por = (acao) => vez.filter((v) => v.acao === acao);
  assert.equal(por('fazer-merge').length, 1);               // o do bloco; o derivado não repete
  assert.equal(por('revisar').length, 2);                   // PR #9 (revisor) e issue #11 (atribuída)
  assert.equal(por('responder-revisao')[0].titulo, 'Responder à revisão do PR #10');
  assert.equal(por('aprovar-execucao')[0].link, 'https://github.com/airbruno/x/actions/runs/5');
  assert.equal(por('destravar-tarefa').length, 1);          // tarefa #4 bloqueada, uma vez só
  assert.deepEqual(validar(doc), []);
});

test('review dispensado ou aprovado depois não pede resposta', () => {
  const p = projeto();
  p.prs.push({ ...pr(10, 'x', 'feature/2-x', { aberto: true }), autor: 'airbruno' });
  p.reviews = { 10: [{ usuario: 'rev', estado: 'CHANGES_REQUESTED', quando: dt(3) }, { usuario: 'rev', estado: 'APPROVED', quando: dt(4) }] };
  const { doc } = montar([p], [], FIM, FIM, 'airbruno');
  assert.equal(doc.escopos.teste.suaVez.filter((v) => v.acao === 'responder-revisao').length, 0);
});
