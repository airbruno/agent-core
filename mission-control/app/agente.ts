// O Agente SRE na tela: as sessões (IndexedDB), a pergunta em curso e o streaming da resposta.
// A lógica do agente fica em sre/src/agente.mjs; aqui só o estado que a tela desenha. As sessões são
// objetos mudados no lugar durante o streaming: a tela redesenha por um contador de versão, no
// máximo uma vez por quadro.
import { useSyncExternalStore } from 'react';
import { conduzirSre, acrescentarUsuario, chaveValida, somarUso, ErroClaude, MODELOS, type Uso } from './logica';
import { banco, caderno, guardado, guardar, esquecer, novaSessao, CHAVES, type SessaoAgente, type Parte } from './armazenamento';
import { contextoBase, lerPainel } from './painel';

type EstadoAgente = {
  versao: number;
  sessoes: SessaoAgente[];
  sessao: SessaoAgente | null;
  rodando: { controle: AbortController; sessao: string } | null;
  apagamentos: number; // conta os "apagar tudo": uma resposta em curso não regrava a sessão apagada
  cadernoVersao: number;
};

const estado: EstadoAgente = { versao: 0, sessoes: [], sessao: null, rodando: null, apagamentos: 0, cadernoVersao: 0 };
const ouvintes = new Set<() => void>();
let instantaneo = { ...estado };
function avisar() {
  estado.versao += 1;
  instantaneo = { ...estado };
  for (const o of ouvintes) o();
}
let quadro = 0;
function avisarNoQuadro() {
  if (quadro) return;
  quadro = requestAnimationFrame(() => { quadro = 0; avisar(); });
}
const assinar = (o: () => void) => { ouvintes.add(o); return () => { ouvintes.delete(o); }; };
export const useAgente = () => useSyncExternalStore(assinar, () => instantaneo);

export async function carregarSessoes() {
  estado.sessoes = await banco.listar();
  estado.sessao = estado.sessoes.find((s) => s.id === guardado(CHAVES.sessao)) ?? estado.sessoes[0] ?? null;
  avisar();
}

export async function criarSessao() {
  const s = novaSessao();
  await banco.salvar(s);
  estado.sessoes.unshift(s);
  estado.sessao = s;
  guardar(CHAVES.sessao, s.id);
  avisar();
}

export async function apagarSessao() {
  const atual = estado.sessao;
  if (!atual || estado.rodando) return;
  await banco.apagar(atual.id);
  estado.sessoes = estado.sessoes.filter((s) => s.id !== atual.id);
  estado.sessao = estado.sessoes[0] ?? null;
  if (estado.sessao) guardar(CHAVES.sessao, estado.sessao.id); else esquecer(CHAVES.sessao);
  avisar();
}

export function escolherSessao(id: string) {
  estado.sessao = estado.sessoes.find((s) => s.id === id) ?? null;
  if (estado.sessao) guardar(CHAVES.sessao, estado.sessao.id);
  avisar();
}

export function parar() { estado.rodando?.controle.abort(); }

let gravacaoPendente: ReturnType<typeof setTimeout> | undefined;
function gravarSessaoLogo(s: SessaoAgente) {
  clearTimeout(gravacaoPendente);
  gravacaoPendente = setTimeout(() => { banco.salvar(s); }, 800);
}

// Para o agente antes de apagar: ele não segue gastando com a chave nem regrava a sessão apagada.
export async function apagarChaveESessoes() {
  estado.apagamentos += 1;
  estado.rodando?.controle.abort();
  clearTimeout(gravacaoPendente);
  esquecer(CHAVES.chave);
  esquecer(CHAVES.caderno);
  esquecer(CHAVES.sessao);
  await banco.apagarTudo();
  estado.sessoes = [];
  estado.sessao = null;
  estado.cadernoVersao += 1;
  avisar();
}

export const avisarMudanca = avisar;

function contextoDasFerramentas(sessao: SessaoAgente | null) {
  const p = lerPainel();
  return {
    ...contextoBase(),
    // No exemplo os horários são os do documento (de dias atrás): a janela das ferramentas conta a partir dele.
    agora: () => (p.exemplo && p.doc?.geradoEm ? Date.parse(p.doc.geradoEm) : Date.now()),
    caderno: {
      listar: () => caderno.listar(),
      ler: (c: string) => caderno.ler(c),
      gravar: (c: string, t: string) => { const ok = caderno.gravar(c, t, sessao?.id ?? null); estado.cadernoVersao += 1; avisarNoQuadro(); return ok; },
    },
    saidas: {
      gravar: (nome: string, texto: string) => {
        if (!sessao) return;
        sessao.saidas = [...(sessao.saidas ?? []).filter((s) => s.nome !== nome), { nome, texto, criadoEm: Date.now() }];
        avisarNoQuadro();
      },
    },
  };
}

// Execução avulsa de uma ferramenta (o diff no modo de exemplo).
export const contextoAvulso = () => contextoDasFerramentas(null);

const ROTULOS_CHIP: Record<string, (e: Record<string, unknown>) => string> = {
  obter_metrica: (e) => `${e.projeto ?? ''} ${e.metrica ?? ''}`.trim(), obter_diff: (e) => `diff #${e.numero ?? '?'}`, listar_merges: () => 'merges', listar_paginas: () => 'páginas',
  ler_eventos: (e) => `eventos${e.projeto ? ` ${e.projeto}` : ''}`, ler_issue: (e) => `#${e.numero ?? '?'}`, ler_memoria: () => 'vault', ler_caderno: () => 'caderno', ler_runbook: () => 'runbook',
};
const TIPO_CHIP: Record<string, string> = { obter_metrica: 'metric', obter_diff: 'diff', listar_merges: 'deploy', ler_issue: 'diff' };

type EventoAgente = { tipo: string; texto?: string; id?: string; nome?: string; entrada?: unknown; resultado?: unknown; erro?: boolean; modelo?: string; uso?: Uso; detalhes?: { category?: string } };
type EventoThread = { tipo: string; id?: string; pagina?: string; briefing?: string; inicio?: number; fim?: number; estado?: string; relatorio?: string; uso?: Uso; modelo?: string; thread?: string; nome?: string; entrada?: Record<string, unknown> };

export async function perguntar(texto: string) {
  if (estado.rodando || !texto.trim()) return;
  const chave = guardado(CHAVES.chave);
  if (!chaveValida(chave) || !lerPainel().doc) return;
  if (!estado.sessao) {
    estado.sessao = novaSessao();
    estado.sessoes.unshift(estado.sessao);
    guardar(CHAVES.sessao, estado.sessao.id);
  }
  const s = estado.sessao;
  s.titulo ||= texto.trim().slice(0, 60);
  s.estado = 'rodando';
  s.historico.push({ papel: 'usuario', texto: texto.trim() });
  const resposta: { papel: 'agente'; partes: Parte[]; rodando: boolean } = { papel: 'agente', partes: [], rodando: true };
  s.historico.push(resposta);
  acrescentarUsuario(s.mensagens, [{ type: 'text', text: texto.trim() }]);
  const controle = new AbortController();
  const apagamentos = estado.apagamentos;
  estado.rodando = { controle, sessao: s.id };
  avisar();

  const ctx = contextoDasFerramentas(s);
  const parteAtual = (tipo: 'texto' | 'progresso') => {
    const ult = resposta.partes.at(-1);
    if (ult && ult.tipo === tipo) return ult;
    const nova = { tipo, texto: '' };
    resposta.partes.push(nova);
    return nova;
  };
  const somar = (modelo: string | undefined, uso: Uso | undefined) => { if (modelo && uso) s.uso[modelo] = somarUso(s.uso[modelo], uso); };

  const eventoDaThread = (ev: EventoThread) => {
    const linha = (id?: string) => s.linhas.find((l) => l.id === id);
    if (ev.tipo === 'thread-inicio') {
      s.linhas.push({ id: ev.id ?? '', pagina: ev.pagina ?? '', briefing: ev.briefing, inicio: ev.inicio ?? Date.now(), fim: null, estado: 'rodando', chamadas: [], relatorio: '', uso: null, modelo: s.modeloInvestigador });
    } else if (ev.tipo === 'thread-fim') {
      const l = linha(ev.id);
      if (l) Object.assign(l, { estado: ev.estado, relatorio: ev.relatorio, fim: ev.fim, uso: ev.uso ?? null, modelo: ev.modelo ?? s.modeloInvestigador });
    } else if (ev.tipo === 'ferramenta-fim' && ev.thread) {
      linha(ev.thread)?.chamadas.push({ tipo: TIPO_CHIP[ev.nome ?? ''] ?? 'outro', rotulo: (ROTULOS_CHIP[ev.nome ?? ''] ?? (() => ev.nome ?? ''))(ev.entrada ?? {}) });
    } else if (ev.tipo === 'uso' && ev.thread) { somar(ev.modelo, ev.uso); avisarNoQuadro(); return; } else return; // texto e progresso dos investigadores não aparecem na conversa
    avisarNoQuadro();
    gravarSessaoLogo(s);
  };

  try {
    const r = await conduzirSre({
      chave, comandante: { modelo: s.modeloComandante, conselheiro: s.conselheiro ?? null }, investigador: s.modeloInvestigador, ctx, mensagens: s.mensagens, sinal: controle.signal,
      aoEventoThread: eventoDaThread,
      antesDeDelegar: () => { s.linhas = []; },
      aoEvento: (ev: EventoAgente) => {
        if (ev.tipo === 'texto-novo') resposta.partes.push({ tipo: 'texto', texto: '' });
        else if (ev.tipo === 'texto') parteAtual('texto').texto += ev.texto ?? '';
        else if (ev.tipo === 'progresso') parteAtual('progresso').texto += ev.texto ?? '';
        else if (ev.tipo === 'ferramenta-inicio') resposta.partes.push({ tipo: 'ferramenta', id: ev.id ?? '', nome: ev.nome ?? '', estado: 'rodando' });
        else if (ev.tipo === 'ferramenta-fim') {
          const p = resposta.partes.find((x) => x.tipo === 'ferramenta' && x.id === ev.id);
          if (p) Object.assign(p, { entrada: ev.entrada, resultado: ev.resultado, estado: ev.erro ? 'erro' : 'ok' });
        } else if (ev.tipo === 'uso') somar(ev.modelo, ev.uso);
        else if (ev.tipo === 'recusa') resposta.partes.push({ tipo: 'aviso', texto: `O modelo recusou esta resposta${ev.detalhes?.category ? ` (${ev.detalhes.category})` : ''}. Reformule a pergunta.` });
        else if (ev.tipo === 'aviso') resposta.partes.push({ tipo: 'aviso', texto: ev.texto ?? '' });
        else if (ev.tipo === 'conselheiro') resposta.partes.push({ tipo: 'conselheiro', texto: `consultou o conselheiro (${MODELOS[ev.modelo ?? '']?.nome ?? 'conselheiro'})` });
        if (ev.tipo !== 'pedido') avisarNoQuadro();
      },
    });
    s.estado = r.fim === 'recusa' ? 'recusou' : 'ociosa';
  } catch (e) {
    const cancelado = e instanceof ErroClaude && e.codigo === 'cancelado';
    resposta.partes.push({ tipo: 'aviso', texto: cancelado ? 'Interrompido.' : e instanceof ErroClaude ? e.message : `Falhou: ${(e as Error)?.message ?? 'erro desconhecido'}` });
    for (const p of resposta.partes) if (p.tipo === 'ferramenta' && p.estado === 'rodando') p.estado = 'erro';
    for (const l of s.linhas) if (l.estado === 'rodando') Object.assign(l, { estado: 'falhou', fim: Date.now(), relatorio: l.relatorio || 'Interrompido.' });
    s.estado = cancelado ? 'interrompida' : 'erro';
  } finally {
    resposta.rodando = false;
    s.atualizadaEm = Date.now();
    estado.rodando = null;
    clearTimeout(gravacaoPendente);
    avisar(); // o botão volta a "Enviar" mesmo se a gravação falhar
    // Apagadas as sessões no meio da resposta: esta não volta para o aparelho.
    if (apagamentos === estado.apagamentos) await banco.salvar(s).catch(() => { /* sem armazenamento */ });
  }
}
