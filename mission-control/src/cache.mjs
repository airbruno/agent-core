// Cache das respostas do GitHub guardado no aparelho (IndexedDB), para a primeira leitura depois de
// abrir o app valer 304 (sem baixar de novo e sem gastar o limite da API) em vez de começar do zero.
// Guarda só o que o cliente de github.mjs já tem em memória: URL, ETag, Link e o corpo da resposta.
// Nunca o token. Vale para uma configuração (dono e repositórios) e por no máximo 7 dias: vencido ou de
// outra configuração, é apagado ao ser lido. O app o apaga quando o GitHub recusa o token e quando muda
// uma configuração da leitura (apagar o token nas configurações também conta).
// Sem DOM: recebe o `indexedDB` (no node --test, um falso).

const BANCO = 'mc-cache';
const LOJA = 'respostas';
const REGISTRO = 'github';
export const VALIDADE_CACHE_MS = 7 * 86_400_000;

export function criarCacheGuardado({ idb = globalThis.indexedDB, agora = Date.now, validade = VALIDADE_CACHE_MS } = {}) {
  let aberto = null;
  function abrir() {
    if (!idb) return Promise.resolve(null);
    aberto ??= new Promise((ok) => {
      try {
        const r = idb.open(BANCO, 1);
        r.onupgradeneeded = () => r.result.createObjectStore(LOJA);
        r.onsuccess = () => ok(r.result);
        r.onerror = () => ok(null);
        r.onblocked = () => ok(null);
      } catch { ok(null); }
    });
    return aberto;
  }
  // Uma operação; qualquer falha (cota cheia, aba privada) vira `null`, nunca uma promessa presa.
  async function operar(modo, fn) {
    const db = await abrir();
    if (!db) return null;
    return new Promise((ok) => {
      try {
        const t = db.transaction(LOJA, modo);
        const r = fn(t.objectStore(LOJA));
        t.oncomplete = () => ok(r?.result ?? null);
        t.onerror = () => ok(null);
        t.onabort = () => ok(null);
      } catch { ok(null); }
    });
  }
  return {
    // As entradas guardadas para esta `identidade`, ou null (outra configuração, vencido ou sem banco).
    async ler(identidade) {
      const g = await operar('readonly', (s) => s.get(REGISTRO));
      if (!g) return null;
      if (g.identidade !== identidade || !Array.isArray(g.entradas) || !(agora() - g.salvoEm < validade)) {
        await operar('readwrite', (s) => s.delete(REGISTRO)); // vencido ou de outra configuração: não fica no aparelho
        return null;
      }
      return g.entradas;
    },
    async gravar(identidade, entradas) {
      await operar('readwrite', (s) => s.put({ identidade, salvoEm: agora(), entradas }, REGISTRO));
    },
    async apagar() {
      await operar('readwrite', (s) => s.delete(REGISTRO));
    },
  };
}

// A configuração a que o cache pertence. Cada resposta é guardada pela URL, então o que importa é o
// token, que o app trata apagando o cache; dono e lista entram para não misturar contas.
export const identidadeDoCache = ({ dono, repos }) => JSON.stringify([String(dono ?? '').toLowerCase(), listaNormalizada(repos)]);
const listaNormalizada = (repos) => String(repos ?? '').toLowerCase().split(/[\s,]+/).filter(Boolean).join(',');
