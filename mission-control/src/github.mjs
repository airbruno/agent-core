// Cliente só de leitura da API do GitHub para o Mission Control.
// Sem DOM e sem armazenamento: roda no navegador e no `node --test`.
//
// Tempo real sem repositório de dados: o painel pergunta ao GitHub e usa ETag.
// Uma resposta 304 (nada mudou) devolve o que já está em memória e, no GitHub,
// não conta no limite de uso da API. O token só vai no cabeçalho Authorization:
// nunca em URL, mensagem de erro, console ou DOM.

export const API = 'https://api.github.com';

// erro: rede | token | caminho | limite
export class ErroGitHub extends Error {
  constructor(codigo, mensagem, { ate = null } = {}) {
    super(mensagem);
    this.name = 'ErroGitHub';
    this.codigo = codigo;
    this.ate = ate; // limite: instante (ms) em que a API volta
  }
}

const proxima = (link) => /<([^>]+)>;\s*rel="next"/.exec(link ?? '')?.[1] ?? null;

// Só aceita a própria API: um Link adulterado não leva o token para outro host.
const daApi = (url, api) => url === api || url.startsWith(`${api}/`);

export function criarGitHub({ token, fetchFn = fetch, api = API, agora = Date.now, espera5xx = 500 } = {}) {
  const memoria = new Map(); // url -> { etag, dados, link }
  let usadas = new Set();    // URLs pedidas no ciclo atual: o resto do cache é descartado ao fim
  const estado = { restante: null, reinicia: null, requisicoes: 0, reaproveitadas: 0 };

  const url = (caminho, params) => {
    const q = params && Object.keys(params).length ? `?${new URLSearchParams(params)}` : '';
    return `${api}${caminho}${q}`;
  };

  function limite(r) {
    const restante = r.headers?.get?.('x-ratelimit-remaining');
    const reinicia = r.headers?.get?.('x-ratelimit-reset');
    if (restante !== null && restante !== undefined) estado.restante = Number(restante);
    if (reinicia !== null && reinicia !== undefined) estado.reinicia = Number(reinicia) * 1000;
  }

  // Resultado: { dados, link }. 404 devolve dados nulos.
  async function pedir(endereco) {
    if (!daApi(endereco, api)) throw new ErroGitHub('caminho', 'Endereço fora da API do GitHub.');
    usadas.add(endereco);
    const guardado = memoria.get(endereco);
    const cabecalhos = {
      Authorization: `Bearer ${token}`,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
    };
    if (guardado?.etag) cabecalhos['If-None-Match'] = guardado.etag;
    let r;
    for (let tentativa = 0; ; tentativa += 1) {
      try {
        r = await fetchFn(endereco, { method: 'GET', cache: 'no-store', headers: cabecalhos });
      } catch {
        throw new ErroGitHub('rede', 'Sem conexão com o GitHub.');
      }
      if (r.status < 500 || tentativa >= 1) break; // 5xx passageiro do GitHub: uma segunda tentativa
      await new Promise((ok) => setTimeout(ok, espera5xx));
    }
    estado.requisicoes += 1;
    limite(r);
    if (r.status === 304 && guardado) { estado.reaproveitadas += 1; return guardado; }
    if (r.status === 401) throw new ErroGitHub('token', 'Token inválido ou expirado.');
    if (r.status === 403 || r.status === 429) {
      const espera = Number(r.headers?.get?.('retry-after'));
      // O limite secundário pode vir como 403 sem cabeçalhos de limite; a mensagem do corpo o entrega.
      let mensagem = '';
      try { mensagem = String((await r.json())?.message ?? ''); } catch { /* corpo ausente */ }
      const secundario = /rate limit|abuse/i.test(mensagem);
      if (r.status === 429 || estado.restante === 0 || espera || secundario) {
        const ate = espera ? agora() + espera * 1000 : estado.restante === 0 ? estado.reinicia : agora() + 60_000;
        throw new ErroGitHub('limite', 'Limite de uso da API do GitHub atingido. O painel volta sozinho quando liberar.', { ate });
      }
      throw new ErroGitHub('token', 'O token não tem acesso a este repositório ou a esta leitura.');
    }
    if (r.status === 404) return { dados: null, link: '' };
    if (!r.ok) throw new ErroGitHub('rede', `O GitHub respondeu HTTP ${r.status}.`);
    let dados;
    try { dados = await r.json(); } catch { throw new ErroGitHub('rede', 'Resposta do GitHub ilegível.'); }
    const item = { etag: r.headers?.get?.('etag') ?? null, dados, link: r.headers?.get?.('link') ?? '' };
    if (item.etag) memoria.set(endereco, item);
    return item;
  }

  return {
    estado,
    esquecer: () => memoria.clear(),
    // Início e fim de um ciclo de leitura: o fim descarta do cache as URLs que o ciclo não pediu.
    iniciarCiclo: () => { usadas = new Set(); },
    encerrarCiclo: () => { for (const url of [...memoria.keys()]) if (!usadas.has(url)) memoria.delete(url); },
    async get(caminho, params) {
      return (await pedir(url(caminho, params))).dados;
    },
    // Lê todas as páginas; `parar(item)` verdadeiro encerra a leitura.
    // `chave`: a lista vem dentro de um objeto (por exemplo `workflow_runs`).
    async paginar(caminho, params, parar, chave = null) {
      let endereco = url(caminho, { per_page: 100, ...(params ?? {}) });
      const itens = [];
      while (endereco) {
        const { dados, link } = await pedir(endereco);
        const lista = chave ? dados?.[chave] : dados;
        if (!Array.isArray(lista)) break;
        for (const item of lista) {
          if (parar && parar(item)) return itens;
          itens.push(item);
        }
        endereco = proxima(link);
      }
      return itens;
    },
  };
}

// Executa as tarefas com no máximo `limite` ao mesmo tempo; a ordem do resultado é a da entrada.
export async function emParalelo(itens, limite, tarefa) {
  const resultado = new Array(itens.length);
  let proximo = 0;
  const trabalhador = async () => {
    while (proximo < itens.length) {
      const i = proximo;
      proximo += 1;
      resultado[i] = await tarefa(itens[i], i);
    }
  };
  await Promise.all(Array.from({ length: Math.min(limite, itens.length) }, trabalhador));
  return resultado;
}
