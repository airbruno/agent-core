// Cliente só de leitura da API do GitHub para o Mission Control.
// Sem DOM e sem armazenamento: roda no navegador e no `node --test`.
//
// Tempo real sem repositório de dados: o painel pergunta ao GitHub e usa ETag.
// Uma resposta 304 (nada mudou) devolve o que já está em memória e, no GitHub,
// não conta no limite de uso da API. O token só vai no cabeçalho Authorization:
// nunca em URL, mensagem de erro, console ou DOM.
// Todo pedido tem tempo limite: um fetch que nunca responde vira erro de rede, não um painel preso.

export const API = 'https://api.github.com';

// erro: rede | token | caminho | limite | graphql (consulta recusada pela GraphQL)
export class ErroGitHub extends Error {
  constructor(codigo, mensagem, { ate = null, recusado = false } = {}) {
    super(mensagem);
    this.name = 'ErroGitHub';
    this.codigo = codigo;
    this.recusado = recusado; // 401: o GitHub não aceita mais este token
    this.ate = ate; // limite: instante (ms) em que a API volta
  }
}

// Tira das respostas o que o painel nunca lê e que pesa (as dezenas de URLs da API em cada usuário,
// os objetos de repositório dentro de PRs e execuções): o cache em memória e o guardado no aparelho
// encolhem perto de dez vezes. Ficam `html_url` (os links da tela) e `issue_url` (o número do comentário).
const FICA_URL = new Set(['html_url', 'issue_url']);
const SAI = new Set(['url', '_links', 'reactions', 'performed_via_github_app', 'repo', 'repository', 'head_repository', 'head_commit', 'sub_issues_summary', 'issue_dependencies_summary']);
export function enxugar(v) {
  if (Array.isArray(v)) return v.map(enxugar);
  if (!v || typeof v !== 'object') return v;
  const o = {};
  for (const [k, x] of Object.entries(v)) {
    if (SAI.has(k) || (k.endsWith('_url') && !FICA_URL.has(k))) continue;
    o[k] = enxugar(x);
  }
  return o;
}

const proxima = (link) => /<([^>]+)>;\s*rel="next"/.exec(link ?? '')?.[1] ?? null;

// Só aceita a própria API: um Link adulterado não leva o token para outro host.
const daApi = (url, api) => url === api || url.startsWith(`${api}/`);

// `enxugado`: as respostas saem sem o que o painel não usa (`enxugar`); só a fonte do painel liga.
export function criarGitHub({ token, fetchFn = fetch, api = API, agora = Date.now, espera5xx = 500, tempoLimite = 20_000, repeticoes = 2, esperaRede = 1000, enxugado = false } = {}) {
  const memoria = new Map(); // url -> { etag, dados, link }
  let versao = 0;            // muda quando o cache muda: o app só regrava o guardado no aparelho quando há novidade
  let usadas = new Set();    // URLs pedidas no ciclo atual: o resto do cache é descartado ao fim
  const emCurso = new Set(); // AbortController de cada pedido em andamento
  // `expira`: validade do token (ms), quando o GitHub a informa e o navegador deixa ler o cabeçalho.
  const estado = { restante: null, reinicia: null, requisicoes: 0, reaproveitadas: 0, expira: null, restanteGraphql: null };

  const url = (caminho, params) => {
    const q = params && Object.keys(params).length ? `?${new URLSearchParams(params)}` : '';
    return `${api}${caminho}${q}`;
  };

  function limite(r) {
    const restante = r.headers?.get?.('x-ratelimit-remaining');
    const reinicia = r.headers?.get?.('x-ratelimit-reset');
    // A GraphQL tem limite próprio (pontos): não se mistura com o da REST, que o app acompanha.
    if (r.headers?.get?.('x-ratelimit-resource') === 'graphql') {
      if (restante !== null && restante !== undefined) estado.restanteGraphql = Number(restante);
      return;
    }
    if (restante !== null && restante !== undefined) estado.restante = Number(restante);
    if (reinicia !== null && reinicia !== undefined) estado.reinicia = Number(reinicia) * 1000;
    const expira = Date.parse(String(r.headers?.get?.('github-authentication-token-expiration') ?? '').replace(' UTC', 'Z').replace(' ', 'T'));
    if (Number.isFinite(expira)) estado.expira = expira;
  }

  // Resultado: { dados, link }. 404 devolve dados nulos.
  let abortadoEm = 0; // abortar() de fora: não repete
  // `corpo`: POST sem ETag e sem cache (a GraphQL).
  async function pedir(endereco, corpo = null) {
    if (!daApi(endereco, api)) throw new ErroGitHub('caminho', 'Endereço fora da API do GitHub.');
    if (!corpo) usadas.add(endereco);
    const marca = abortadoEm;
    for (let tentativa = 0; ; tentativa += 1) {
      const controle = new AbortController();
      const relogio = setTimeout(() => controle.abort(), tempoLimite);
      emCurso.add(controle);
      try {
        return await pedirComLimite(endereco, controle.signal, corpo);
      } catch (e) {
        // Rede instável: um pedido perdido ou lento não derruba o projeto inteiro.
        if (e instanceof ErroGitHub && abortadoEm !== marca) e.abortado = true; // largado por abortar(): quem chamou não troca de caminho
        if (!(e instanceof ErroGitHub) || e.codigo !== 'rede' || e.semRepetir || tentativa >= repeticoes || e.abortado) throw e;
        await new Promise((ok) => setTimeout(ok, esperaRede * 2 ** tentativa));
        // abortar() durante a espera: o pedido não é refeito em segundo plano.
        if (abortadoEm !== marca) { e.abortado = true; throw e; }
      } finally {
        clearTimeout(relogio);
        emCurso.delete(controle);
      }
    }
  }

  async function pedirComLimite(endereco, signal, corpo = null) {
    const guardado = corpo ? null : memoria.get(endereco);
    const cabecalhos = {
      Authorization: `Bearer ${token}`,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
    };
    if (guardado?.etag) cabecalhos['If-None-Match'] = guardado.etag;
    let r;
    for (let tentativa = 0; ; tentativa += 1) {
      try {
        r = await fetchFn(endereco, corpo
          ? { method: 'POST', cache: 'no-store', headers: { ...cabecalhos, 'Content-Type': 'application/json' }, body: JSON.stringify(corpo), signal }
          : { method: 'GET', cache: 'no-store', headers: cabecalhos, signal });
      } catch {
        if (signal.aborted) throw new ErroGitHub('rede', 'O GitHub demorou demais para responder.');
        // `semConexao`: o pedido nem chegou ao GitHub (a leitura pela GraphQL não troca para a REST).
        throw Object.assign(new ErroGitHub('rede', 'Sem conexão com o GitHub.'), { semConexao: true });
      }
      if (r.status < 500 || tentativa >= 1) break; // 5xx passageiro do GitHub: uma segunda tentativa
      await new Promise((ok) => setTimeout(ok, espera5xx));
    }
    estado.requisicoes += 1;
    limite(r);
    if (r.status === 304 && guardado) { estado.reaproveitadas += 1; return guardado; }
    if (r.status === 401) throw new ErroGitHub('token', 'Token inválido ou expirado.', { recusado: true });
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
    // Resposta HTTP de erro: o 5xx já teve a segunda tentativa acima; não se repete de novo.
    if (!r.ok) throw Object.assign(new ErroGitHub('rede', `O GitHub respondeu HTTP ${r.status}.`), { semRepetir: true });
    let dados;
    try { dados = await r.json(); } catch { throw new ErroGitHub('rede', signal.aborted ? 'O GitHub demorou demais para responder.' : 'Resposta do GitHub ilegível.'); }
    if (corpo) return { dados, link: '' };
    const item = { etag: r.headers?.get?.('etag') ?? null, dados: enxugado ? enxugar(dados) : dados, link: r.headers?.get?.('link') ?? '' };
    if (item.etag) { memoria.set(endereco, item); versao += 1; }
    return item;
  }

  return {
    estado,
    esquecer: () => memoria.clear(),
    // Início e fim de um ciclo de leitura: o fim descarta do cache as URLs que o ciclo não pediu.
    iniciarCiclo: () => { usadas = new Set(); },
    // `manter(url)`: URLs que o ciclo pulou de propósito (repositório sem mudança) e continuam valendo.
    encerrarCiclo: (manter = null) => { for (const url of [...memoria.keys()]) if (!usadas.has(url) && !(manter && manter(url))) { memoria.delete(url); versao += 1; } },
    // Cache guardado no aparelho (cache.mjs): sai e entra como lista de [url, { etag, dados, link }].
    get versaoCache() { return versao; },
    // Há alguma resposta guardada com este começo de URL (o cache do aparelho já tem o projeto)?
    temCache: (prefixo) => [...memoria.keys()].some((u) => u.toLowerCase().startsWith(prefixo.toLowerCase())),
    exportarCache: () => [...memoria.entries()],
    importarCache(entradas) {
      for (const e of Array.isArray(entradas) ? entradas : []) {
        const [u, item] = Array.isArray(e) ? e : [];
        if (typeof u === 'string' && daApi(u, api) && item && typeof item.etag === 'string' && !memoria.has(u)) memoria.set(u, { etag: item.etag, dados: item.dados, link: String(item.link ?? '') });
      }
    },
    // Larga os pedidos em andamento (aba oculta ou configuração trocada).
    abortar: () => { abortadoEm += 1; for (const c of emCurso) c.abort(); },
    api,
    async get(caminho, params) {
      return (await pedir(url(caminho, params))).dados;
    },
    // Consulta à API GraphQL; devolve `data`. Erro na resposta (campo `errors`) vira ErroGitHub.
    async consultar(consulta, variaveis = {}) {
      const { dados } = await pedir(`${api}/graphql`, { query: consulta, variables: variaveis });
      const erros = Array.isArray(dados?.errors) ? dados.errors : [];
      if (erros.some((e) => e?.type === 'RATE_LIMITED')) throw new ErroGitHub('limite', 'Limite de uso da GraphQL atingido.', { ate: agora() + 60_000 });
      if (erros.length || !dados?.data) {
        const e = new ErroGitHub('graphql', `A GraphQL recusou a consulta${erros[0]?.message ? `: ${String(erros[0].message).slice(0, 200)}` : '.'}`);
        e.semRepetir = true;
        throw e;
      }
      return dados.data;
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
