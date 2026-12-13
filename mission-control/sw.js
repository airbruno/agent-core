// Service worker do Mission Control.
// Guarda só os arquivos do próprio app (cache primeiro). Nunca guarda pedidos à
// API do GitHub: o token e os dados privados não entram no cache. O último
// metricas.json lido fica no localStorage, sob controle do app.
// O workflow do Pages troca 'mc-dev' pelo SHA do commit: cada publicação é um cache novo.
// Só apaga os caches com o prefixo "mc-": os do Console SRE (sre/, "sre-") são dele.
const VERSAO = 'mc-dev';
const ARQUIVOS = [
  './',
  'index.html',
  'estilo.css',
  'src/app.mjs',
  'src/dados.mjs',
  'src/vivo.mjs',
  'src/coletar.mjs',
  'src/calcular.mjs',
  'src/github.mjs',
  'src/aovivo.mjs',
  'src/cache.mjs',
  'src/graphql.mjs',
  'manifest.webmanifest',
  'fontes/inter.woff2',
  'fontes/space-grotesk.woff2',
  'icones/icone.svg',
  'icones/icone-180.png',
  'icones/icone-192.png',
  'icones/icone-512.png',
];
const EXEMPLO = 'exemplo/metricas.json';

self.addEventListener('install', (evento) => {
  evento.waitUntil(caches.open(VERSAO).then((c) => c.addAll([...ARQUIVOS, EXEMPLO].map((u) => new Request(u, { cache: 'reload' })))).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (evento) => {
  evento.waitUntil(
    caches.keys()
      .then((nomes) => Promise.all(nomes.filter((n) => n.startsWith('mc-') && n !== VERSAO).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (evento) => {
  const pedido = evento.request;
  const url = new URL(pedido.url);
  // Só a própria origem e só GET. A API do GitHub passa direto, sem cache.
  if (pedido.method !== 'GET' || url.origin !== self.location.origin) return;
  if (pedido.headers.has('Authorization')) return;

  // O exemplo: rede primeiro, cache como reserva.
  if (url.pathname.endsWith('/' + EXEMPLO)) {
    evento.respondWith(
      fetch(pedido)
        .then((r) => { if (r.ok) { const copia = r.clone(); caches.open(VERSAO).then((c) => c.put(pedido, copia)); } return r; })
        .catch(() => caches.match(pedido)),
    );
    return;
  }

  // Arquivos do app: cache primeiro; navegação cai no index.html sem rede.
  evento.respondWith(
    caches.match(pedido, { ignoreSearch: true }).then((achado) => achado || fetch(pedido).catch(() => {
      if (pedido.mode === 'navigate') return caches.match('index.html');
      return Response.error();
    })),
  );
});

// Toque no aviso de "algo quebrou": volta para o painel aberto, ou abre um.
self.addEventListener('notificationclick', (evento) => {
  evento.notification.close();
  evento.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((janelas) => {
      const aberta = janelas.find((j) => j.url.startsWith(self.registration.scope));
      return aberta ? aberta.focus() : self.clients.openWindow(self.registration.scope);
    }),
  );
});
