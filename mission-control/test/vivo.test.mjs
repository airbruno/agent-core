import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { respostaGraphql } from './graphql-falso.mjs';
import { criarGitHub, emParalelo, ErroGitHub } from '../src/github.mjs';
import { criarFonte, listaDeRepos } from '../src/vivo.mjs';
import { idDoProjeto } from '../src/coletar.mjs';

const cab = (o = {}) => ({ get: (k) => o[k.toLowerCase()] ?? null });
const resp = (status, corpo, c = {}) => ({ ok: status >= 200 && status < 300, status, headers: cab(c), json: async () => corpo });

test('github: ETag volta no cabeçalho e 304 reaproveita a resposta', async () => {
  const pedidos = [];
  const gh = criarGitHub({ token: 'segredo', fetchFn: async (url, op) => {
    pedidos.push({ url, op });
    return op.headers['If-None-Match'] === '"a"' ? resp(304, null) : resp(200, { x: 1 }, { etag: '"a"' });
  } });
  assert.deepEqual(await gh.get('/x'), { x: 1 });
  assert.deepEqual(await gh.get('/x'), { x: 1 });
  assert.equal(pedidos[1].op.headers['If-None-Match'], '"a"');
  assert.equal(gh.estado.reaproveitadas, 1);
  assert.ok(pedidos.every((p) => p.op.method === 'GET' && p.op.headers.Authorization === 'Bearer segredo' && !p.url.includes('segredo')));
});

test('github: paginação, parada antecipada e Link fora da API', async () => {
  const paginas = {
    'https://api.github.com/x?per_page=100': resp(200, [1, 2], { link: '<https://api.github.com/x?page=2>; rel="next"' }),
    'https://api.github.com/x?page=2': resp(200, [3], { link: '<https://evil.example/x>; rel="next"' }),
  };
  const gh = criarGitHub({ token: 't', fetchFn: async (url) => { if (!paginas[url]) throw new Error(`pediu ${url}`); return paginas[url]; } });
  await assert.rejects(() => gh.paginar('/x'), (e) => e instanceof ErroGitHub && e.codigo === 'caminho');
  assert.deepEqual(await gh.paginar('/x', {}, (i) => i === 2), [1]);
});

test('github: erros por status', async () => {
  const com = (status, c, agora) => criarGitHub({ token: 't', agora, fetchFn: async () => resp(status, {}, c) }).get('/x').catch((e) => e);
  assert.equal((await com(401)).codigo, 'token');
  assert.equal((await com(403, { 'x-ratelimit-remaining': '10' })).codigo, 'token');
  const limite = await com(403, { 'x-ratelimit-remaining': '0', 'x-ratelimit-reset': '2000' });
  assert.equal(limite.codigo, 'limite');
  assert.equal(limite.ate, 2_000_000);
  const secundario = await com(403, { 'retry-after': '60', 'x-ratelimit-remaining': '5' }, () => 1000);
  assert.equal(secundario.codigo, 'limite');
  assert.equal(secundario.ate, 61_000);
  assert.equal((await com(429)).codigo, 'limite');
  assert.equal((await com(500)).codigo, 'rede');
  const semRede = await criarGitHub({ token: 't', esperaRede: 1, fetchFn: async () => { throw new TypeError('offline'); } }).get('/x').catch((e) => e);
  assert.equal(semRede.codigo, 'rede');
  assert.equal(await criarGitHub({ token: 't', fetchFn: async () => resp(404, {}) }).get('/x'), null);
});

test('github: pedido perdido ou lento é repetido duas vezes; abortar não repete', async () => {
  let n = 0;
  const instavel = criarGitHub({ token: 't', esperaRede: 1, fetchFn: async () => { n += 1; if (n < 3) throw new TypeError('rede caiu'); return resp(200, { ok: 1 }); } });
  assert.deepEqual(await instavel.get('/x'), { ok: 1 });
  assert.equal(n, 3);
  let m = 0;
  const morto = criarGitHub({ token: 't', esperaRede: 1, fetchFn: async () => { m += 1; throw new TypeError('offline'); } });
  assert.equal((await morto.get('/x').catch((e) => e)).codigo, 'rede');
  assert.equal(m, 3);
  // Tempo limite: o pedido que não responde é abortado e repetido.
  let k = 0;
  const lento = criarGitHub({ token: 't', esperaRede: 1, tempoLimite: 20, fetchFn: (url, op) => { k += 1; return k === 1 ? new Promise((_, falha) => op.signal.addEventListener('abort', () => falha(new Error('abort')))) : resp(200, [1]); } });
  assert.deepEqual(await lento.get('/x'), [1]);
  // abortar() (aba oculta) não vira nova tentativa
  let a = 0;
  const gh = criarGitHub({ token: 't', esperaRede: 1, fetchFn: (url, op) => { a += 1; return new Promise((_, falha) => op.signal.addEventListener('abort', () => falha(new Error('abort')))); } });
  const p = gh.get('/x').catch((e) => e);
  await new Promise((ok) => setTimeout(ok, 5));
  gh.abortar();
  assert.equal((await p).codigo, 'rede');
  assert.equal(a, 1);
});

test('github: abortar durante a espera da nova tentativa não refaz o pedido', async () => {
  let n = 0;
  const gh = criarGitHub({ token: 't', esperaRede: 50, fetchFn: async () => { n += 1; throw new TypeError('rede caiu'); } });
  const p = gh.get('/x').catch((e) => e);
  await new Promise((ok) => setTimeout(ok, 10)); // no meio da espera de 50 ms
  gh.abortar();
  const e = await p;
  assert.equal(e.codigo, 'rede');
  assert.equal(e.abortado, true);
  await new Promise((ok) => setTimeout(ok, 80));
  assert.equal(n, 1);
});

test('github: marca a falta de conexão e o pedido largado, não o tempo limite nem o HTTP de erro', async () => {
  const semRede = await criarGitHub({ token: 't', esperaRede: 1, fetchFn: async () => { throw new TypeError('offline'); } }).get('/x').catch((e) => e);
  assert.equal(semRede.semConexao, true);
  const lento = await criarGitHub({ token: 't', esperaRede: 1, tempoLimite: 5, repeticoes: 0,
    fetchFn: (url, op) => new Promise((_, falha) => op.signal.addEventListener('abort', () => falha(new Error('abort')))) }).get('/x').catch((e) => e);
  assert.equal(lento.codigo, 'rede');
  assert.notEqual(lento.semConexao, true);
  assert.notEqual(lento.abortado, true);
  const http = await criarGitHub({ token: 't', espera5xx: 1, fetchFn: async () => resp(502, {}) }).get('/x').catch((e) => e);
  assert.equal(http.codigo, 'rede');
  assert.notEqual(http.semConexao, true);
});

test('emParalelo respeita o limite e a ordem', async () => {
  let ativos = 0;
  let pico = 0;
  const r = await emParalelo([1, 2, 3, 4, 5], 2, async (n) => {
    ativos += 1; pico = Math.max(pico, ativos);
    await new Promise((ok) => setTimeout(ok, 5));
    ativos -= 1;
    return n * 2;
  });
  assert.deepEqual(r, [2, 4, 6, 8, 10]);
  assert.equal(pico, 2);
});

test('listaDeRepos separa por vírgula e espaço', () => {
  assert.deepEqual(listaDeRepos('logbook, jarvis  yield'), ['logbook', 'jarvis', 'yield']);
  assert.deepEqual(listaDeRepos(''), []);
});

// Um GitHub de mentira com um projeto, uma feature e um PR final aberto.
function githubFalso() {
  const config = Buffer.from('projeto: demo\nversao-agent-core: v5\n').toString('base64');
  const mae = { number: 2, title: 'Feature demo', state: 'open', created_at: '2026-12-01T10:00:00Z', closed_at: null, updated_at: '2026-12-04T10:00:00Z',
    labels: [], html_url: 'https://github.com/airbruno/demo/issues/2',
    body: '## Sua vez\n- Fazer merge do PR final [#7](https://github.com/airbruno/demo/pull/7)\n\n## Objetivo\nx\nTópicos: nenhum\n\n## Tarefas\n- #3 a\n' };
  const tarefa = { number: 3, title: 'Tarefa a', state: 'closed', created_at: '2026-12-01T11:00:00Z', closed_at: '2026-12-02T11:00:00Z', updated_at: '2026-12-02T11:00:00Z',
    labels: [], html_url: 'https://github.com/airbruno/demo/issues/3', body: '## Critério de pronto\ny' };
  const sha = 'c'.repeat(40);
  const prFinal = { number: 7, title: 'Feature #2', state: 'open', created_at: '2026-12-03T10:00:00Z', updated_at: '2026-12-04T10:00:00Z', merged_at: null,
    base: { ref: 'main' }, head: { sha, ref: 'feature/2-demo' }, html_url: 'https://github.com/airbruno/demo/pull/7', body: 'Feature #2' };
  // Marcadores do merge automático (sem tópico sensível): sem eles, o PR final seria "tópico sensível".
  const comentario = (numero, body, editado = false) => ({ issue_url: `https://api.github.com/repos/airbruno/demo/issues/${numero}`, body,
    created_at: '2026-12-04T08:00:00Z', updated_at: editado ? '2026-12-04T08:05:00Z' : '2026-12-04T08:00:00Z', user: { login: 'agentes' }, author_association: 'COLLABORATOR' });
  const comentarios = [
    comentario(2, 'Registro do plano\nBranch da feature: feature/2-demo\nTópicos: nenhum\nJurídico: não'),
    comentario(7, `Revisão do PR final\nCommit: ${sha}\nTópicos: nenhum\nVeredito: APROVADO\nJurídico: não`),
    comentario(7, `Classificação de tópicos: nenhum\nCommit: ${sha}`),
  ];
  const rotas = {
    '/repos/airbruno/demo': { name: 'demo', full_name: 'airbruno/demo', owner: { login: 'airbruno' } },
    '/repos/airbruno/demo/contents/config.md': { encoding: 'base64', content: config },
    '/repos/airbruno/demo/issues': [mae, tarefa],
    '/repos/airbruno/demo/pulls': [prFinal],
    '/repos/airbruno/demo/issues/comments': comentarios,
    '/repos/airbruno/demo/issues/7/events': [],
    '/repos/airbruno/demo/issues/2/events': [{ event: 'assigned', created_at: '2026-12-04T09:00:00Z', assignee: { login: 'airbruno' } }],
    '/repos/airbruno/knowledge-vault/pulls': [],
  };
  const pedidos = [];
  const fetchFn = async (url, op) => {
    const u = new URL(url);
    pedidos.push(u.pathname + u.search);
    const dados = rotas[u.pathname.toLowerCase()]; // o GitHub não diferencia a caixa de dono e repositório
    if (dados === undefined) return resp(404, {});
    const etag = `"${createHash('sha1').update(JSON.stringify(dados)).digest('hex')}"`; // muda com o conteúdo, como no GitHub
    if (op.headers['If-None-Match'] === etag) return resp(304, null);
    return resp(200, dados, { etag });
  };
  return { fetchFn, pedidos, rotas, comentario };
}

test('fonte ao vivo: descobre, calcula e reaproveita o ETag na leitura seguinte', async () => {
  const { fetchFn, pedidos } = githubFalso();
  const agora = () => new Date('2026-12-04T12:00:00Z');
  const fonte = criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora });
  const r = await fonte.ler();
  assert.equal(r.ok, true, r.mensagem);
  const e = r.doc.escopos.demo;
  assert.equal(e.features[0].estado, 'aguardando-merge');
  assert.equal(e.features[0].feitas, 1);
  assert.equal(e.prs[0].estado, 'aguardando-merge');
  assert.equal(e.suaVez[0].acao, 'fazer-merge');
  const primeira = pedidos.length;
  const r2 = await fonte.ler();
  assert.equal(r2.ok, true);
  assert.equal(r2.uso.reaproveitadas > 0, true);
  assert.equal(pedidos.length - primeira > 0, true);
  // a descoberta não se repete dentro de 10 minutos
  assert.equal(pedidos.slice(primeira).filter((p) => p.endsWith('/contents/config.md')).length, 0);
  assert.deepEqual(r2.doc.escopos.demo.features, e.features);
});

test('fonte ao vivo: classificação editada ou ausente deixa o PR final em tópico sensível; a branch vem da head', async () => {
  const agora = () => new Date('2026-12-04T12:00:00Z');
  const estado = async (mudar) => {
    const { fetchFn, rotas, comentario } = githubFalso();
    mudar(rotas, comentario);
    const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora }).ler();
    assert.equal(r.ok, true, r.mensagem);
    return r.doc.escopos.demo.prs[0].estado;
  };
  assert.equal(await estado(() => {}), 'aguardando-merge');
  const sha = 'c'.repeat(40);
  assert.equal(await estado((rotas, comentario) => { rotas['/repos/airbruno/demo/issues/comments'][2] = comentario(7, `Classificação de tópicos: nenhum\nCommit: ${sha}`, true); }), 'topico-sensivel');
  assert.equal(await estado((rotas) => { rotas['/repos/airbruno/demo/issues/comments'].pop(); }), 'topico-sensivel');
  assert.equal(await estado((rotas) => { delete rotas['/repos/airbruno/demo/issues/comments'][2].updated_at; }), 'topico-sensivel');
  assert.equal(await estado((rotas) => { delete rotas['/repos/airbruno/demo/issues/comments'][2].created_at; }), 'topico-sensivel');
  assert.equal(await estado((rotas) => { const x = rotas['/repos/airbruno/demo/issues/comments'][2]; delete x.created_at; delete x.updated_at; }), 'topico-sensivel');
  assert.equal(await estado((rotas) => { rotas['/repos/airbruno/demo/pulls'][0].head.ref = 'feature/9-outra'; }), 'topico-sensivel');
});

test('fonte ao vivo: mudança no GitHub aparece na leitura seguinte', async () => {
  const { fetchFn, rotas } = githubFalso();
  const fonte = criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora: () => new Date('2026-12-04T12:00:00Z') });
  assert.equal((await fonte.ler()).doc.escopos.demo.prs.length, 1);
  rotas['/repos/airbruno/demo/pulls'] = [];
  rotas['/repos/airbruno/demo/issues'][0].updated_at = '2026-12-04T11:30:00Z'; // no GitHub, toda mudança mexe no updated_at: é o que a sonda vê
  assert.equal((await fonte.ler()).doc.escopos.demo.prs.length, 0);
});

test('fonte ao vivo: erros viram resultado, sem lançar e sem o token', async () => {
  const f401 = criarFonte({ token: 'segredo', dono: 'airbruno', repos: ['demo'], fetchFn: async () => resp(401, {}) });
  const r = await f401.ler();
  assert.equal(r.ok, false);
  assert.equal(r.erro, 'token');
  assert.ok(!JSON.stringify(r).includes('segredo'));
  const vazio = await criarFonte({ token: 't', dono: 'airbruno', repos: ['x'], fetchFn: async () => resp(404, {}) }).ler();
  assert.equal(vazio.erro, 'caminho');
  const invalido = await criarFonte({ token: 't', dono: '../x', fetchFn: async () => { throw new Error('não devia chamar'); } }).ler();
  assert.equal(invalido.erro, 'caminho');
});

test('fonte ao vivo: conexão ruim no vault não derruba a leitura; projeto que falha mostra a última leitura boa', async () => {
  const { fetchFn, rotas } = githubFalso();
  const agora = () => new Date('2026-12-04T12:00:00Z');
  const semVault = async (url, op) => { if (url.includes('knowledge-vault')) throw new TypeError('rede'); return fetchFn(url, op); };
  const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: semVault, agora, esperaRede: 1 }).ler();
  assert.equal(r.ok, true, r.mensagem);
  assert.ok(r.avisos.some((a) => /vault/.test(a)));

  let cair = false;
  const instavel = async (url, op) => { if (cair && url.includes('/repos/airbruno/demo/')) throw new TypeError('rede'); return fetchFn(url, op); };
  const fonte = criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: instavel, agora, esperaRede: 1 });
  const boa = await fonte.ler();
  assert.equal(boa.ok, true, boa.mensagem);
  cair = true;
  rotas['/repos/airbruno/demo/pulls'] = [];
  const ruim = await fonte.ler({ completo: true });
  assert.equal(ruim.ok, true, ruim.mensagem);
  assert.deepEqual(ruim.doc.escopos.demo.prs, boa.doc.escopos.demo.prs); // a leitura anterior, não um projeto vazio
  assert.ok(ruim.avisos.some((a) => /airbruno\/demo: não consegui ler agora; mostrando a leitura de/.test(a)));
});

test('fonte ao vivo: vault fora do alcance do token só tira as notas', async () => {
  const { fetchFn } = githubFalso();
  const com403 = async (url, op) => (url.includes('knowledge-vault') ? resp(403, {}, { 'x-ratelimit-remaining': '50' }) : fetchFn(url, op));
  const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: com403, agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
  assert.equal(r.ok, true);
  assert.equal(r.doc.escopos.geral.metricas.conhecimento[0].valor, 0);
});

test('fonte ao vivo: token sem Checks não derruba o painel e vira aviso', async () => {
  const { fetchFn, rotas } = githubFalso();
  rotas['/repos/airbruno/demo/contents/config.md'] = { encoding: 'base64', content: Buffer.from('projeto: demo\nversao-agent-core: v5\nci-externo: xcode-cloud\n').toString('base64') };
  const sem = async (url, op) => (url.includes('/check-runs') ? resp(403, {}, { 'x-ratelimit-remaining': '50' }) : fetchFn(url, op));
  const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: sem, agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
  assert.equal(r.ok, true, r.mensagem);
  assert.equal(r.doc.escopos.demo.prs.length, 1);
  assert.match(r.avisos[0], /checks do CI externo/);
});

test('fonte ao vivo: lê execuções do Actions (lista embrulhada) e aprovações pendentes', async () => {
  const { fetchFn, rotas } = githubFalso();
  const run = (id, conclusao, status = 'completed') => ({ id, name: 'CI', status, conclusion: conclusao, head_sha: 'abc', head_branch: 'feature/2-x', pull_requests: [{ number: 7 }],
    created_at: '2026-12-04T09:00:00Z', html_url: `https://github.com/airbruno/demo/actions/runs/${id}`, event: 'pull_request' });
  const comActions = async (url, op) => {
    const u = new URL(url);
    if (u.pathname.endsWith('/actions/runs')) {
      if (u.searchParams.get('status') === 'waiting') return resp(200, { workflow_runs: [run(9, null, 'waiting')] });
      if (u.searchParams.get('status') === 'action_required') return resp(200, { workflow_runs: [] });
      return resp(200, { workflow_runs: [run(1, 'failure'), run(2, 'success')] });
    }
    return fetchFn(url, op);
  };
  void rotas;
  const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: comActions, agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
  assert.equal(r.ok, true, r.mensagem);
  const m = (id) => Object.values(r.doc.escopos.demo.metricas).flat().find((x) => x.id === id);
  assert.equal(m('execucoes-ci-com-falha').valor, 1);
  assert.equal(m('taxa-falha-ci').valor, 0.5);
  assert.ok(r.doc.escopos.demo.suaVez.some((v) => v.acao === 'aprovar-execucao' && v.link.endsWith('/runs/9')));
});

test('fonte ao vivo: token sem Actions não derruba o painel e vira um aviso só', async () => {
  const { fetchFn } = githubFalso();
  const sem = async (url, op) => (url.includes('/actions/runs') ? resp(403, {}, { 'x-ratelimit-remaining': '50' }) : fetchFn(url, op));
  const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: sem, agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
  assert.equal(r.ok, true, r.mensagem);
  assert.equal(r.avisos.filter((a) => a.includes('Actions')).length, 1);
  assert.equal(Object.values(r.doc.escopos.demo.metricas).flat().find((x) => x.id === 'execucoes-ci-com-falha').valor, 0);
});

test('github: 403 sem cabeçalhos de limite, mas com a mensagem do limite secundário, vira "limite"', async () => {
  const gh = criarGitHub({ token: 't', agora: () => 1000, fetchFn: async () => ({ ...resp(403, { message: 'You have exceeded a secondary rate limit.' }, { 'x-ratelimit-remaining': '4000' }) }) });
  const e = await gh.get('/x').catch((x) => x);
  assert.equal(e.codigo, 'limite');
  assert.equal(e.ate, 61_000);
});

test('github: 5xx passageiro ganha uma segunda tentativa; persistente vira erro de rede', async () => {
  let n = 0;
  const gh = criarGitHub({ token: 't', espera5xx: 0, fetchFn: async () => { n += 1; return n === 1 ? resp(502, {}) : resp(200, { ok: 1 }); } });
  assert.deepEqual(await gh.get('/x'), { ok: 1 });
  const sempre = criarGitHub({ token: 't', espera5xx: 0, fetchFn: async () => resp(502, {}) });
  assert.equal((await sempre.get('/x').catch((e) => e)).codigo, 'rede');
});

test('github: o cache descarta URLs que o ciclo não pediu', async () => {
  const pedidos = [];
  const gh = criarGitHub({ token: 't', fetchFn: async (url, op) => { pedidos.push(op.headers['If-None-Match'] ?? null); return resp(200, {}, { etag: '"e"' }); } });
  gh.iniciarCiclo(); await gh.get('/a'); await gh.get('/b'); gh.encerrarCiclo();
  gh.iniciarCiclo(); await gh.get('/a'); gh.encerrarCiclo();   // /b ficou de fora e sai do cache
  gh.iniciarCiclo(); await gh.get('/b'); gh.encerrarCiclo();
  assert.deepEqual(pedidos, [null, null, '"e"', null]);
});

test('idDoProjeto: kebab-case válido, repositório com maiúsculas e nomes fora do padrão', () => {
  assert.equal(idDoProjeto('logbook', 'Logbook'), 'logbook');
  assert.equal(idDoProjeto('Meu App', 'Meu_App'), 'meu-app');
  assert.equal(idDoProjeto('', 'Pronto Pra Linha!'), 'pronto-pra-linha');
  assert.equal(idDoProjeto(undefined, '___'), 'projeto');
});

test('fonte ao vivo: dono com outra caixa e dois repositórios com o mesmo projeto', async () => {
  const { fetchFn, rotas } = githubFalso();
  rotas['/repos/airbruno/demo2'] = { name: 'demo2', full_name: 'airbruno/demo2', owner: { login: 'AirBruno' } };
  rotas['/repos/airbruno/demo2/contents/config.md'] = rotas['/repos/airbruno/demo/contents/config.md']; // também diz "projeto: demo"
  rotas['/repos/airbruno/demo2/issues'] = []; rotas['/repos/airbruno/demo2/pulls'] = []; rotas['/repos/airbruno/demo2/issues/comments'] = [];
  const r = await criarFonte({ token: 't', dono: 'AIRBRUNO', repos: ['demo', 'demo2'], fetchFn, agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
  assert.equal(r.ok, true, r.mensagem);
  assert.deepEqual(r.doc.projetos.map((p) => p.id), ['demo', 'demo-2']);
});

test('fonte ao vivo: repositório da lista que não existe vira aviso e um projeto que falha não derruba os outros', async () => {
  const { fetchFn } = githubFalso();
  const quebra = async (url, op) => (url.includes('/demo/issues/comments') ? resp(500, {}) : fetchFn(url, op));
  const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo', 'sumiu'], fetchFn: fetchFn, agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
  assert.equal(r.ok, true, r.mensagem);
  assert.ok(r.avisos.some((a) => a.includes('sumiu')));
  const q = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: quebra, agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
  assert.equal(q.ok, false); // um único projeto e ele falhou: não há o que mostrar
});

test('repositório público: marcadores de quem não tem papel no repositório são ignorados', async () => {
  const { fetchFn, rotas } = githubFalso();
  rotas['/repos/airbruno/demo'] = { ...rotas['/repos/airbruno/demo'], private: false };
  const falsa = { number: 99, title: 'Urgente', state: 'open', created_at: '2026-12-03T10:00:00Z', closed_at: null, updated_at: '2026-12-04T10:00:00Z', labels: [], html_url: 'https://github.com/airbruno/demo/issues/99',
    user: { login: 'atacante' }, author_association: 'NONE', body: '## Sua vez\n- Fazer merge urgente https://github.com/atacante/isca/pull/1\n\n## Objetivo\nx\n' };
  rotas['/repos/airbruno/demo/issues'] = [...rotas['/repos/airbruno/demo/issues'].map((i) => ({ ...i, user: { login: 'airbruno' }, author_association: 'OWNER' })), falsa];
  const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
  assert.equal(r.ok, true, r.mensagem);
  assert.deepEqual(r.doc.escopos.demo.features.map((f) => f.issue), [2]);
  assert.ok(!r.doc.escopos.demo.suaVez.some((v) => v.link.includes('atacante')));
});

test('PR aberto antigo continua aparecendo; tarefa antiga citada pela mãe é lida pelo número', async () => {
  const { fetchFn, rotas } = githubFalso();
  const antigo = { number: 5, title: 'Antigo', state: 'open', created_at: '2026-08-01T10:00:00Z', updated_at: '2026-08-02T10:00:00Z', merged_at: null,
    base: { ref: 'feature/2-x' }, head: { sha: 'old' }, html_url: 'https://github.com/airbruno/demo/pull/5', body: '' };
  const rotasPulls = rotas['/repos/airbruno/demo/pulls'];
  const comPulls = async (url, op) => {
    const u = new URL(url);
    if (u.pathname === '/repos/airbruno/demo/pulls') return resp(200, u.searchParams.get('state') === 'open' ? [...rotasPulls, antigo] : [], { etag: `"p${u.search.length}"` });
    return fetchFn(url, op);
  };
  const velha = { number: 3, title: 'Tarefa a', state: 'closed', created_at: '2026-06-01T11:00:00Z', closed_at: '2026-06-02T11:00:00Z', updated_at: '2026-06-02T11:00:00Z', labels: [], html_url: 'https://github.com/airbruno/demo/issues/3', body: '## Critério de pronto\ny' };
  rotas['/repos/airbruno/demo/issues'] = rotas['/repos/airbruno/demo/issues'].filter((i) => i.number !== 3);
  rotas['/repos/airbruno/demo/issues/3'] = velha;
  const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: comPulls, agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
  assert.equal(r.ok, true, r.mensagem);
  assert.ok(r.doc.escopos.demo.prs.some((p) => p.numero === 5));
  assert.equal(r.doc.escopos.demo.features[0].feitas, 1);
});

test('github: pedido que não responde vira erro de rede pelo tempo limite; abortar larga os pedidos', async () => {
  const preso = (url, op) => new Promise((_, falha) => { op.signal.addEventListener('abort', () => falha(new DOMException('abortado', 'AbortError'))); });
  const e = await criarGitHub({ token: 't', fetchFn: preso, tempoLimite: 20, esperaRede: 1 }).get('/x').catch((x) => x);
  assert.equal(e.codigo, 'rede');
  assert.match(e.message, /demorou/);
  const gh = criarGitHub({ token: 't', fetchFn: preso, tempoLimite: 60_000 });
  const pedido = gh.get('/x').catch((x) => x);
  gh.abortar();
  assert.equal((await pedido).codigo, 'rede');
});

test('github: 401 marca o token como recusado; 403 não', async () => {
  const com = (status) => criarGitHub({ token: 't', fetchFn: async () => resp(status, {}) }).get('/x').catch((e) => e);
  assert.equal((await com(401)).recusado, true);
  assert.equal((await com(403)).recusado, false);
  const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: async () => resp(401, {}) }).ler();
  assert.equal(r.recusado, true);
});

test('fonte ao vivo: sem mudança na sonda, o projeto é pulado e o documento do mesmo minuto é reaproveitado', async () => {
  const { fetchFn, pedidos, rotas } = githubFalso();
  let agora = new Date('2026-12-04T12:00:00Z');
  const fonte = criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora: () => agora });
  const r1 = await fonte.ler();
  assert.equal(r1.uso.ciclo.lidos, 1);
  const antes = pedidos.length;
  const r2 = await fonte.ler();
  assert.equal(r2.igual, true);
  assert.equal(r2.doc, r1.doc);
  assert.deepEqual([r2.uso.ciclo.lidos, r2.uso.ciclo.pulados], [0, 1]);
  assert.equal(pedidos.length - antes, 2, 'só as duas sondas'); // issues e actions/runs
  // outro minuto: recalcula (as idades andam), ainda sem reler o projeto
  agora = new Date('2026-12-04T12:01:10Z');
  const r3 = await fonte.ler();
  assert.equal(r3.igual, undefined);
  assert.equal(r3.uso.ciclo.pulados, 1);
  assert.notEqual(r3.doc.geradoEm, r1.doc.geradoEm);
  // mudou no GitHub: a sonda vê e o projeto é relido, com os ETags antigos ainda valendo
  rotas['/repos/airbruno/demo/issues'][0].updated_at = '2026-12-04T12:01:30Z';
  const r4 = await fonte.ler();
  assert.equal(r4.uso.ciclo.lidos, 1);
  assert.ok(r4.uso.ciclo.semCusto > 0);
  // "Atualizar" relê tudo mesmo sem mudança; depois de 5 minutos também
  assert.equal((await fonte.ler({ completo: true })).uso.ciclo.lidos, 1);
  agora = new Date('2026-12-04T12:08:00Z');
  assert.equal((await fonte.ler()).uso.ciclo.lidos, 1);
});

test('fonte ao vivo: janela de 30 dias muda o período e a série', async () => {
  const { fetchFn } = githubFalso();
  const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, dias: 30, agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
  assert.equal(r.ok, true, r.mensagem);
  assert.equal(r.doc.periodo.dias, 30);
  assert.equal(r.doc.periodo.inicio, '2026-11-04');
  assert.equal(r.doc.escopos.demo.metricas.vazao[0].serie.length, 10);
  assert.equal(r.doc.projetos[0].versao, 'v5');
});

test('token sem Contents: com a lista de repositórios, o projeto usa a branch padrão e as configurações do aparelho', async () => {
  const { fetchFn, rotas } = githubFalso();
  rotas['/repos/airbruno/demo'] = { ...rotas['/repos/airbruno/demo'], default_branch: 'main' };
  const semContents = async (url, op) => (new URL(url).pathname.endsWith('/contents/config.md') ? resp(403, { message: 'Resource not accessible by personal access token' }, { 'x-ratelimit-remaining': '4000' }) : fetchFn(url, op));
  const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: semContents, ciExterno: ['Demo'], agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
  assert.equal(r.ok, true, r.mensagem);
  assert.equal(r.doc.projetos[0].id, 'demo');
  assert.equal(r.doc.projetos[0].versao, undefined);
  assert.ok(r.avisos.some((a) => a.includes('config.md')));
  assert.equal(r.doc.escopos.demo.prs[0].tipo, 'final');
  // sem a lista, a descoberta precisa do config.md: o erro de acesso aparece
  rotas['/user/repos'] = [rotas['/repos/airbruno/demo']];
  const s = await criarFonte({ token: 't', dono: 'airbruno', repos: [], fetchFn: semContents }).ler();
  assert.equal(s.erro, 'token');
});

test('repositório público: com a lista de bots, só os bots listados contam', async () => {
  const leitura = async (bots) => {
    const { fetchFn, rotas, comentario } = githubFalso();
    rotas['/repos/airbruno/demo'] = { ...rotas['/repos/airbruno/demo'], private: false };
    rotas['/repos/airbruno/demo/issues'] = rotas['/repos/airbruno/demo/issues'].map((i) => ({ ...i, user: { login: 'airbruno' }, author_association: 'OWNER' }));
    rotas['/repos/airbruno/demo/pulls'] = rotas['/repos/airbruno/demo/pulls'].map((p) => ({ ...p, user: { login: 'airbruno' }, author_association: 'OWNER' }));
    rotas['/repos/airbruno/demo/issues/comments'] = [{ ...comentario(2, 'Execução: revisor'), user: { login: 'estranho[bot]' }, author_association: 'NONE' }];
    const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, bots, agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
    return r.doc.escopos.demo.batimentos.map((b) => b.agente);
  };
  assert.deepEqual(await leitura([]), ['revisor']);
  assert.deepEqual(await leitura(['agentes[bot]']), []);
  assert.deepEqual(await leitura(['Estranho[bot]']), ['revisor']);
});

test('agentes próprios do projeto (.claude/agents/) entram nos batimentos', async () => {
  const leitura = async (pasta) => {
    const { fetchFn, rotas, comentario } = githubFalso();
    if (pasta) rotas['/repos/airbruno/demo/contents/.claude/agents'] = pasta;
    rotas['/repos/airbruno/demo/issues/comments'] = [comentario(2, 'Execução: revisor, regulatorio e juridico (#3)')];
    const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora: () => new Date('2026-12-04T12:00:00Z') }).ler();
    assert.equal(r.ok, true);
    return r.doc.escopos.demo.batimentos.map((b) => b.agente);
  };
  assert.deepEqual(await leitura(null), ['revisor', 'juridico']);
  assert.deepEqual(await leitura([{ name: 'revisor.md', type: 'file' }, { name: 'regulatorio.md', type: 'file' }, { name: 'LEIA.txt', type: 'file' }]),
    ['revisor', 'juridico', 'regulatorio']);
});

// ---------- Canal ao vivo ----------

const corpoAoVivo = (estado) => `<!-- agent-core:ao-vivo -->\n**Sessão** · resumo\n\n\`\`\`json\n${JSON.stringify(estado)}\n\`\`\`\n`;
const sessaoBase = (mudar = {}) => ({
  v: 1, sessao: 'abcdef12', papel: 'orquestrador', estado: 'rodando', motivo: null, feature: 2, maquina: 'nuvem',
  inicio: '2026-12-04T11:00:00Z', atualizado: '2026-12-04T11:59:50Z', ferramentas: { Bash: 3, Edit: 9 }, falhas: 0,
  ultima: { ferramenta: 'Edit', quando: '2026-12-04T11:59:50Z', agente: 'implementador' }, tokens: { entrada: 10, saida: 20, cache: 30 },
  agentes: [{ agente: 'implementador', descricao: 'Tarefa #3', alvo: '#3', inicio: '2026-12-04T11:50:00Z', fim: null, estado: 'rodando', ferramentas: 9, ultimaFerramenta: 'Edit', tokens: null }],
  ...mudar,
});

test('canal ao vivo: valida o comentário campo a campo', async () => {
  const { lerSessao } = await import('../src/aovivo.mjs');
  const s = lerSessao(corpoAoVivo(sessaoBase()));
  assert.equal(s.estado, 'rodando');
  assert.deepEqual(s.ferramentas, [['Edit', 9], ['Bash', 3]]);
  assert.equal(s.agentes[0].alvo, '#3');
  assert.equal(lerSessao('outro comentário'), null);
  assert.equal(lerSessao(corpoAoVivo(sessaoBase({ v: 2 }))), null);
  assert.equal(lerSessao(corpoAoVivo(sessaoBase({ estado: 'voando' }))), null);
  assert.equal(lerSessao(corpoAoVivo(sessaoBase({ sessao: '<img src=x>' }))), null);
  assert.equal(lerSessao(`<!-- agent-core:ao-vivo -->\n\`\`\`json\n{quebrado\n\`\`\``), null);
  // Campos fora do formato caem sozinhos, sem derrubar a sessão.
  const ruim = lerSessao(corpoAoVivo(sessaoBase({ feature: 'x', tokens: { entrada: -1 }, agentes: [{ agente: '<b>', estado: 'rodando', inicio: '2026-12-04T11:50:00Z' }, { agente: 'revisor', estado: 'rodando', inicio: 'ontem' }] })));
  assert.equal(ruim.feature, null);
  assert.equal(ruim.tokens, null);
  assert.deepEqual(ruim.agentes, []);
});

test('canal ao vivo: sem sinal, encerradas antigas e autor de fora em repositório público', async () => {
  const { sessoesDoCanal, ordenarSessoes, contarSessoes, sessoesNaTela } = await import('../src/aovivo.mjs');
  const agora = Date.parse('2026-12-04T12:00:00Z');
  const c = (estado, login = 'agentes', associacao = 'COLLABORATOR') => ({ body: corpoAoVivo(estado), user: { login }, author_association: associacao,
    html_url: 'https://github.com/airbruno/demo/issues/9#issuecomment-1' });
  const lista = [
    c(sessaoBase({ sessao: 'velha', atualizado: '2026-12-04T11:40:00Z' })),             // rodando, 20 min sem publicar
    c(sessaoBase({ sessao: 'fim', estado: 'encerrada', atualizado: '2026-12-04T09:00:00Z' })), // encerrada há 3 h: some
    c(sessaoBase({ sessao: 'perm', estado: 'esperando-voce', motivo: 'Permissão para Bash' })),
    c(sessaoBase({ sessao: 'viva' })),
    c(sessaoBase({ sessao: 'intrusa' }), 'estranho', 'NONE'),
  ];
  const sessoes = ordenarSessoes(sessoesDoCanal(lista, { projeto: 'demo', repo: 'airbruno/demo', publico: true, dono: 'airbruno', agora }));
  assert.deepEqual(sessoes.map((s) => [s.sessao, s.situacao]), [['perm', 'esperando-voce'], ['viva', 'rodando'], ['velha', 'sem-sinal']]);
  assert.equal(sessoes[1].linkFeature, 'https://github.com/airbruno/demo/issues/2');
  assert.equal(contarSessoes(sessoes).agentes, 2);
  // A tela de agentes não mostra a sessão sem sinal nem a encerrada.
  const encerrada = { ...sessoes[1], sessao: 'fim', situacao: 'encerrada' };
  assert.deepEqual(sessoesNaTela([...sessoes, encerrada]).map((s) => s.sessao), ['perm', 'viva']);
  // Link de outro repositório não vai para a tela.
  const fora = sessoesDoCanal([{ ...lista[3], html_url: 'https://evil.example/x' }], { projeto: 'demo', repo: 'airbruno/demo', agora });
  assert.equal(fora[0].link, null);
});

test('canal ao vivo: ociosa há mais de 30 min some e a sessão reiniciada aparece uma vez só', async () => {
  const { sessoesDoCanal } = await import('../src/aovivo.mjs');
  const agora = Date.parse('2026-12-04T12:00:00Z');
  const c = (estado) => ({ body: corpoAoVivo(estado), user: { login: 'agentes' }, author_association: 'COLLABORATOR', html_url: 'https://github.com/airbruno/demo/issues/9#issuecomment-1' });
  const lista = [
    c(sessaoBase({ sessao: 'parada', estado: 'ocioso', atualizado: '2026-12-04T11:00:00Z' })),
    c(sessaoBase({ sessao: 'pausa', estado: 'ocioso', atualizado: '2026-12-04T11:50:00Z' })),
    c(sessaoBase({ sessao: 'dupla', estado: 'ocioso', atualizado: '2026-12-04T11:45:00Z' })),
    c(sessaoBase({ sessao: 'dupla', estado: 'rodando', atualizado: '2026-12-04T11:59:00Z' })),
  ];
  const sessoes = sessoesDoCanal(lista, { projeto: 'demo', repo: 'airbruno/demo', agora });
  assert.deepEqual(sessoes.map((s) => [s.sessao, s.situacao]).sort(), [['dupla', 'rodando'], ['pausa', 'ocioso']]);
});

test('canal ao vivo: leitura rápida com ETag, e o canal fica fora das métricas e da sonda', async () => {
  const { fetchFn: base, rotas, pedidos } = githubFalso();
  const canal = { number: 9, title: 'Agentes ao vivo (Mission Control)', state: 'open', created_at: '2026-12-04T08:00:00Z', closed_at: null,
    updated_at: '2026-12-04T11:59:59Z', labels: [{ name: 'agent-core:ao-vivo' }], html_url: 'https://github.com/airbruno/demo/issues/9', body: 'canal' };
  rotas['/repos/airbruno/demo/issues'] = [canal, ...rotas['/repos/airbruno/demo/issues']];
  const comentarioCanal = { issue_url: 'https://api.github.com/repos/airbruno/demo/issues/9', body: corpoAoVivo(sessaoBase()),
    created_at: '2026-12-04T11:00:00Z', updated_at: '2026-12-04T11:59:50Z', user: { login: 'agentes' }, author_association: 'COLLABORATOR',
    html_url: 'https://github.com/airbruno/demo/issues/9#issuecomment-1' };
  rotas['/repos/airbruno/demo/issues/comments'] = [...rotas['/repos/airbruno/demo/issues/comments'], { ...comentarioCanal, body: `${comentarioCanal.body}\nExecução: revisor` }];
  rotas['/repos/airbruno/demo/issues/9/comments'] = [comentarioCanal];
  const fetchFn = (url, op) => (url.includes('labels=agent-core') ? base(url.replace('/issues?', '/canal?'), op) : base(url, op));
  rotas['/repos/airbruno/demo/canal'] = [canal];
  const agora = () => new Date('2026-12-04T12:00:00Z');
  const fonte = criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora });
  assert.equal((await fonte.lerAoVivo()).pendente, true); // antes da primeira leitura completa
  const r = await fonte.ler();
  assert.equal(r.ok, true, r.mensagem);
  // O canal não vira issue do fluxo nem conta "Execução:".
  assert.deepEqual(r.doc.escopos.demo.batimentos ?? [], []);
  const v1 = await fonte.lerAoVivo();
  assert.equal(v1.ok, true, v1.mensagem);
  assert.equal(v1.canais, 1);
  assert.deepEqual(v1.sessoes.map((s) => [s.sessao, s.situacao, s.agentes[0].agente]), [['abcdef12', 'rodando', 'implementador']]);
  const antes = pedidos.length;
  const usadas = fonte.estado.reaproveitadas;
  const v2 = await fonte.lerAoVivo();
  assert.equal(v2.ok, true);
  assert.equal(pedidos.length - antes, 1); // só os comentários: a issue do canal fica guardada por 2 minutos
  assert.equal(fonte.estado.reaproveitadas - usadas, 1); // e voltam 304
  // A leitura completa seguinte não descarta o ETag do canal.
  await fonte.ler();
  const usadas2 = fonte.estado.reaproveitadas;
  await fonte.lerAoVivo();
  assert.equal(fonte.estado.reaproveitadas - usadas2, 1);
});

test('canal ao vivo: o exemplo tem sessões em todas as situações principais', async () => {
  const { exemploAoVivo, contarSessoes } = await import('../src/aovivo.mjs');
  const n = contarSessoes(exemploAoVivo(Date.parse('2026-12-04T12:00:00Z')));
  assert.equal(n.rodando, 1);
  assert.equal(n['esperando-voce'], 1);
  assert.equal(n.agentes, 2);
});

test('canal ao vivo: cronômetro, faixas e posição das barras', async () => {
  const { formatarDecorrido, faixasDaSessao, posicaoDaBarra } = await import('../src/aovivo.mjs');
  assert.deepEqual([12_000, 185_000, 7_620_000, 100_800_000, -5].map(formatarDecorrido), ['12 s', '3 min 05 s', '2 h 07 min', '1 d 4 h', '0 s']);
  const f = faixasDaSessao([{ agente: 'implementador', n: 1 }, { agente: 'revisor', n: 2 }, { agente: 'implementador', n: 3 }]);
  assert.deepEqual(f.map((x) => [x.agente, x.execucoes.map((e) => e.n)]), [['implementador', [1, 3]], ['revisor', [2]]]);
  assert.deepEqual(posicaoDaBarra(25, 75, 0, 100), { esquerda: 25, largura: 50 });
  assert.deepEqual(posicaoDaBarra(50, null, 0, 100), { esquerda: 50, largura: 50 });
  assert.equal(posicaoDaBarra(-10, 0, 0, 100).largura, 0.6); // barra mínima visível
});

test('fonte ao vivo: abrir o app com o cache guardado lê tudo com 304', async () => {
  const { fetchFn } = githubFalso();
  const agora = () => new Date('2026-12-04T12:00:00Z');
  const primeira = criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora });
  const r1 = await primeira.ler();
  assert.equal(r1.ok, true, r1.mensagem);
  const guardado = structuredClone(primeira.exportarCache());
  const reaberta = criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora });
  reaberta.importarCache(guardado);
  const r2 = await reaberta.ler();
  assert.equal(r2.ok, true, r2.mensagem);
  assert.deepEqual(r2.doc, r1.doc);
  // tudo o que tem ETag volta como 304; só os 404 (sem ETag) se repetem
  assert.ok(r2.uso.ciclo.semCusto > 0);
  assert.equal(r2.uso.ciclo.semCusto, guardado.length);
});

test('fonte ao vivo pela GraphQL: mesmo documento que pela REST, com menos pedidos', async () => {
  const agora = () => new Date('2026-12-04T12:00:00Z');
  const rest = githubFalso();
  const pelaRest = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: rest.fetchFn, agora }).ler();
  assert.equal(pelaRest.ok, true, pelaRest.mensagem);

  const gq = githubFalso();
  const r = gq.rotas;
  const base = { issues: r['/repos/airbruno/demo/issues'], prs: r['/repos/airbruno/demo/pulls'], comentarios: r['/repos/airbruno/demo/issues/comments'],
    eventos: { 2: r['/repos/airbruno/demo/issues/2/events'], 7: r['/repos/airbruno/demo/issues/7/events'] } };
  const consultas = [];
  const fetchFn = async (url, op) => {
    if (url.endsWith('/graphql')) {
      assert.equal(op.method, 'POST');
      const corpo = JSON.parse(op.body);
      consultas.push(corpo.query.slice(0, 13));
      return resp(200, respostaGraphql(corpo, base));
    }
    return gq.fetchFn(url, op);
  };
  const pelaGraphql = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora, graphql: true }).ler();
  assert.equal(pelaGraphql.ok, true, pelaGraphql.mensagem);
  assert.deepEqual(pelaGraphql.doc, pelaRest.doc);
  assert.ok(consultas.length >= 4);
  // As listas, os comentários e os eventos não passaram pela REST.
  assert.ok(!gq.pedidos.some((p) => /\/demo\/(issues\/comments|issues\/\d+\/events|pulls\?|issues\?(?!.*per_page=3))/.test(p)), gq.pedidos.join(' '));
  // A leitura completa seguinte é pela REST (enche o cache de ETags); depois, a GraphQL só volta sem cache.
  const n = consultas.length;
  const fonte = criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora, graphql: true });
  await fonte.ler();
  assert.ok(consultas.length > n);
  const m = consultas.length;
  const segunda = await fonte.ler({ completo: true });
  assert.deepEqual(segunda.doc, pelaRest.doc);
  await fonte.ler({ completo: true });
  assert.equal(consultas.length, m);
});

test('fonte ao vivo pela GraphQL: consulta recusada cai para a REST, avisa e não tenta de novo', async () => {
  const agora = () => new Date('2026-12-04T12:00:00Z');
  const { fetchFn: rest } = githubFalso();
  let consultas = 0;
  const fetchFn = async (url, op) => (url.endsWith('/graphql') ? (consultas += 1, resp(200, { errors: [{ message: 'Field x does not exist' }] })) : rest(url, op));
  const fonte = criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora, graphql: true });
  const r = await fonte.ler();
  assert.equal(r.ok, true, r.mensagem);
  assert.ok(r.avisos.some((a) => /GraphQL falhou.*Field x does not exist/.test(a)));
  const antes = consultas;
  await fonte.ler({ completo: true });
  assert.equal(consultas, antes);
});

test('fonte ao vivo pela GraphQL: HTTP 502 ou tempo limite caem para a REST e desligam a GraphQL', async () => {
  const agora = () => new Date('2026-12-04T12:00:00Z');
  const pelaRest = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: githubFalso().fetchFn, agora }).ler();
  const casos = {
    502: async () => resp(502, {}),
    'tempo limite': (url, op) => new Promise((_, falha) => op.signal.addEventListener('abort', () => falha(new Error('abort')))),
  };
  for (const [nome, falhaGraphql] of Object.entries(casos)) {
    const { fetchFn: rest } = githubFalso();
    let consultas = 0;
    const fetchFn = (url, op) => (url.endsWith('/graphql') ? (consultas += 1, falhaGraphql(url, op)) : rest(url, op));
    const fonte = criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora, graphql: true, esperaRede: 1, tempoLimite: 30 });
    const r = await fonte.ler();
    assert.equal(r.ok, true, `${nome}: ${r.mensagem}`);
    assert.deepEqual(r.doc, pelaRest.doc, nome);
    assert.ok(r.avisos.some((a) => /GraphQL falhou.*li pela REST/.test(a)), nome);
    const antes = consultas;
    await fonte.ler({ completo: true });
    assert.equal(consultas, antes, `${nome}: a GraphQL não é tentada de novo`);
  }
});

test('fonte ao vivo pela GraphQL: sem conexão não troca para a REST', async () => {
  const agora = () => new Date('2026-12-04T12:00:00Z');
  const { fetchFn: rest, pedidos } = githubFalso();
  const fetchFn = async (url, op) => { if (url.endsWith('/graphql')) throw new TypeError('offline'); return rest(url, op); };
  const r = await criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn, agora, graphql: true, esperaRede: 1 }).ler();
  assert.ok(!r.avisos?.some((a) => /li pela REST/.test(a)));
  assert.ok(!pedidos.some((p) => /\/demo\/issues\/comments/.test(p)), 'a REST não foi tentada');
});

test('fonte ao vivo: esquecer() tira da memória tudo o que iria para o cache do aparelho', async () => {
  const fonte = criarFonte({ token: 't', dono: 'airbruno', repos: ['demo'], fetchFn: githubFalso().fetchFn, agora: () => new Date('2026-12-04T12:00:00Z') });
  assert.equal((await fonte.ler()).ok, true);
  assert.ok(fonte.exportarCache().length > 0);
  fonte.esquecer();
  assert.deepEqual(fonte.exportarCache(), []);
});

test('fonte ao vivo: carregamento progressivo avisa a lista de projetos e cada projeto que chega', async () => {
  const { fetchFn, rotas } = githubFalso();
  rotas['/repos/airbruno/demo2'] = { name: 'demo2', full_name: 'airbruno/demo2', owner: { login: 'airbruno' } };
  rotas['/repos/airbruno/demo2/contents/config.md'] = { encoding: 'base64', content: Buffer.from('projeto: outro\nversao-agent-core: v5\n').toString('base64') };
  rotas['/repos/airbruno/demo2/issues'] = []; rotas['/repos/airbruno/demo2/pulls'] = []; rotas['/repos/airbruno/demo2/issues/comments'] = [];
  // O demo2 demora: o demo chega primeiro e o documento parcial só tem ele.
  const lento = async (url, op) => { if (url.includes('/demo2/issues/comments')) await new Promise((ok) => setTimeout(ok, 30)); return fetchFn(url, op); };
  const descobertos = [];
  const chegadas = [];
  const fonte = criarFonte({ token: 't', dono: 'airbruno', repos: ['demo', 'demo2'], fetchFn: lento, agora: () => new Date('2026-12-04T12:00:00Z') });
  const r = await fonte.ler({ aoDescobrir: (ids) => descobertos.push(ids), aoProjeto: (c) => chegadas.push(c) });
  assert.equal(r.ok, true, r.mensagem);
  assert.deepEqual(descobertos, [['demo', 'outro']]);
  assert.deepEqual(chegadas.map((c) => [c.id, c.pendentes]), [['demo', ['outro']], ['outro', []]]);
  assert.deepEqual(chegadas[0].doc.projetos.map((p) => p.id), ['demo']);
  assert.deepEqual(chegadas[1].doc.escopos.demo.features, r.doc.escopos.demo.features);
  // Um erro de quem recebe o aviso não derruba a leitura.
  const r2 = await fonte.ler({ completo: true, aoProjeto: () => { throw new Error('tela quebrou'); } });
  assert.equal(r2.ok, true);
});
