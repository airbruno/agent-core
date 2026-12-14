// O estado do painel e o ciclo de leitura: a fonte ao vivo (src/vivo.mjs) ou o exemplo, o canal ao
// vivo, os merges e o vault. A tela lê com useSyncExternalStore (usePainel) e espera os dados com
// Suspense: cada projeto tem o seu recurso, que fica pendente até o projeto chegar; o recurso
// "geral" fica pendente até o último projeto chegar. Só a primeira leitura (ou a primeira depois de
// trocar o token, o dono ou os repositórios) passa pelos esqueletos: nas seguintes, a tela continua
// com o que já tem e troca os números quando a leitura termina.
import { useSyncExternalStore } from 'react';
import {
  criarFonte, criarGitHub, criarCacheGuardado, identidadeDoCache, lerExemplo, listaDeRepos, exemploAoVivo, lerMerges, mergesDeExemplo,
  type Doc, type Fonte, type Merge, type Sessao,
} from './logica';
import { CHAVES, guardado, dono, dias, intervaloMs, vault } from './armazenamento';

// ---------- Recursos para o `use` do React ----------

// Uma promessa com o estado à mostra, do jeito que o `use` do React lê: já resolvida, ele devolve o
// valor sem suspender; pendente, o componente mostra o fallback do Suspense até ela resolver.
export type Recurso<T> = Promise<T> & { status: 'pending' | 'fulfilled' | 'rejected'; value?: T; reason?: unknown };

export function pendente<T>() {
  let resolver!: (v: T) => void;
  const p = new Promise<T>((ok) => { resolver = ok; }) as Recurso<T>;
  p.status = 'pending';
  p.then((v) => { p.status = 'fulfilled'; p.value = v; });
  return { recurso: p, resolver: (v: T) => { if (p.status === 'pending') resolver(v); } };
}

export function pronto<T>(v: T): Recurso<T> {
  const p = Promise.resolve(v) as Recurso<T>;
  p.status = 'fulfilled';
  p.value = v;
  return p;
}

export type Carga = {
  ids: Recurso<string[]>;                       // a lista de projetos, assim que é conhecida
  primeiro: Recurso<true>;                      // algum projeto já chegou (os gráficos começam a desenhar)
  projetos: Map<string, Recurso<Doc | null>>;   // cada projeto: o documento parcial do momento em que chegou
  geral: Recurso<Doc | null>;                   // a leitura inteira
};

// ---------- Estado ----------

export type EstadoPainel = {
  doc: Doc | null;             // o documento completo, ou o parcial durante a primeira leitura
  pendentes: string[];         // projetos que ainda não chegaram
  carga: Carga;
  exemplo: boolean;
  lendo: boolean;
  lidoEm: number | null;
  erro: string | null;
  avisos: string[];
  aoVivo: Sessao[];
  merges: { lista: Merge[]; lidoEm: number } | null;
  gh: unknown;
};

function cargaPendente() {
  const ids = pendente<string[]>();
  const primeiro = pendente<true>();
  const geral = pendente<Doc | null>();
  const projetos = new Map<string, Recurso<Doc | null>>();
  const resolvedores = new Map<string, (d: Doc | null) => void>();
  const carga: Carga = { ids: ids.recurso, primeiro: primeiro.recurso, projetos, geral: geral.recurso };
  return {
    carga,
    descobrir(lista: string[]) {
      for (const id of lista) {
        if (projetos.has(id)) continue;
        const p = pendente<Doc | null>();
        projetos.set(id, p.recurso);
        resolvedores.set(id, p.resolver);
      }
      ids.resolver(lista);
    },
    chegou(id: string, doc: Doc | null) {
      resolvedores.get(id)?.(doc);
      if (doc) primeiro.resolver(true);
    },
    terminar(doc: Doc | null) {
      const lista = doc ? doc.projetos.map((p) => p.id) : [];
      // Projetos que a leitura não anunciou (o exemplo, ou um id que mudou): já prontos.
      for (const id of lista) if (!projetos.has(id)) projetos.set(id, pronto<Doc | null>(doc));
      ids.resolver(lista);
      for (const r of resolvedores.values()) r(doc);
      primeiro.resolver(true);
      geral.resolver(doc);
    },
  };
}

// A carga de uma leitura que não passa pelos esqueletos: tudo já resolvido com o documento novo.
function cargaPronta(doc: Doc): Carga {
  return {
    ids: pronto(doc.projetos.map((p) => p.id)),
    primeiro: pronto(true as const),
    projetos: new Map(doc.projetos.map((p) => [p.id, pronto<Doc | null>(doc)])),
    geral: pronto<Doc | null>(doc),
  };
}

let controle = cargaPendente();
let estado: EstadoPainel = {
  doc: null, pendentes: [], carga: controle.carga, exemplo: true, lendo: false, lidoEm: null, erro: null, avisos: [], aoVivo: [], merges: null, gh: null,
};
const ouvintes = new Set<() => void>();
function mudar(parcial: Partial<EstadoPainel>) {
  estado = { ...estado, ...parcial };
  for (const o of ouvintes) o();
}
export const lerPainel = () => estado;
const assinar = (o: () => void) => { ouvintes.add(o); return () => { ouvintes.delete(o); }; };
export const usePainel = () => useSyncExternalStore(assinar, lerPainel);

// ---------- Leitura ----------

let fonte: Fonte | null = null;
let geracao = 0; // troca a cada fonte nova: o resultado de uma leitura antiga não entra
let temporizador: ReturnType<typeof setTimeout> | undefined;
let temporizadorVivo: ReturnType<typeof setTimeout> | null = null;

// O cache de respostas do GitHub (cache.mjs): abrir o app de novo começa com 304.
const cacheGuardado = criarCacheGuardado();
let cacheTentado = false;
let cacheVersaoGuardada = -1;
let cacheGuardadoEm = 0;
// Depois de um 401 nada é regravado no aparelho até uma leitura dar certo de novo ou a fonte mudar.
let cacheBloqueado = false;
const identidadeAtual = () => identidadeDoCache({ dono: dono(), repos: guardado(CHAVES.repos) ?? '' });
export function guardarCache({ agora = false } = {}) {
  if (!fonte || !cacheTentado || cacheBloqueado || fonte.versaoCache === cacheVersaoGuardada) return;
  if (!agora && Date.now() - cacheGuardadoEm < 60_000) return;
  cacheVersaoGuardada = fonte.versaoCache;
  cacheGuardadoEm = Date.now();
  cacheGuardado.gravar(identidadeAtual(), fonte.exportarCache());
}
export const apagarCache = () => cacheGuardado.apagar();

// Troca de token, dono ou repositórios: tudo volta para os esqueletos.
export function novaFonte() {
  geracao += 1;
  lendoAgora = null; // a leitura da fonte antiga termina sozinha e não entra (ver `geracao`)
  cacheTentado = false;
  cacheBloqueado = false;
  cacheVersaoGuardada = -1;
  cacheGuardadoEm = 0;
  const token = guardado(CHAVES.token);
  fonte?.abortar();
  fonte = token ? criarFonte({
    token, dono: dono(), repos: listaDeRepos(guardado(CHAVES.repos) ?? ''), dias: dias(),
    bots: listaDeRepos(guardado(CHAVES.bots) ?? ''), ciExterno: listaDeRepos(guardado(CHAVES.ciExterno) ?? ''), vault: vault(),
    graphql: guardado(CHAVES.graphql) === '1',
  }) : null;
  controle = cargaPendente();
  mudar({ doc: null, pendentes: [], carga: controle.carga, exemplo: !token, gh: token ? criarGitHub({ token }) : null, merges: null, aoVivo: [], erro: null, avisos: [], lidoEm: null });
}

let lendoAgora: Promise<void> | null = null;
export function carregar({ completo = false } = {}): Promise<void> {
  if (lendoAgora) return lendoAgora; // uma leitura por vez; "Atualizar" no meio espera a que está em curso
  const p: Promise<void> = lerUmaVez(completo).finally(() => { if (lendoAgora === p) lendoAgora = null; });
  lendoAgora = p;
  return p;
}

async function lerUmaVez(completo: boolean) {
  clearTimeout(temporizador);
  const minha = geracao;
  const primeiraCarga = !estado.doc;
  const ctl = controle;
  mudar({ lendo: true });
  let doc: Doc | null = null;
  let erro: string | null = null;
  let avisos: string[] = [];
  if (fonte) {
    const f = fonte;
    if (!cacheTentado) {
      cacheTentado = true;
      const entradas = await cacheGuardado.ler(identidadeAtual());
      if (entradas && f === fonte) f.importarCache(entradas);
    }
    const r = await f.ler({
      completo,
      // Só a primeira leitura mostra os projetos chegando um a um.
      aoDescobrir: primeiraCarga ? (ids) => { if (minha !== geracao) return; ctl.descobrir(ids); mudar({ pendentes: ids }); } : undefined,
      aoProjeto: primeiraCarga ? (c) => {
        if (minha !== geracao) return;
        ctl.chegou(c.id, c.doc);
        mudar({ doc: c.doc ?? estado.doc, pendentes: c.pendentes });
      } : undefined,
    });
    if (minha !== geracao) return;
    if (r.ok && r.doc) { doc = r.doc; avisos = r.avisos ?? []; } else erro = r.mensagem ?? 'Leitura falhou.';
    // 401: o token foi revogado ou venceu. Sai do aparelho (IndexedDB) e da memória, e nada volta a ser
    // gravado (a aba oculta chama guardarCache) até o token valer de novo.
    if (r.recusado) { cacheBloqueado = true; f.esquecer(); cacheGuardado.apagar(); }
    else if (r.ok) cacheBloqueado = false;
  } else {
    const r = await lerExemplo('./exemplo/metricas.json');
    if (minha !== geracao) return;
    if (r.ok && r.doc) doc = r.doc; else erro = r.mensagem ?? 'Leitura falhou.';
  }

  if (doc) {
    if (primeiraCarga) ctl.terminar(doc);
    mudar({ doc, pendentes: [], carga: primeiraCarga ? ctl.carga : cargaPronta(doc), erro: null, avisos, lidoEm: Date.now(), lendo: false });
    guardarCache();
  } else {
    // Sem documento: os esqueletos dão lugar ao aviso de erro; com documento anterior, ele continua na tela.
    if (!estado.doc) ctl.terminar(null);
    mudar({ erro, lendo: false });
  }
  if (!document.hidden) temporizador = setTimeout(() => { carregar(); }, fonte ? intervaloMs() : 300_000);
  if (!temporizadorVivo) lerVivo();
}

export async function lerVivo() {
  if (temporizadorVivo) clearTimeout(temporizadorVivo);
  const minha = geracao;
  let sessoes = estado.aoVivo;
  if (fonte) {
    const r = await fonte.lerAoVivo();
    if (r.ok && r.sessoes) sessoes = r.sessoes;
  } else sessoes = exemploAoVivo(Date.now());
  if (minha !== geracao) return;
  mudar({ aoVivo: sessoes });
  const ativo = sessoes.some((s) => s.situacao === 'rodando' || s.situacao === 'esperando-voce');
  temporizadorVivo = document.hidden ? null : setTimeout(lerVivo, ativo ? 10_000 : 30_000);
}

// O contexto das ferramentas do agente e das vistas que leem o GitHub fora da leitura principal.
export function contextoBase() {
  return { doc: estado.doc, sessoes: estado.aoVivo, dono: dono(), gh: estado.gh, vault: vault(), merges: estado.merges?.lista ?? null };
}

let lendoMerges: Promise<Merge[]> | null = null;
export async function garantirMerges({ forcar = false } = {}): Promise<Merge[]> {
  const doc = estado.doc;
  if (!doc) return [];
  if (!estado.gh) { const lista = mergesDeExemplo(doc); mudar({ merges: { lista, lidoEm: Date.now() } }); return lista; }
  if (!forcar && estado.merges && Date.now() - estado.merges.lidoEm < 120_000) return estado.merges.lista;
  if (lendoMerges) return lendoMerges;
  const minha = geracao;
  lendoMerges = lerMerges(contextoBase(), 48).catch(() => estado.merges?.lista ?? []).then((lista) => {
    if (minha === geracao) mudar({ merges: { lista, lidoEm: Date.now() } });
    return lista;
  }).finally(() => { lendoMerges = null; });
  return lendoMerges;
}

export function atualizarTudo() {
  mudar({ merges: null });
  carregar({ completo: true });
  lerVivo();
}

// Aba oculta: para os relógios e guarda o cache; visível de novo: lê na hora.
export function ligarCiclo() {
  const aoMudarVisibilidade = () => {
    if (document.hidden) {
      clearTimeout(temporizador);
      if (temporizadorVivo) clearTimeout(temporizadorVivo);
      temporizadorVivo = null;
      guardarCache({ agora: true });
      return;
    }
    carregar();
    lerVivo();
  };
  document.addEventListener('visibilitychange', aoMudarVisibilidade);
  novaFonte();
  carregar();
  return () => document.removeEventListener('visibilitychange', aoMudarVisibilidade);
}
