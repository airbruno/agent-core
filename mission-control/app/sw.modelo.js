// Service worker do Mission Control. O build (vite.config.ts) troca a versão e a lista de arquivos.
// Guarda só os arquivos do próprio app (cache primeiro). Nunca guarda pedidos às APIs do GitHub
// e da Anthropic: o token, a chave e os dados privados não entram no cache.
// Na ativação apaga os caches antigos, inclusive os do painel clássico ("mc-…") e do console em sre/ ("sre-…").
const VERSAO = '__VERSAO__';
const ARQUIVOS = [/* __ARQUIVOS__ */];
const EXEMPLO = 'exemplo/metricas.json';

self.addEventListener('install', (evento) => {
  evento.waitUntil(caches.open(VERSAO).then((c) => c.addAll([...ARQUIVOS, EXEMPLO].map((u) => new Request(u, { cache: 'reload' })))).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (evento) => {
  evento.waitUntil(
    caches.keys()
      .then((nomes) => Promise.all(nomes.filter((n) => (n.startsWith('mc-') || n.startsWith('sre-')) && n !== VERSAO).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (evento) => {
  const pedido = evento.request;
  const url = new URL(pedido.url);
  if (pedido.method !== 'GET' || url.origin !== self.location.origin) return;
  if (pedido.headers.has('Authorization')) return;
  const cache = () => caches.open(VERSAO);

  // O exemplo: rede primeiro, cache sem rede.
  if (url.pathname.endsWith('/exemplo/metricas.json')) {
    evento.respondWith(
      fetch(pedido)
        .then((r) => { if (r.ok) { const copia = r.clone(); cache().then((c) => c.put(pedido, copia)); } return r; })
        .catch(() => cache().then((c) => c.match(pedido))),
    );
    return;
  }

  // O resto do app: cache primeiro; navegação sem rede cai no index.html.
  evento.respondWith(
    cache().then((c) => c.match(pedido, { ignoreSearch: true })).then((achado) => achado || fetch(pedido).catch(() => {
      if (pedido.mode === 'navigate') return cache().then((c) => c.match('index.html'));
      return Response.error();
    })),
  );
});
