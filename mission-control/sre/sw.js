// Service worker do Console SRE (escopo: a pasta sre/).
// Guarda só os arquivos do próprio app (cache primeiro). Nunca guarda pedidos às APIs do
// GitHub e da Anthropic: o token, a chave e os dados privados não entram no cache.
// O workflow do Pages troca 'sre-dev' pelo SHA do commit: cada publicação é um cache novo.
// Só apaga os caches com o prefixo "sre-": os do painel clássico ("mc-") são dele.
const VERSAO = 'sre-dev';
const ARQUIVOS = [
  './',
  'index.html',
  'sre.css',
  'src/console.mjs',
  'src/claude.mjs',
  'src/agente.mjs',
  'src/ferramentas.mjs',
  'src/prompts.mjs',
  'src/markdown.mjs',
  '../src/dados.mjs',
  '../src/vivo.mjs',
  '../src/coletar.mjs',
  '../src/calcular.mjs',
  '../src/github.mjs',
  '../src/aovivo.mjs',
  '../src/cache.mjs',
  '../src/graphql.mjs',
  '../fontes/space-grotesk.woff2',
  '../icones/icone.svg',
  '../icones/icone-180.png',
];
const EXEMPLO = '../exemplo/metricas.json';

self.addEventListener('install', (evento) => {
  evento.waitUntil(caches.open(VERSAO).then((c) => c.addAll([...ARQUIVOS, EXEMPLO].map((u) => new Request(u, { cache: 'reload' })))).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (evento) => {
  evento.waitUntil(
    caches.keys()
      .then((nomes) => Promise.all(nomes.filter((n) => n.startsWith('sre-') && n !== VERSAO).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (evento) => {
  const pedido = evento.request;
  const url = new URL(pedido.url);
  if (pedido.method !== 'GET' || url.origin !== self.location.origin) return;
  if (pedido.headers.has('Authorization')) return;
  const cache = () => caches.open(VERSAO);

  if (url.pathname.endsWith('/exemplo/metricas.json')) {
    evento.respondWith(
      fetch(pedido)
        .then((r) => { if (r.ok) { const copia = r.clone(); cache().then((c) => c.put(pedido, copia)); } return r; })
        .catch(() => cache().then((c) => c.match(pedido))),
    );
    return;
  }

  // Só o cache deste app (o painel clássico tem o dele): cache primeiro; navegação cai no index.html sem rede.
  evento.respondWith(
    cache().then((c) => c.match(pedido, { ignoreSearch: true })).then((achado) => achado || fetch(pedido).catch(() => {
      if (pedido.mode === 'navigate') return cache().then((c) => c.match('index.html'));
      return Response.error();
    })),
  );
});
