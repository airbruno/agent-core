// A ponte entre a tela (TypeScript) e a lógica em JavaScript puro de src/ e sre/src/, que os testes
// do Node usam sem build. Os módulos .mjs não têm tipos: aqui eles ganham os tipos que a tela usa.
import * as dados from '../src/dados.mjs';
import * as vivo from '../src/vivo.mjs';
import * as cache from '../src/cache.mjs';
import * as github from '../src/github.mjs';
import * as aovivo from '../src/aovivo.mjs';
import * as claude from '../sre/src/claude.mjs';
import * as agente from '../sre/src/agente.mjs';
import * as prompts from '../sre/src/prompts.mjs';
import * as ferramentas from '../sre/src/ferramentas.mjs';
import * as markdown from '../sre/src/markdown.mjs';

// O documento segue mission-control/ESQUEMA.md; a tela só lê os campos que usa.
export type Metrica = { id: string; valor: number | null; anterior?: number | null; p90?: number | null; serie?: (number | null)[] | null; serieP90?: (number | null)[] | null };
export type Escopo = { metricas?: Record<string, Metrica[]> } & Record<string, any>;
export type Projeto = { id: string } & Record<string, any>;
export type Doc = {
  geradoEm: string;
  periodo: { inicio: string; fim: string; dias?: number };
  projetos: Projeto[];
  escopos: Record<string, Escopo>;
} & Record<string, any>;

export type DefMetrica = { id: string; unidade: string; melhor: string; nome?: string };
export type Sessao = Record<string, any> & { sessao: string; projeto: string; situacao: string; inicio: string; agentes: any[]; ferramentas: [string, number][] };
export type Pagina = { id: string; titulo: string; link?: string; severidade: 'critica' | 'alta'; desde?: string; sinal: string; detalhe?: string };
export type Merge = { projeto: string; numero: number; titulo: string; autor: string; link?: string; mesclado: string };
export type Evento = { ts: string; nivel: string; projeto: string; msg: string; link?: string };
export type Incidente = { tipo: string; projeto: string; titulo: string; link?: string; detalhe?: string; fim: string; horas: number | null };
export type Leitura = { ok: boolean; doc?: Doc; mensagem?: string; recusado?: boolean; avisos?: string[]; erro?: string };
export type Chegada = { id: string; doc: Doc | null; pendentes: string[] };
export type Fonte = {
  ler: (op?: { completo?: boolean; aoDescobrir?: (ids: string[]) => void; aoProjeto?: (c: Chegada) => void }) => Promise<Leitura>;
  lerAoVivo: () => Promise<{ ok: boolean; sessoes?: Sessao[] }>;
  abortar: () => void;
  esquecer: () => void;
  versaoCache: number;
  exportarCache: () => unknown;
  importarCache: (e: unknown) => void;
};
export type Trecho = { t: 'texto' | 'forte' | 'enfase' | 'codigo' | 'link'; v: string; href?: string };
export type BlocoMd =
  | { tipo: 'titulo'; nivel: number; trechos: Trecho[] }
  | { tipo: 'paragrafo' | 'citacao'; trechos: Trecho[] }
  | { tipo: 'codigo'; texto: string }
  | { tipo: 'regua' }
  | { tipo: 'lista'; ordenada: boolean; itens: Trecho[][] }
  | { tipo: 'tabela'; cabecalho: Trecho[][]; linhas: Trecho[][][] };
export type Modelo = { nome: string; entrada: number; saida: number };
export type Uso = { entrada: number; saida: number; cacheLeitura: number; cacheEscrita: number };

const d = dados as any;
const v = vivo as any;
const c = cache as any;
const g = github as any;
const a = aovivo as any;
const cl = claude as any;
const ag = agente as any;
const f = ferramentas as any;

export const GRUPOS: { metricas: DefMetrica[] }[] = d.GRUPOS;
export const formatarValor: (unidade: string, v: number | null | undefined) => string = d.formatarValor;
export const calcularTendencia: (valor: number | null, anterior: number | null | undefined, melhor: string, dias: number) => { texto: string; tom: string } | null = d.calcularTendencia;
export const nomeDoAgente: (a: string) => string = d.nomeDoAgente;
export const lerExemplo: (url: string) => Promise<Leitura> = d.lerExemplo;

export const criarFonte: (op: Record<string, unknown>) => Fonte = v.criarFonte;
export const listaDeRepos: (t: string) => string[] = v.listaDeRepos;
export const PERIODOS: number[] = v.PERIODOS;

export const criarCacheGuardado: () => { ler: (id: string) => Promise<unknown>; gravar: (id: string, e: unknown) => void; apagar: () => void } = c.criarCacheGuardado;
export const identidadeDoCache: (op: { dono: string; repos: string }) => string = c.identidadeDoCache;
export const criarGitHub: (op: { token: string }) => unknown = g.criarGitHub;

export const exemploAoVivo: (agora: number) => Sessao[] = a.exemploAoVivo;
export const sessoesNaTela: (sessoes: Sessao[]) => Sessao[] = a.sessoesNaTela;
export const formatarDecorrido: (ms: number) => string = a.formatarDecorrido;

export const MODELOS: Record<string, Modelo> = cl.MODELOS;
export const MODELO_INVESTIGADOR: string = cl.MODELO_INVESTIGADOR;
export const MODOS_COMANDANTE: Record<string, { nome: string; modelo: string; conselheiro: string | null }> = cl.MODOS_COMANDANTE;
export const modoGravado: (modo: string | null, antigo: string | null) => string = cl.modoGravado;
export const chaveValida: (chave: unknown) => boolean = cl.chaveValida;
export const custo: (modelo: string, uso: Uso) => number = cl.custo;
export const somarUso: (acc: Uso | undefined, uso: Uso) => Uso = cl.somarUso;
export const ErroClaude: new (...args: any[]) => Error & { codigo: string } = cl.ErroClaude;

export const conduzirSre: (op: Record<string, unknown>) => Promise<{ fim?: string }> = ag.conduzirSre;
export const acrescentarUsuario: (mensagens: unknown[], blocos: unknown[]) => void = ag.acrescentarUsuario;
export const SUGESTOES: string[] = (prompts as any).SUGESTOES;

export const paginasAbertas: (doc: Doc) => Pagina[] = f.paginasAbertas;
export const incidentesResolvidos: (doc: Doc) => { itens: Incidente[]; resumo: { total: number; dias?: number; mttrHoras: number | null; maisLongoHoras: number | null; porProjeto: { id: string; n: number }[] } } = f.incidentesResolvidos;
export const perguntaDoIncidente: (i: Incidente) => string = f.perguntaDoIncidente;
export const estadoDosProjetos: (doc: Doc) => { id: string; nome: string; versao?: string; tom: string; paginas: number }[] = f.estadoDosProjetos;
export const eventosDoPainel: (doc: Doc, op: { sessoes: Sessao[]; merges: Merge[] }) => Evento[] = f.eventosDoPainel;
export const filtrarEventos: (e: Evento[], op: { projeto: string | null; nivel: string | null; contem: string | null; limite: number }) => Evento[] = f.filtrarEventos;
export const linhaDeEvento: (e: Evento) => string = f.linhaDeEvento;
export const NIVEIS_EVENTO: string[] = f.NIVEIS_EVENTO;
export const executarFerramenta: (nome: string, entrada: unknown, ctx: unknown) => Promise<string> = f.executarFerramenta;
export const lerMerges: (ctx: unknown, horas: number) => Promise<Merge[]> = f.lerMerges;
export const mergesDeExemplo: (doc: Doc) => Merge[] = f.mergesDeExemplo;
export const diffDoPr: (gh: unknown, repo: string, numero: number) => Promise<string | null> = f.diffDoPr;
export const repoDoProjeto: (doc: Doc, id: string, dono: string) => string = f.repoDoProjeto;
export const notasDoVault: (gh: unknown, repo: string) => Promise<{ caminho: string; bytes: number }[] | null> = f.notasDoVault;
export const notaDoVault: (gh: unknown, repo: string, caminho: string) => Promise<string | null> = f.notaDoVault;
export const analisarMarkdown: (t: string) => BlocoMd[] = (markdown as any).analisarMarkdown;
