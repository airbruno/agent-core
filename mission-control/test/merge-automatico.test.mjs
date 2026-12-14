// Estados "tópico sensível: aguardando o dono" e "mesclado automaticamente" (docs/CONTRATO.md,
// seções "Merge automático" e "Mission Control"): só pelos marcadores no PR final e na
// issue mãe, nunca pela conta que fez o merge. Marcador ausente ou ilegível = tópico sensível.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { montar, topicosDoFinal, lerTopicos, mescladoAutomaticamente, usaMergeAutomatico } from '../src/calcular.mjs';
import { validar, montarEscopo } from '../src/dados.mjs';

const dt = (dia, hora = 12) => new Date(Date.UTC(2026, 11, dia, hora));
const FIM = dt(4, 18);
const SHA = 'a'.repeat(40);
const VELHO = 'b'.repeat(40);
const RAMO = 'feature/2-x';

const issue = (numero, corpo, { aberta = true, criada = 1, fechada = null } = {}) => ({
  numero, titulo: `Issue ${numero}`, corpo, aberta, criada: dt(criada), fechada: fechada ? dt(fechada) : null,
  atualizada: dt(4), etiquetas: [], link: `https://github.com/airbruno/x/issues/${numero}`, atribuidos: [],
});
const MAE = `## Sua vez
Nada pendente.

## Objetivo
Algo.

Tópicos: nenhum

## Tarefas
- #3 lógica
`;
const c = (corpo, hora = 10, extra = {}) => ({ corpo, criado: dt(4, hora), editado: false, ...extra });
const REGISTRO = `Registro do plano\nBranch da feature: ${RAMO}\nTópicos: nenhum\nJurídico: não`;
const veredito = (cabeca, { commit = SHA, topicos = 'nenhum', v = 'APROVADO' } = {}) =>
  `${cabeca}\nCommit: ${commit}\nTópicos: ${topicos}\nVeredito: ${v}${cabeca === 'Revisão do PR final' ? '\nJurídico: não' : ''}`;
const CLASSIFICACAO = (topicos = 'nenhum', commit = SHA) => `Classificação de tópicos: ${topicos}\nCommit: ${commit}\n- só docs/`;
const MARCA = (n = 7, sha = SHA) => `Merge automático: #${n} ${sha}\n- revisor: https://github.com/airbruno/x/pull/${n}#issuecomment-1`;

// Um projeto com a feature #2 e o PR final #7 aberto, prova verde e todos os marcadores sem tópico sensível.
function projeto({ aberto = true, mesclado = null } = {}) {
  return {
    id: 'teste', repo: 'airbruno/x', cfg: { 'branch-principal': 'main', 'ci-externo': 'xcode-cloud' },
    issues: [issue(2, MAE), issue(3, '## Critério de pronto\ny', { aberta: false, criada: 2, fechada: 3 })],
    prs: [{
      numero: 7, titulo: 'Feature #2', corpo: 'Issue mãe: #2', aberto, criado: dt(3), mesclado, base: 'main', ramo: RAMO, sha: SHA,
      link: 'https://github.com/airbruno/x/pull/7', tipo: 'final', autor: 'agentes', rascunho: false, atribuidos: [], revisores: [],
    }],
    comentarios: {
      2: [c(REGISTRO, 1)],
      7: [c(veredito('Revisão do PR final'), 8), c(veredito('Segurança — Revisão do PR final'), 9), c(CLASSIFICACAO(), 10)],
    },
    eventos: {},
    checks: { 7: [{ app: 'xcode-cloud', estado: 'completed', conclusao: 'success', concluido: dt(4) },
      { app: 'github-actions', estado: 'completed', conclusao: 'success', concluido: dt(4) }] },
  };
}
const escopo = (p) => montar([p], [], FIM, FIM, 'airbruno').doc.escopos.teste;
const estadoDoPr = (p) => escopo(p).prs.find((x) => x.numero === 7)?.estado;
const topicos = (p) => topicosDoFinal(p, p.prs[0], p.issues[0]);

test('lerTopicos: nenhum, nenhum citando tópico, lista, nome desconhecido e ilegível', () => {
  assert.deepEqual(lerTopicos('nenhum'), []);
  assert.deepEqual(lerTopicos('  Nenhum — só docs  '), []);
  assert.deepEqual(lerTopicos('nenhum, mas toca financeiro'), ['financeiro']);
  assert.deepEqual(lerTopicos('nenhum (dados-pessoais e financeiro não)'), ['dados-pessoais', 'financeiro']);
  assert.deepEqual(lerTopicos('financeiro'), ['financeiro']);
  assert.deepEqual(lerTopicos('financeiro, dados-pessoais'), ['dados-pessoais', 'financeiro']);
  assert.deepEqual(lerTopicos('Financeiro (cobrança), acesso-e-segredos'), ['acesso-e-segredos', 'financeiro']);
  assert.deepEqual(lerTopicos('nenhumas, financeiro'), ['financeiro', 'nenhumas'], 'não é a palavra "nenhum"');
  assert.deepEqual(lerTopicos('tributario'), ['tributario'], 'qualquer nome conta como sensível');
  assert.deepEqual(lerTopicos('financeiro-extra'), ['financeiro-extra'], 'o nome inteiro, não o prefixo');
  for (const v of ['', '   ', ',', '-- ,', '_']) assert.equal(lerTopicos(v), null, JSON.stringify(v));
});

test('com todos os marcadores sem tópico sensível, o PR final só aguarda o merge', () => {
  const p = projeto();
  assert.deepEqual(topicos(p), { topicos: [], sensivel: false, ilegivel: false });
  const e = escopo(p);
  assert.equal(e.prs[0].estado, 'aguardando-merge');
  assert.equal(e.features[0].estado, 'aguardando-merge');
});

test('sem a classificação de tópicos, o PR final é tópico sensível aguardando o dono', () => {
  const p = projeto();
  p.comentarios[7] = p.comentarios[7].filter((x) => !x.corpo.startsWith('Classificação'));
  assert.equal(topicos(p).sensivel, true);
  const e = escopo(p);
  assert.equal(e.prs[0].estado, 'topico-sensivel');
  assert.equal(e.features[0].estado, 'topico-sensivel');
  const merge = e.suaVez.filter((v) => v.acao === 'fazer-merge');
  assert.equal(merge.length, 1);
  assert.match(merge[0].titulo, /tópico sensível/);
  assert.deepEqual(validar(montar([p], [], FIM, FIM, 'airbruno').doc), []);
});

test('classificação com tópico, de outro commit, ilegível ou editada: tópico sensível', () => {
  const casos = {
    'com tópico': [c(CLASSIFICACAO('financeiro'), 10)],
    'tópico desconhecido': [c(CLASSIFICACAO('tributario'), 10)],
    'commit antigo': [c(CLASSIFICACAO('nenhum', VELHO), 10)],
    'sem nome': [c(CLASSIFICACAO(''), 10)],
    'sem Commit:': [c('Classificação de tópicos: nenhum\n- só docs/', 10)],
    'dois Commit:': [c(`${CLASSIFICACAO()}\nCommit: ${VELHO}`, 10)],
    editada: [c(CLASSIFICACAO(), 10, { editado: true })],
    'sem saber se foi editada': [{ corpo: CLASSIFICACAO(), criado: dt(4, 10) }],
    'a última vence': [c(CLASSIFICACAO('nenhum'), 10), c(CLASSIFICACAO('financeiro'), 11)],
    'caractere invisível no nome': [c(CLASSIFICACAO('nenh​um'), 10)],
  };
  for (const [caso, classificacoes] of Object.entries(casos)) {
    const p = projeto();
    p.comentarios[7] = [...p.comentarios[7].filter((x) => !x.corpo.startsWith('Classificação')), ...classificacoes];
    assert.equal(topicos(p).sensivel, true, caso);
    assert.equal(estadoDoPr(p), 'topico-sensivel', caso);
  }
  const p = projeto();
  p.comentarios[7].push(c(CLASSIFICACAO('nenhum', SHA), 11));
  assert.equal(topicos(p).sensivel, false, 'a última classificação, legível, no commit atual');
  assert.equal(estadoDoPr(p), 'aguardando-merge');
  p.comentarios[7].push(c(CLASSIFICACAO('financeiro, dados-pessoais'), 12));
  assert.deepEqual(topicos(p).topicos, ['financeiro', 'dados-pessoais']);
  assert.equal(estadoDoPr(p), 'topico-sensivel');
  assert.match(escopo(p).suaVez.find((v) => v.acao === 'fazer-merge').titulo, /\(tópico sensível: financeiro, dados-pessoais\)/);
});

test('registro do plano ausente, com tópico, editado, malformado ou de outra branch: tópico sensível', () => {
  const casos = {
    ausente: [],
    'com tópico': [c(REGISTRO.replace('Tópicos: nenhum', 'Tópicos: financeiro'), 1)],
    'um de dois tem tópico': [c(REGISTRO, 1), c(REGISTRO.replace('Tópicos: nenhum', 'Tópicos: dados-pessoais'), 2)],
    editado: [c(REGISTRO, 1, { editado: true })],
    'primeira linha diferente': [c(`**Registro do plano**\n${REGISTRO.split('\n').slice(1).join('\n')}`, 1)],
    'sem Tópicos:': [c(REGISTRO.replace('Tópicos: nenhum\n', ''), 1)],
    'Tópicos ilegível': [c(REGISTRO.replace('Tópicos: nenhum', 'Tópicos: ,'), 1)],
    'Tópicos citando tópico': [c(REGISTRO.replace('Tópicos: nenhum', 'Tópicos: nenhum, exceto financeiro'), 1)],
    'outra branch': [c(REGISTRO.replace(RAMO, 'feature/9-y'), 1)],
  };
  for (const [caso, registros] of Object.entries(casos)) {
    const p = projeto();
    p.comentarios[2] = registros;
    assert.equal(topicos(p).sensivel, true, caso);
    assert.equal(estadoDoPr(p), 'topico-sensivel', caso);
  }
});

test('o plano na issue mãe sem a linha Tópicos: ou com tópico: tópico sensível', () => {
  for (const corpo of [MAE.replace('Tópicos: nenhum\n', ''), MAE.replace('Tópicos: nenhum', 'Tópicos: financeiro')]) {
    const p = projeto();
    p.issues[0] = issue(2, corpo);
    assert.equal(topicos(p).sensivel, true);
  }
  const p = projeto();
  p.issues[0] = issue(2, MAE.replace('Tópicos: nenhum', 'Tópicos: financeiro'));
  assert.deepEqual(topicos(p).topicos, ['financeiro']);
});

test('vereditos do PR final: Tópicos: com tópico, Veredito diferente de APROVADO, ilegível, editado ou DONO DECIDE: tópico sensível', () => {
  const casos = {
    'Tópicos: financeiro': c(veredito('Revisão do PR final', { topicos: 'financeiro' }), 9),
    'MUDANÇAS NECESSÁRIAS': c(veredito('Segurança — Revisão do PR final', { v: 'MUDANÇAS NECESSÁRIAS' }), 9),
    'DONO DECIDE': c(veredito('Jurídico — Revisão do PR final', { v: 'DONO DECIDE' }), 9),
    'sem Veredito:': c('Revisão do PR final\nCommit: ' + SHA + '\nTópicos: nenhum', 9),
    'editado, mesmo de outro commit': c(veredito('Revisão do PR final', { commit: VELHO }), 9, { editado: true }),
    'DONO DECIDE no texto do jurídico': c('Jurídico — Rodada 1 de 3\nAPROVADO, mas o ponto 2 é DONO DECIDE', 9),
  };
  for (const [caso, comentario] of Object.entries(casos)) {
    const p = projeto();
    p.comentarios[7].push(comentario);
    assert.equal(topicos(p).sensivel, true, caso);
  }
  const p = projeto();
  p.comentarios[7].push(c(veredito('Jurídico — Revisão do PR final', { v: 'DONO DECIDE' }), 9));
  assert.deepEqual(topicos(p).topicos, ['juridico-e-regulado'], 'DONO DECIDE do jurídico é o tópico juridico-e-regulado');
  const q = projeto();
  q.comentarios[7].push(c(veredito('Revisão do PR final', { commit: VELHO, topicos: 'financeiro', v: 'MUDANÇAS NECESSÁRIAS' }), 7));
  assert.equal(topicos(q).sensivel, false, 'veredito de um commit antigo, não editado, não conta');
});

test('feature sem nenhum marcador do merge automático: o estado de sempre, sem o selo de tópico sensível', () => {
  const p = projeto();
  p.comentarios = {};
  assert.equal(usaMergeAutomatico(p, p.prs[0], p.issues[0]), false);
  let e = escopo(p);
  assert.equal(e.prs[0].estado, 'aguardando-merge');
  assert.equal(e.features[0].estado, 'aguardando-merge');
  const merge = e.suaVez.filter((v) => v.acao === 'fazer-merge');
  assert.equal(merge.length, 1);
  assert.doesNotMatch(merge[0].titulo, /tópico sensível/);
  // vereditos do PR final não são marcador do merge automático; o corpo da mãe também não
  p.comentarios[7] = [c(veredito('Revisão do PR final', { topicos: 'financeiro' }), 8)];
  p.issues[0] = issue(2, `${MAE}\nMerge automático: #7 ${SHA}\nRegistro do plano\nClassificação de tópicos: nenhum`);
  e = escopo(p);
  assert.equal(e.prs[0].estado, 'aguardando-merge');
  assert.equal(e.features[0].estado, 'aguardando-merge');
});

test('basta um marcador do merge automático, mesmo ilegível ou editado, para valer a regra conservadora', () => {
  const casos = {
    'só a classificação, baixa': { 7: [c(CLASSIFICACAO(), 10)] },
    'só a classificação, editada': { 7: [c(CLASSIFICACAO(), 10, { editado: true })] },
    'só o registro do plano, sem tópico': { 2: [c(REGISTRO, 1)] },
    'só um registro mal escrito': { 2: [c('**Registro do plano**\nTópicos: nenhum', 1)] },
    'só "Merge automático:" ilegível na mãe': { 2: [c('Merge automático: ?', 13)] },
    'só "Merge automático:" no PR final, sem data de edição': { 7: [{ corpo: MARCA(), criado: dt(4, 13) }] },
  };
  for (const [caso, comentarios] of Object.entries(casos)) {
    const p = projeto();
    p.comentarios = comentarios;
    assert.equal(usaMergeAutomatico(p, p.prs[0], p.issues[0]), true, caso);
    assert.equal(estadoDoPr(p), 'topico-sensivel', caso);
    assert.equal(escopo(p).features[0].estado, 'topico-sensivel', caso);
  }
});

test('PR final sem issue mãe: tópico sensível', () => {
  const p = projeto();
  assert.equal(topicosDoFinal(p, p.prs[0], null).sensivel, true);
});

test('prova pendente ou falhando continua com o estado da prova', () => {
  const p = projeto();
  p.comentarios[7] = [];
  p.checks[7][0] = { app: 'xcode-cloud', estado: 'in_progress', conclusao: null };
  assert.equal(estadoDoPr(p), 'prova-pendente');
  p.checks[7][0] = { app: 'xcode-cloud', estado: 'completed', conclusao: 'failure', concluido: dt(4) };
  assert.equal(estadoDoPr(p), 'prova-falhou');
});

// ---------- Mesclado automaticamente ----------

const mesclado = (marcasPr = [c(MARCA(), 13)], marcasMae = [c(MARCA(), 13)], opcoes = {}) => {
  const p = projeto({ aberto: false, mesclado: dt(4, 12), ...opcoes });
  p.comentarios[7].push(...marcasPr);
  p.comentarios[2].push(...marcasMae);
  return p;
};

test('mesclado automaticamente: a linha "Merge automático:" no PR final e na issue mãe', () => {
  const p = mesclado();
  assert.equal(mescladoAutomaticamente(p, p.prs[0], p.issues[0]), true);
  const e = escopo(p);
  assert.equal(e.features.length, 1);
  assert.equal(e.features[0].estado, 'mesclado-automaticamente');
  assert.equal(e.features[0].detalhe, 'PR final #7');
  assert.equal(e.prs.length, 0); // o PR mesclado sai de "PRs abertos"
  assert.ok(!e.suaVez.some((v) => v.acao === 'fazer-merge'));
  assert.deepEqual(validar(montar([p], [], FIM, FIM, 'airbruno').doc), []);
});

test('nunca "mesclado automaticamente" sem as duas marcas certas', () => {
  const casos = {
    'sem marca nenhuma': mesclado([], []),
    'sem nenhum marcador do merge automático': (() => { const p = mesclado([], []); p.comentarios = {}; return p; })(),
    'só no PR final': mesclado(undefined, []),
    'só na issue mãe': mesclado([], undefined),
    'outro PR': mesclado([c(MARCA(8), 13)], [c(MARCA(8), 13)]),
    'outro commit': mesclado([c(MARCA(7, VELHO), 13)], [c(MARCA(7, VELHO), 13)]),
    'sha abreviado': mesclado([c(MARCA(7, SHA.slice(0, 7)), 13)], [c(MARCA(7, SHA.slice(0, 7)), 13)]),
    'marca editada': mesclado([c(MARCA(), 13, { editado: true })], undefined),
    'sem saber se foi editada': mesclado(undefined, [{ corpo: MARCA(), criado: dt(4, 13) }]),
    'fora do começo da linha': mesclado([c(`Ver: Merge automático: #7 ${SHA}`, 13)], undefined),
    'sha com mais caracteres': mesclado([c(MARCA(7, `${SHA}0`), 13)], undefined),
    'PR não mesclado': mesclado(undefined, undefined, { aberto: false, mesclado: null }),
  };
  casos['PR sem sha legível'] = mesclado([c('Merge automático: #7 - sem sha', 13)], [c('Merge automático: #7 - sem sha', 13)]);
  casos['PR sem sha legível'].prs[0].sha = '';
  for (const [caso, p] of Object.entries(casos)) {
    assert.equal(mescladoAutomaticamente(p, p.prs[0], p.issues[0]), false, caso);
    assert.ok(!escopo(p).features.some((f) => f.estado === 'mesclado-automaticamente'), caso);
  }
});

test('a conta que fez o merge não conta: merge pelo dono com as marcas é automático, sem elas não é', () => {
  const comConta = (p) => { p.prs[0].mescladoPor = 'airbruno'; return p; };
  assert.equal(escopo(comConta(mesclado())).features[0].estado, 'mesclado-automaticamente');
  assert.ok(!escopo(comConta(mesclado([], []))).features.some((f) => f.estado === 'mesclado-automaticamente'));
});

test('feature fechada aparece como mesclada automaticamente só com o merge nos 7 dias', () => {
  const p = mesclado();
  p.issues[0] = issue(2, MAE, { aberta: false, fechada: 4 });
  const e = escopo(p);
  assert.equal(e.features.length, 1);
  assert.equal(e.features[0].estado, 'mesclado-automaticamente');
  assert.equal(e.features[0].feitas, 1);
  assert.equal(e.agentes.length, 0);
  const antigo = mesclado(undefined, undefined, { mesclado: new Date(Date.UTC(2026, 10, 20)) });
  antigo.issues[0] = issue(2, MAE, { aberta: false, fechada: 4 });
  assert.equal(escopo(antigo).features.length, 0);
  const semMarca = mesclado([], []);
  semMarca.issues[0] = issue(2, MAE, { aberta: false, fechada: 4 });
  assert.equal(escopo(semMarca).features.length, 0);
});

// ---------- Tela ----------

test('tela: rótulos, e a feature mesclada não conta como em andamento na dependência', () => {
  const doc = montar([mesclado()], [], FIM, FIM, 'airbruno').doc;
  const p = projeto();
  p.comentarios[7] = [];
  p.issues.push(issue(20, MAE.replace('#3', '#21')));
  p.prs.push({ ...p.prs[0], numero: 30, titulo: 'Feature #20', corpo: 'Issue mãe: #20', link: 'https://github.com/airbruno/x/pull/30' });
  p.checks[30] = p.checks[7];
  p.comentarios[30] = [c(CLASSIFICACAO('financeiro'), 10)];
  const doc2 = montar([p], [], FIM, FIM, 'airbruno').doc;
  assert.deepEqual(validar(doc), []);
  assert.deepEqual(validar(doc2), []);
  const v = montarEscopo(doc, 'teste');
  assert.equal(v.features[0].estado, 'Mesclado automaticamente: PR final #7');
  assert.equal(v.features[0].tom, 'ok');
  assert.equal(v.dependencia.features.total, 0);
  const v2 = montarEscopo(doc2, 'teste');
  assert.ok(v2.prs.every((x) => x.estado === 'Tópico sensível, aguardando o seu merge'));
  assert.equal(v2.features[0].estado, 'Tópico sensível, aguardando o seu merge: PR final #7');
  assert.deepEqual(v2.dependencia.features, { total: 2, esperando: 2 });
  assert.equal(v2.dependencia.estado, 'parado');
});

test('validar: "mesclado-automaticamente" não é estado de PR aberto', () => {
  const doc = montar([projeto()], [], FIM, FIM, 'airbruno').doc;
  doc.escopos.teste.prs[0].estado = 'mesclado-automaticamente';
  assert.ok(validar(doc).some((e) => e.includes('estado desconhecido (mesclado-automaticamente)')));
});

// ---------- Rodada 1 da revisão ----------

test('mesclada automaticamente: aparece até 7 dias depois do merge e some depois, com a mãe aberta ou fechada', () => {
  const dias = (n) => new Date(FIM.getTime() - n * 86_400_000);
  for (const aberta of [true, false]) {
    for (const [n, aparece] of [[6, true], [8, false]]) {
      const p = mesclado(undefined, undefined, { mesclado: dias(n) });
      if (!aberta) p.issues[0] = issue(2, MAE, { aberta: false, fechada: 4 });
      const f = escopo(p).features.filter((x) => x.issue === 2);
      assert.equal(f.length, aparece ? 1 : 0, `mãe ${aberta ? 'aberta' : 'fechada'}, ${n} dias`);
      if (aparece) assert.equal(f[0].estado, 'mesclado-automaticamente');
    }
  }
});

test('casos conservadores do registro, dos vereditos e dos Tópicos: com nome repetido ou citado', () => {
  const casos = {
    'registro sem Jurídico:': (p) => { p.comentarios[2] = [c(REGISTRO.replace('\nJurídico: não', ''), 1)]; },
    'registro em negrito junto de um válido': (p) => { p.comentarios[2] = [c(REGISTRO, 1), c(`**Registro do plano**\nBranch da feature: ${RAMO}\nTópicos: nenhum\nJurídico: não`, 2)]; },
    'veredito sem Commit:': (p) => { p.comentarios[7].push(c('Revisão do PR final\nTópicos: nenhum\nVeredito: APROVADO\nJurídico: não', 9)); },
    'Tópicos: do registro cita um tópico depois do nenhum': (p) => { p.comentarios[2] = [c(REGISTRO.replace('Tópicos: nenhum', 'Tópicos: nenhum, mas financeiro no build'), 1)]; },
    'Tópicos: do veredito cita um tópico depois do nenhum': (p) => { p.comentarios[7].push(c(veredito('Revisão do PR final', { topicos: 'nenhum ou dados-pessoais' }), 9)); },
    'classificação cita um tópico depois do nenhum': (p) => { p.comentarios[7].push(c(CLASSIFICACAO('nenhum, talvez acesso-e-segredos'), 11)); },
    'comentário sem as datas': (p) => { p.comentarios[7] = p.comentarios[7].map(({ editado, ...resto }) => resto); },
  };
  for (const [caso, mudar] of Object.entries(casos)) {
    const p = projeto();
    mudar(p);
    assert.equal(topicos(p).sensivel, true, caso);
    assert.equal(estadoDoPr(p), 'topico-sensivel', caso);
  }
});

test('branch do registro entre crases vale, como no gancho', () => {
  const p = projeto();
  p.comentarios[2] = [c(REGISTRO.replace(`Branch da feature: ${RAMO}`, `Branch da feature: \`${RAMO}\``), 1)];
  assert.equal(topicos(p).sensivel, false);
  p.comentarios[2] = [c(REGISTRO.replace(`Branch da feature: ${RAMO}`, `Branch da feature: \`${RAMO}-outra\``), 1)];
  assert.equal(topicos(p).sensivel, true);
});

test('"Merge automático:" só vale no começo de uma linha, em qualquer linha do comentário', () => {
  const noMeio = mesclado([c(`Feito. Merge automático: #7 ${SHA}`, 13)], [c(`Feito. Merge automático: #7 ${SHA}`, 13)]);
  assert.equal(mescladoAutomaticamente(noMeio, noMeio.prs[0], noMeio.issues[0]), false);
  const segunda = mesclado([c(`Feito.\n${MARCA()}`, 13)], [c(`Feito.\n  ${MARCA()}`, 13)]);
  assert.equal(mescladoAutomaticamente(segunda, segunda.prs[0], segunda.issues[0]), true);
});

test('classificação mal escrita também marca que a feature usa o merge automático', () => {
  const p = projeto();
  p.comentarios = { 7: [c(`**Classificação de tópicos:** nenhum\nCommit: ${SHA}`, 10)] };
  assert.equal(usaMergeAutomatico(p, p.prs[0], p.issues[0]), true);
  assert.equal(estadoDoPr(p), 'topico-sensivel');
});

test('PR final com "Tópicos: financeiro" no veredito: topico-sensivel, com o tópico na "Sua vez"', () => {
  const p = projeto();
  p.comentarios[7].push(c(veredito('Revisão do PR final', { topicos: 'financeiro' }), 11));
  assert.deepEqual(topicos(p), { topicos: ['financeiro'], sensivel: true, ilegivel: false });
  assert.equal(estadoDoPr(p), 'topico-sensivel');
  const merge = escopo(p).suaVez.find((v) => v.acao === 'fazer-merge');
  assert.match(merge.titulo, /\(tópico sensível: financeiro\)/);
});

test('métrica merge-automatico: detalhe por tópico, uma contagem em cada tópico tocado', () => {
  const mes = (tops) => {
    const p = mesclado();
    p.comentarios[7] = p.comentarios[7].filter((x) => !x.corpo.startsWith('Classificação'));
    p.comentarios[7].push(c(CLASSIFICACAO(tops), 10));
    return p;
  };
  const metrica = (p) => montar([p], [], FIM, FIM, 'airbruno').doc.escopos.teste.metricas.dependencia.find((m) => m.id === 'merge-automatico');
  assert.deepEqual(metrica(mes('nenhum')).detalhe, [{ rotulo: 'nenhum', valor: 1 }]);
  assert.deepEqual(metrica(mes('financeiro, dados-pessoais')).detalhe, [{ rotulo: 'financeiro', valor: 1 }, { rotulo: 'dados-pessoais', valor: 1 }]);
  assert.deepEqual(metrica(mes('tributario')).detalhe, [{ rotulo: 'tributario', valor: 1 }]);
  const doc = montar([mes('financeiro, dados-pessoais')], [], FIM, FIM, 'airbruno').doc;
  assert.deepEqual(validar(doc), []);
  const m = montarEscopo(doc, 'teste').grupos.flatMap((g) => g.cartoes).find((x) => x.id === 'merge-automatico');
  assert.deepEqual(m.detalhe.map((d) => d.rotulo), ['financeiro', 'dados-pessoais']);
  const sem = montarEscopo(montar([mes('nenhum')], [], FIM, FIM, 'airbruno').doc, 'teste').grupos.flatMap((g) => g.cartoes).find((x) => x.id === 'merge-automatico');
  assert.deepEqual(sem.detalhe.map((d) => d.rotulo), ['Sem tópico sensível']);
});
