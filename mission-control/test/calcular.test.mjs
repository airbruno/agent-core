import { test } from 'node:test';
import assert from 'node:assert/strict';
import { montar, secao, contarNaoVerificados, classificarAcao, maeDoFinal, percentil, agentesDaExecucao, agentesDoProjeto } from '../src/calcular.mjs';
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

const metrica = (doc, escopo, _grupo, id) => Object.values(doc.escopos[escopo].metricas).flat().find((m) => m.id === id);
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
  // janela móvel de 7 x 24 h até 4/12 18h UTC; a anterior vai até 27/11 18h
  assert.deepEqual(doc.periodo, { inicio: '2026-11-27', fim: '2026-12-04', dias: 7, anterior: { inicio: '2026-11-20', fim: '2026-11-27' } });
  assert.equal(doc.esquema, 2);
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
  assert.equal(v('retrabalho', 'taxa-de-correcao'), 0.33); // 1 tarefa de correção em 3
  assert.equal(v('qualidade', 'nao-verificados-por-pr'), 2);
  assert.equal(v('planejamento', 'ajustes-revisor-de-plano'), 1);
  assert.equal(v('atencao', 'chamadas-por-feature'), 2);
  assert.equal(v('saude', 'execucoes-por-feature'), 3);
  assert.equal(v('saude', 'ci-externo-por-feature'), 1);
  assert.equal(v('conhecimento', 'notas-criadas'), 1);
  assert.equal(v('conhecimento', 'notas-criadas', 'geral'), 2); // o geral conta o vault inteiro; o projeto, só a sua pasta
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
  assert.deepEqual(e.issues, [{ projeto: 'teste', pronto: 0, emAndamento: 0, revisao: 0, aguardandoMerge: 0, bloqueada: 1, paradaHa: { bloqueada: 6 } }]);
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
  p.checks[7] = [{ app: 'xcode-cloud', estado: 'completed', conclusao: 'failure', concluido: dt(3) }, { app: 'github-actions', estado: 'completed', conclusao: 'failure', concluido: dt(3) }];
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

test('v2 dependência: autonomia, intervenções, parcela de espera e fila com idade', () => {
  const { doc } = montar([projeto()], notas, FIM, FIM, 'airbruno');
  const v = (id) => metrica(doc, 'teste', null, id).valor;
  assert.equal(v('chamadas-por-feature'), 2);          // 2 marcações na feature #2
  assert.equal(v('autonomia'), 1);                      // 2 toques = só os previstos
  assert.equal(v('intervencoes-nao-previstas'), 0);
  assert.equal(v('fila-sua-vez'), doc.escopos.teste.suaVez.length);
  const antigo = metrica(doc, 'teste', null, 'item-mais-antigo');
  assert.ok(antigo.valor > 0);                          // o item do bloco tem `desde`
  assert.ok(doc.escopos.teste.suaVez.every((i) => i.desde));
});

test('v2 dependência: marcações extras viram intervenções não previstas', () => {
  const p = projeto();
  p.eventos[2].push({ evento: 'assigned', criado: dt(3), atribuido: 'airbruno' }, { evento: 'assigned', criado: dt(3, 20), atribuido: 'airbruno' });
  const { doc } = montar([p], notas, FIM, FIM, 'airbruno');
  assert.equal(metrica(doc, 'teste', null, 'chamadas-por-feature').valor, 4);
  assert.equal(metrica(doc, 'teste', null, 'intervencoes-nao-previstas').valor, 2);
  assert.equal(metrica(doc, 'teste', null, 'autonomia').valor, 0);
});

test('v2 dependência: parcela do lead time esperando por você', () => {
  const p = projeto();
  p.prs[1] = { ...pr(7, 'Feature #2', 'main', { mesclado: 4, titulo: 'Feature #2: x' }) }; // merge em 4/12 12h
  const { doc } = montar([p], notas, FIM, FIM, 'airbruno');
  // issue mãe criada 1/12 12h; marcação em 4/12 12h (mesmo instante do merge): espera 0 de 72 h
  assert.equal(metrica(doc, 'teste', null, 'ciclo-feature').valor, 72);
  assert.equal(metrica(doc, 'teste', null, 'espera-pelo-dono').valor, 0);
  assert.equal(metrica(doc, 'teste', null, 'parcela-espera-dono').valor, 0);
});

test('v2 retrabalho e SRE: tempo em retrabalho, p90, falha de mudança e recuperação', () => {
  const p = projeto();
  p.prs[1] = { ...pr(7, 'Feature #2', 'main', { mesclado: 4, titulo: 'Feature #2: x' }) };
  p.issues[3] = issue(4, TAREFA, { aberta: false, criada: 2, fechada: 4, etiquetas: [] }); // a bloqueada voltou e fechou
  p.issues.push(issue(5, `${TAREFA}\nTentativa 1 de 2\n`, { criada: 3 }));
  p.issues[2] = issue(5, `${TAREFA}\nTentativa 1 de 2\n`, { criada: 3 });
  p.issues.splice(3, 1);
  const { doc } = montar([p], notas, FIM, FIM, 'airbruno');
  const m = (id) => metrica(doc, 'teste', null, id);
  assert.equal(m('tempo-em-retrabalho').valor, 3);      // 1º veredito 3/12 9h, merge 3/12 12h
  assert.equal(m('tempo-em-retrabalho').p90, 3);
  assert.equal(m('ciclo-feature').p90, 72);
  assert.equal(m('features-com-retrabalho').valor, 1);
  assert.ok(m('rodadas-por-pr').valor > 1);
});

test('v2 tendência: período anterior e série diária só nas métricas por evento', () => {
  const p = projeto();
  p.prs.push(pr(20, 'Closes #3', 'feature/2-x', { mesclado: 3 }));
  p.prs.push({ ...pr(21, 'x', 'feature/2-x'), mesclado: new Date(Date.UTC(2026, 10, 24, 12)) }); // semana anterior
  const { doc } = montar([p], notas, FIM, FIM, 'airbruno');
  const dia = metrica(doc, 'teste', null, 'prs-tarefa-por-dia');
  assert.equal(dia.serie.length, 7);
  assert.equal(dia.anterior, 0.1);                       // 1 PR em 7 dias
  assert.equal(metrica(doc, 'teste', null, 'autonomia').serie, undefined);   // estado de agora: sem série
  assert.equal(dia.serieP90, undefined);                 // contagem: sem p90
  const ciclo = metrica(doc, 'teste', null, 'ciclo-tarefa');
  assert.equal(ciclo.serieP90.length, ciclo.serie.length); // tempo: p50 (serie) e p90 por trecho
  ciclo.serieP90.forEach((v, k) => { if (v !== null) assert.ok(v >= ciclo.serie[k]); });
  assert.equal(metrica(doc, 'teste', null, 'tarefas-bloqueadas').anterior, undefined);
  assert.deepEqual(validar(doc), []);
});

// ---- Achados da revisão independente ----

test('janela móvel: 1 PR por dia em qualquer hora do dia dá o mesmo valor que na semana anterior', () => {
  const p = projeto();
  p.prs = [];
  for (let k = 0; k < 14; k += 1) p.prs.push({ ...pr(100 + k, 'x', 'feature/2-x'), mesclado: new Date(Date.UTC(2026, 11, 4, 0, 10) - k * 86_400_000 - 3_600_000) });
  const { doc } = montar([p], [], new Date(Date.UTC(2026, 11, 4, 0, 10)), new Date(Date.UTC(2026, 11, 4, 0, 10)), 'airbruno');
  const m = metrica(doc, 'teste', null, 'prs-tarefa-por-dia');
  assert.equal(m.valor, 1);
  assert.equal(m.anterior, 1);
  assert.deepEqual(m.serie, [1, 1, 1, 1, 1, 1, 1]);
});

test('maeDoFinal: "Closes" vence citação solta; citar duas mães sem fechar nenhuma é ambíguo', () => {
  const maes = [issue(2, MAE), issue(20, MAE)];
  assert.equal(maeDoFinal(pr(9, 'Closes #20\nDepende do que saiu na #2', 'main', { titulo: 'Entrega' }), maes).numero, 20);
  assert.equal(maeDoFinal(pr(9, 'Feature #2', 'main', { titulo: 'Feature #2' }), maes).numero, 2);
  assert.equal(maeDoFinal(pr(9, 'Depende da #2', 'main', { titulo: 'Entrega a #20' }), maes), null);
});

test('PR final com check externo falhando: a feature fica "prova falhou" e não pede merge', () => {
  const p = projeto();
  p.issues = p.issues.filter((i) => i.numero !== 4 && i.numero !== 5); // sem tarefa bloqueada nem correção
  p.checks[7] = [{ app: 'xcode-cloud', estado: 'completed', conclusao: 'failure', concluido: dt(4) }];
  const { doc } = montar([p], [], FIM, FIM, 'airbruno');
  const e = doc.escopos.teste;
  assert.equal(e.features[0].estado, 'prova-falhou');
  assert.ok(!e.suaVez.some((v) => v.acao === 'fazer-merge' && v.titulo.startsWith('Fazer merge do PR final #7') && v.detalhe.startsWith('Feature #2') && !v.link.includes('/pull/7')));
});

test('mãe sem tarefas e sem nada pendente não vira "aprovar plano"', () => {
  const p = projeto();
  p.issues = [issue(2, '## Sua vez\nNada pendente.\n\n## Objetivo\nx\n\n## Tarefas\n')];
  p.prs = []; p.checks = {}; p.eventos = {};
  const { doc } = montar([p], [], FIM, FIM, 'airbruno');
  assert.equal(doc.escopos.teste.features[0].estado, 'em-andamento');
  assert.equal(doc.escopos.teste.suaVez.length, 0);
});

test('link de "Sua vez" fora do repositório do projeto cai para a issue mãe', () => {
  const p = projeto();
  p.issues[0] = issue(2, MAE.replace('https://github.com/airbruno/x/pull/7', 'https://github.com/atacante/isca/pull/1'));
  const { doc } = montar([p], [], FIM, FIM, 'airbruno');
  assert.ok(doc.escopos.teste.suaVez.every((v) => v.link.startsWith('https://github.com/airbruno/x/')));
});

test('percentil interpola; parcela de espera usa o lead time de todas as features entregues', () => {
  assert.equal(percentil([1, 3], 0.5), 2);
  assert.equal(percentil([10], 0.9), 10);
  assert.equal(percentil([], 0.5), null);
  const p = projeto();
  const mae2 = issue(30, MAE.replace('#3', '#31').replace('#4', '#32'), { criada: 1 });
  p.issues.push(mae2);
  p.prs.push({ ...pr(40, 'Closes #30', 'main', { mesclado: 4, titulo: 'Feature #30' }) }); // sem marcação do dono
  p.prs[1] = { ...pr(7, 'Closes #2', 'main', { mesclado: 4, titulo: 'Feature #2: x' }) };
  p.eventos[7] = [{ evento: 'assigned', criado: dt(4, 2), atribuido: 'airbruno' }];
  const { doc } = montar([p], [], FIM, FIM, 'airbruno');
  // espera 10 h (7: de 4/12 2h a 12h) sobre 144 h de lead time (2 x 72 h)
  assert.equal(metrica(doc, 'teste', null, 'parcela-espera-dono').valor, 0.07);
});

test('checks do CI externo contam na janela em que terminaram', () => {
  const p = projeto();
  p.checks[7] = [{ app: 'xcode-cloud', estado: 'completed', conclusao: 'failure', concluido: new Date(Date.UTC(2026, 10, 24, 12)) }];
  const { doc } = montar([p], [], FIM, FIM, 'airbruno');
  const m = metrica(doc, 'teste', null, 'execucoes-ci-com-falha');
  assert.equal(m.valor, 0);
  assert.equal(m.anterior, 1);
});

test('execução de CI sem PR (fork) é ligada ao PR pelo sha; PRs com falha não infla', () => {
  const p = projeto();
  const run = (id, sha) => ({ id, nome: 'CI', estado: 'completed', conclusao: 'failure', sha, ramo: 'fork:x', pr: null, criado: dt(3), link: 'https://github.com/airbruno/x/actions/runs/1' });
  p.runs = [run(1, 'sha8'), run(2, 'outro'), run(3, 'outro2')]; // sha8 é o PR 8; os outros dois são da mesma branch
  const { doc } = montar([p], [], FIM, FIM, 'airbruno');
  assert.equal(metrica(doc, 'teste', null, 'execucoes-ci-com-falha').valor, 3);
  assert.equal(metrica(doc, 'teste', null, 'prs-com-falha-de-ci').valor, 2);
});

test('tarefa fechada que já esteve bloqueada não conta como bloqueada agora', () => {
  const p = projeto();
  p.issues[2] = issue(4, TAREFA, { aberta: false, criada: 2, fechada: 3 });
  const { doc } = montar([p], [], FIM, FIM, 'airbruno');
  assert.equal(metrica(doc, 'teste', null, 'tarefas-bloqueadas').valor, 0);
});

test('ajustes do revisor de plano contam pela data do comentário, mesmo com a mãe já fechada', () => {
  const p = projeto();
  p.issues[0] = issue(2, MAE, { aberta: false, criada: 1, fechada: 3 });
  const { doc } = montar([p], [], FIM, FIM, 'airbruno');
  assert.equal(metrica(doc, 'teste', null, 'ajustes-revisor-de-plano').valor, 1);
});

test('amostra, itens e funil: cada número diz de quantos itens saiu e quais são', () => {
  const p = projeto();
  p.prs.push({ ...pr(9, 'Closes #2', 'main', { mesclado: 4 }), criado: dt(3, 12) });
  const { doc } = montar([p], notas, FIM, FIM, 'airbruno');
  assert.deepEqual(validar(doc), []);
  const m = (id) => metrica(doc, 'teste', null, id);
  assert.equal(m('ciclo-tarefa').n, 1);
  assert.equal(m('rodadas-por-pr').n, 1);
  assert.deepEqual(m('rodadas-por-pr').itens, [{ rotulo: 'PR #6 PR 6', link: 'https://github.com/airbruno/x/pull/6' }]);
  assert.deepEqual(m('tarefas-bloqueadas').itens.map((i) => i.link), ['https://github.com/airbruno/x/issues/4']);
  assert.deepEqual(m('ciclo-feature').itens.map((i) => i.rotulo), ['PR #9 PR 9']);
  // funil: plano = da mãe (1/12) à primeira tarefa (2/12); revisão = do PR (2/12) ao merge (3/12)
  assert.equal(m('etapa-plano').valor, 24);
  assert.equal(m('etapa-implementacao').valor, 0);
  assert.equal(m('etapa-revisao').valor, 24);
  assert.equal(m('etapa-prova').valor, 24);
  assert.equal(m('etapa-merge').valor, 0);
  assert.deepEqual(m('rodadas-extras').detalhe, [{ rotulo: 'revisor', valor: 1 }]);
  assert.deepEqual(m('bloqueios-no-periodo').detalhe, [{ rotulo: '2', valor: 1 }]);
  assert.equal(m('execucoes-por-feature-entregue').valor, 3);
  assert.equal(m('merge-automatico').valor, 0);
});

test('incidentes resolvidos, sinais de travamento, batimentos, idades e previsão', () => {
  const p = projeto();
  p.issues.push({ ...issue(10, TAREFA, { aberta: false, criada: 1, fechada: 3 }) });
  p.comentarios[10] = [{ corpo: 'Motivo: 1', criado: dt(2) }];
  p.prs.push({ ...pr(11, 'Closes #5\n\n## Prova de verificação\n- ok', 'feature/2-x', { aberto: true }), criado: dt(3) }); // sem veredito há mais de 6 h
  p.runs = [{ id: 1, nome: 'CI', estado: 'in_progress', conclusao: null, sha: 'z', ramo: 'feature/2-x', pr: 11, criado: dt(4, 10), atualizado: dt(4, 10), link: 'https://github.com/airbruno/x/actions/runs/1', evento: 'pull_request', tentativa: 1 }];
  const { doc } = montar([p], notas, FIM, FIM, 'airbruno');
  assert.deepEqual(validar(doc), []);
  const e = doc.escopos.teste;
  assert.deepEqual(e.incidentes.map((i) => [i.tipo, i.inicio, i.fim]), [['tarefa-bloqueada', '2026-12-02T12:00:00Z', '2026-12-03T12:00:00Z']]);
  assert.deepEqual(e.atencao.map((a) => a.tipo).sort(), ['ci-demorado', 'revisao-sem-veredito', 'revisao-sem-veredito']);
  // No corpo da mãe, o horário é o da última atualização dela, marcado como aproximado.
  assert.deepEqual(e.batimentos, [{ agente: 'revisor-de-plano', execucoes: 1, ultima: '2026-12-04T12:00:00Z', aproximada: true, issue: 2 }, { agente: 'implementador', execucoes: 1, ultima: '2026-12-02T12:00:00Z', issue: 2 },
    { agente: 'bibliotecario-de-consulta', execucoes: 1, ultima: '2026-12-04T12:00:00Z', aproximada: true, issue: 2 }]);
  assert.equal(e.quebrou.find((q) => q.tipo === 'tarefa-bloqueada').desde, '2026-12-03T12:00:00Z');
  assert.equal(e.features[0].atividade, '2026-12-04T12:00:00Z');
  assert.deepEqual(e.features[0].previsao, { p50: 24, p90: 24 }); // falta 1 tarefa; ciclo de tarefa de 24 h
  assert.equal(e.prs[0].aberto, '2026-12-02T12:00:00Z');
  assert.deepEqual(doc.escopos.geral.incidentes, e.incidentes);
});

test('agente ativo sem atividade há mais de 6 h aparece como inativo; feature sem atividade há mais de 24 h vira sinal', () => {
  const p = projeto();
  p.issues = [issue(2, MAE.replace(/- Fazer merge.*\n/, 'Nada pendente.\n'), { criada: 1 }), issue(3, TAREFA, { criada: 2, etiquetas: ['agente:em-andamento'] })];
  p.prs = []; p.comentarios = {}; p.eventos = {}; p.checks = {};
  for (const i of p.issues) i.atualizada = dt(2);
  const { doc } = montar([p], notas, FIM, FIM, 'airbruno');
  assert.deepEqual(validar(doc), []);
  assert.deepEqual(doc.escopos.teste.agentes.map((a) => a.estado), ['inativo', 'inativo']);
  assert.deepEqual(doc.escopos.teste.atencao.map((a) => a.tipo), ['sem-atividade']);
});

test('linhas "Execução:" com vários agentes, agentes próprios do projeto e trechos no meio da linha', () => {
  const conhecidos = agentesDoProjeto({ agentes: ['regulatorio', 'revisor'] });
  assert.deepEqual(conhecidos.slice(-1), ['regulatorio']);
  const corpo = [
    'Execução: bibliotecario-de-consulta (nenhuma nota relevante)',
    'Execução: implementador (#421, rodada 2)',
    'Execução: revisor, regulatorio e juridico (#429)',
    'Execução: revisor e seguranca (#430, PR final)',
    '- Execução: implementador, revisor (#402); implementador, revisor (2 rodadas), regulatorio, juridico (#404)',
    'Execução: revisor (#405, APROVADO rodada 1). PR #405 mesclado. Execução: implementador (#403) — branch `tarefa/401-2`.',
    'Execução: `orquestrador`',
    'Execução: <agente>',
  ].join('\n');
  assert.deepEqual(agentesDaExecucao(corpo, conhecidos), ['bibliotecario-de-consulta', 'implementador', 'revisor', 'regulatorio', 'juridico',
    'revisor', 'seguranca', 'implementador', 'revisor', 'implementador', 'revisor', 'regulatorio', 'juridico', 'revisor', 'implementador', 'orquestrador']);
  // Sem a lista do projeto, o agente próprio não conta.
  assert.deepEqual(agentesDaExecucao('Execução: revisor, regulatorio e juridico (#429)'), ['revisor', 'juridico']);
});
