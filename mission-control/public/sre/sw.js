// O Console SRE saiu de sre/ e foi para a raiz do Mission Control. Este service worker substitui o
// antigo de sre/: apaga os caches dele ("sre-…"), sai do ar e recarrega as abas abertas, que caem
// no redirecionamento de sre/index.html.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (evento) => {
  evento.waitUntil((async () => {
    const nomes = await caches.keys();
    await Promise.all(nomes.filter((n) => n.startsWith('sre-')).map((n) => caches.delete(n)));
    await self.registration.unregister();
    const abas = await self.clients.matchAll({ type: 'window' });
    for (const aba of abas) aba.navigate(aba.url);
  })());
});
