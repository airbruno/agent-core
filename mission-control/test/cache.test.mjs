// Cache das respostas do GitHub no aparelho (src/cache.mjs) e o reaproveitamento dele ao abrir o app.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { criarCacheGuardado, identidadeDoCache, VALIDADE_CACHE_MS } from '../src/cache.mjs';
import { criarGitHub } from '../src/github.mjs';

// Um IndexedDB mínimo, em memória, com a mesma ordem assíncrona de eventos. `falhar`: cota cheia.
function idbFalso({ falhar = false } = {}) {
  const lojas = new Map();
  const db = {
    createObjectStore() {},
    transaction() {
      const t = {
        objectStore: () => {
          const pedido = (fn) => { const r = { result: undefined }; queueMicrotask(() => { if (falhar) { t.onabort?.(); return; } r.result = fn(); t.oncomplete?.(); }); return r; };
          return { get: (k) => pedido(() => structuredClone(lojas.get(k))), put: (v, k) => pedido(() => { lojas.set(k, structuredClone(v)); }), delete: (k) => pedido(() => { lojas.delete(k); }) };
        },
      };
      return t;
    },
  };
  return { open() { const r = { result: db }; queueMicrotask(() => { r.onupgradeneeded?.(); r.onsuccess?.(); }); return r; }, lojas };
}

test('cache no aparelho: grava, lê só para a mesma configuração e dentro da validade, apaga', async () => {
  let agora = 1_000;
  const idb = idbFalso();
  const cache = criarCacheGuardado({ idb, agora: () => agora });
  const id = identidadeDoCache({ dono: 'AirBruno', repos: 'logbook, Yield' });
  assert.equal(id, identidadeDoCache({ dono: 'airbruno', repos: 'logbook,yield' }));
  assert.equal(await cache.ler(id), null);
  await cache.gravar(id, [['https://api.github.com/x', { etag: '"a"', dados: [1], link: '' }]]);
  assert.deepEqual(await cache.ler(id), [['https://api.github.com/x', { etag: '"a"', dados: [1], link: '' }]]);
  assert.equal(await cache.ler(identidadeDoCache({ dono: 'outro', repos: '' })), null);
  agora += VALIDADE_CACHE_MS;
  assert.equal(await cache.ler(id), null); // vencido
  agora = 1_000;
  await cache.apagar();
  assert.equal(await cache.ler(id), null);
});

test('cache no aparelho: sem IndexedDB ou com a cota cheia, nada trava nem lança', async () => {
  const sem = criarCacheGuardado({ idb: null });
  assert.equal(await sem.ler('x'), null);
  await sem.gravar('x', []);
  const cheio = criarCacheGuardado({ idb: idbFalso({ falhar: true }) });
  await cheio.gravar('x', [['u', {}]]);
  assert.equal(await cheio.ler('x'), null);
});

test('cliente: o cache exportado volta como If-None-Match e o 304 não baixa de novo', async () => {
  const resp = (status, corpo, h = {}) => ({ ok: status < 300, status, headers: { get: (k) => h[k.toLowerCase()] ?? null }, json: async () => corpo });
  const pedidos = [];
  const fetchFn = async (url, op) => { pedidos.push(op.headers['If-None-Match'] ?? null); return op.headers['If-None-Match'] === '"v1"' ? resp(304, null) : resp(200, { n: 1 }, { etag: '"v1"' }); };
  const a = criarGitHub({ token: 't', fetchFn });
  const v0 = a.versaoCache;
  await a.get('/x');
  assert.ok(a.versaoCache > v0);
  const guardado = structuredClone(a.exportarCache());
  assert.ok(!JSON.stringify(guardado).includes('"t"')); // o token não entra no cache
  const b = criarGitHub({ token: 't', fetchFn });
  b.importarCache([...guardado, ['https://evil.example/x', { etag: '"z"', dados: 1 }], ['lixo'], null]);
  assert.deepEqual(b.exportarCache().map(([u]) => u), ['https://api.github.com/x']); // só URLs da API
  assert.deepEqual(await b.get('/x'), { n: 1 });
  assert.deepEqual(pedidos, [null, '"v1"']);
  assert.equal(b.estado.reaproveitadas, 1);
});

test('enxugar: tira URLs da API e objetos de repositório, mantém html_url, issue_url e o resto', async () => {
  const { enxugar } = await import('../src/github.mjs');
  const pr = { number: 1, html_url: 'h', url: 'u', issue_url: 'i', comments_url: 'c', user: { login: 'a', avatar_url: 'x' },
    head: { ref: 'r', sha: 's', repo: { full_name: 'x' } }, _links: {}, labels: [{ name: 'n', url: 'u' }], pull_request: { url: 'u' }, body: 'corpo' };
  assert.deepEqual(enxugar(pr), { number: 1, html_url: 'h', issue_url: 'i', user: { login: 'a' }, head: { ref: 'r', sha: 's' }, labels: [{ name: 'n' }], pull_request: {}, body: 'corpo' });
  assert.ok(enxugar(pr).pull_request); // "é PR" continua verdadeiro
  assert.equal(enxugar(null), null);
});

test('cache no aparelho: vencido ou de outra configuração é apagado ao ser lido', async () => {
  let agora = 1_000;
  const idb = idbFalso();
  const cache = criarCacheGuardado({ idb, agora: () => agora });
  const id = identidadeDoCache({ dono: 'airbruno', repos: '' });
  await cache.gravar(id, [['https://api.github.com/x', { etag: '"a"', dados: [1], link: '' }]]);
  agora += VALIDADE_CACHE_MS;
  assert.equal(await cache.ler(id), null);
  assert.equal(idb.lojas.size, 0); // não fica no aparelho
  agora = 1_000;
  await cache.gravar(id, [['https://api.github.com/x', { etag: '"a"', dados: [1], link: '' }]]);
  assert.equal(await cache.ler(identidadeDoCache({ dono: 'outro', repos: '' })), null);
  assert.equal(idb.lojas.size, 0);
});
