// O que fica neste aparelho: as configurações (localStorage), as sessões do agente (IndexedDB,
// porque o histórico pode passar do limite do localStorage) e o caderno do agente.
// O token do GitHub e a chave da Anthropic só saem daqui nos cabeçalhos das APIs.
import { MODELOS, MODELO_INVESTIGADOR, MODOS_COMANDANTE, modoGravado, PERIODOS, type Uso } from './logica';

export const CHAVES = {
  token: 'mc.token', dono: 'mc.dono', repos: 'mc.repos', dias: 'mc.dias', bots: 'mc.bots', ciExterno: 'mc.ciexterno', vault: 'mc.vault', intervalo: 'mc.intervalo',
  graphql: 'mc.graphql', chave: 'sre.chave', modo: 'sre.modo', comandante: 'sre.comandante', investigador: 'sre.investigador', caderno: 'sre.caderno', sessao: 'sre.sessao',
} as const;
export const INTERVALOS = [15, 30, 60];

export const guardado = (k: string): string | null => { try { return localStorage.getItem(k); } catch { return null; } };
export const guardar = (k: string, v: string): boolean => { try { localStorage.setItem(k, v); return true; } catch { return false; } };
export const esquecer = (k: string): void => { try { localStorage.removeItem(k); } catch { /* sem armazenamento */ } };
const lerJson = <T,>(k: string, padrao: T): T => { try { return (JSON.parse(guardado(k) ?? 'null') as T) ?? padrao; } catch { return padrao; } };

export const dono = () => guardado(CHAVES.dono) || 'airbruno';
export const dias = () => { const n = Number(guardado(CHAVES.dias)); return PERIODOS.includes(n) ? n : 7; };
export const intervaloMs = () => (INTERVALOS.includes(Number(guardado(CHAVES.intervalo))) ? Number(guardado(CHAVES.intervalo)) : 30) * 1000;
export const vault = () => { const v = (guardado(CHAVES.vault) ?? '').trim(); return !v ? `${dono()}/knowledge-vault` : v.includes('/') ? v : `${dono()}/${v}`; };
// `sre.comandante` (o modelo, de antes dos modos) vira o modo equivalente na primeira leitura e sai do aparelho.
export const modoComandante = (): string => {
  const atual = guardado(CHAVES.modo);
  if (atual && MODOS_COMANDANTE[atual]) return atual;
  const modo = modoGravado(atual, guardado(CHAVES.comandante));
  if (guardar(CHAVES.modo, modo)) esquecer(CHAVES.comandante);
  return modo;
};
export const modeloInvestigador = (): string => { const m = guardado(CHAVES.investigador); return m && MODELOS[m] ? m : MODELO_INVESTIGADOR; };

// ---------- Sessões do agente ----------

export type Parte =
  | { tipo: 'texto' | 'progresso' | 'aviso' | 'conselheiro'; texto: string }
  | { tipo: 'ferramenta'; id: string; nome: string; estado: 'rodando' | 'ok' | 'erro'; entrada?: unknown; resultado?: unknown };
export type Mensagem = { papel: 'usuario'; texto: string } | { papel: 'agente'; partes: Parte[]; rodando: boolean };
export type Linha = {
  id: string; pagina: string; briefing?: string; inicio: number; fim: number | null; estado: string;
  chamadas: { tipo: string; rotulo: string }[]; relatorio: string; uso: Uso | null; modelo: string;
};
export type Saida = { nome: string; texto: string; criadoEm: number };
export type SessaoAgente = {
  id: string; criadaEm: number; atualizadaEm: number; titulo: string; estado: string;
  modeloComandante: string; conselheiro: string | null; modeloInvestigador: string;
  mensagens: unknown[]; historico: Mensagem[]; linhas: Linha[]; uso: Record<string, Uso>; saidas: Saida[];
};

export function novaSessao(): SessaoAgente {
  const id = `sre_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
  const modo = MODOS_COMANDANTE[modoComandante()];
  return { id, criadaEm: Date.now(), atualizadaEm: Date.now(), titulo: '', estado: 'ociosa', modeloComandante: modo.modelo, conselheiro: modo.conselheiro,
    modeloInvestigador: modeloInvestigador(), mensagens: [], historico: [], linhas: [], uso: {}, saidas: [] };
}

export const banco = (() => {
  let aberto: Promise<IDBDatabase | null> | null = null;
  const memoria = new Map<string, SessaoAgente>();
  function abrir() {
    if (aberto) return aberto;
    aberto = new Promise((ok) => {
      try {
        const r = indexedDB.open('sre-console', 1);
        r.onupgradeneeded = () => r.result.createObjectStore('sessoes', { keyPath: 'id' });
        r.onsuccess = () => ok(r.result);
        r.onerror = () => ok(null);
      } catch { ok(null); }
    });
    return aberto;
  }
  const pedir = <T,>(db: IDBDatabase, modo: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>) => new Promise<T>((ok, falha) => {
    const t = db.transaction('sessoes', modo);
    const r = fn(t.objectStore('sessoes'));
    t.oncomplete = () => ok(r.result);
    t.onerror = () => falha(t.error);
    t.onabort = () => falha(t.error ?? new Error('transação abortada')); // cota cheia: não fica pendente para sempre
  });
  return {
    async listar(): Promise<SessaoAgente[]> {
      const db = await abrir();
      const todas = db ? await pedir<SessaoAgente[]>(db, 'readonly', (s) => s.getAll()).catch(() => []) : [...memoria.values()];
      return (todas ?? []).sort((a, b) => b.criadaEm - a.criadaEm);
    },
    async salvar(s: SessaoAgente) {
      const db = await abrir();
      const copia = structuredClone(s);
      if (db) await pedir(db, 'readwrite', (st) => st.put(copia)).catch(() => memoria.set(s.id, copia)); else memoria.set(s.id, copia);
    },
    async apagar(id: string) {
      const db = await abrir();
      if (db) await pedir(db, 'readwrite', (st) => st.delete(id)).catch(() => {});
      memoria.delete(id);
    },
    async apagarTudo() {
      const db = await abrir();
      if (db) await pedir(db, 'readwrite', (st) => st.clear()).catch(() => {});
      memoria.clear();
    },
  };
})();

// ---------- Caderno do agente (memória de leitura e escrita, com o histórico de versões) ----------

export type Nota = { caminho: string; conteudo: string; atualizada: string };
type DadosCaderno = { notas: Record<string, { conteudo: string; atualizada: string }>; versoes: { quando: string; operacao: string; caminho: string; sessao: string | null }[] };

export const caderno = {
  dados(): DadosCaderno { const d = lerJson<DadosCaderno | null>(CHAVES.caderno, null); return d && typeof d === 'object' && d.notas ? d : { notas: {}, versoes: [] }; },
  listar(): Nota[] { return Object.entries(this.dados().notas).map(([caminho, n]) => ({ caminho, ...n })).sort((a, b) => a.caminho.localeCompare(b.caminho)); },
  ler(c: string): Nota | null { const n = this.dados().notas[c]; return n ? { caminho: c, ...n } : null; },
  gravar(c: string, conteudo: string, sessao: string | null = null): boolean {
    const d = this.dados();
    const operacao = d.notas[c] ? 'mudou' : 'criou';
    d.notas[c] = { conteudo, atualizada: new Date().toISOString() };
    d.versoes = [{ quando: new Date().toISOString(), operacao, caminho: c, sessao }, ...d.versoes].slice(0, 100);
    return guardar(CHAVES.caderno, JSON.stringify(d));
  },
};
