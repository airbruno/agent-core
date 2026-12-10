// Cliente mínimo da Messages API da Anthropic para o Console SRE.
// fetch puro, sem SDK: o Mission Control não tem build nem dependências.
// Sem DOM e sem armazenamento: roda no navegador e no `node --test`.
//
// A Messages API aceita chamadas do navegador (CORS) com o cabeçalho
// `anthropic-dangerous-direct-browser-access`; a API de Managed Agents não aceita,
// por isso o agente roda o próprio laço aqui (agente.mjs).
// A chave só vai no cabeçalho x-api-key: nunca em URL, mensagem de erro, console ou DOM.

export const API_CLAUDE = 'https://api.anthropic.com/v1/messages';
export const VERSAO_API = '2026-10-21';
const BETA_FALLBACK = 'server-side-fallback-2026-07-01';
const BETA_PROGRESSO = 'thinking-display-updates-2026-08-18';
export const PREFIXO_CHAVE = 'sk-ant-';

// Preço em US$ por milhão de tokens. `progresso`: aceita thinking.display "updates".
// `fallback`: aceita `fallbacks: "default"` (o Haiku não tem fallback do lado do servidor).
export const MODELOS = Object.freeze({
  'claude-opus-5-5': { nome: 'Opus 5.5', entrada: 4, saida: 20, cacheLeitura: 0.2, progresso: true, fallback: true },
  'claude-sonnet-5-5': { nome: 'Sonnet 5.5', entrada: 2, saida: 10, cacheLeitura: 0.1, progresso: true, fallback: true },
  'claude-haiku-5-5': { nome: 'Haiku 5.5', entrada: 0.1, saida: 0.5, cacheLeitura: 0.01, progresso: false, fallback: false },
});
export const MODELO_COMANDANTE = 'claude-opus-5-5';
export const MODELO_INVESTIGADOR = 'claude-sonnet-5-5';
const MAX_TOKENS = 64_000;

// erro: chave | permissao | limite | sobrecarga | pedido | rede | cancelado
export class ErroClaude extends Error {
  constructor(codigo, mensagem, { espera = null } = {}) {
    super(mensagem);
    this.name = 'ErroClaude';
    this.codigo = codigo;
    this.espera = espera; // ms até tentar de novo, quando a API informa
  }
}

export const chaveValida = (chave) => typeof chave === 'string' && chave.startsWith(PREFIXO_CHAVE) && /^[\w-]{20,300}$/.test(chave);

// O corpo de um pedido. Ferramentas próprias com eager_input_streaming (a entrada chega aos poucos
// e o cliente valida); cache automático do prefixo; fallback do servidor em caso de recusa.
export function montarPedido({ modelo, sistema, ferramentas = [], mensagens, esforco = 'medium' }) {
  const info = MODELOS[modelo];
  if (!info) throw new ErroClaude('pedido', `Modelo desconhecido: ${modelo}.`);
  const corpo = {
    model: modelo,
    max_tokens: MAX_TOKENS,
    system: [{ type: 'text', text: sistema }],
    messages: mensagens,
    thinking: info.progresso ? { type: 'adaptive', display: 'updates' } : { type: 'adaptive' },
    output_config: { effort: esforco },
    cache_control: { type: 'ephemeral' },
    stream: true,
  };
  if (ferramentas.length) corpo.tools = ferramentas.map((f) => ({ name: f.name, description: f.description, input_schema: f.input_schema, eager_input_streaming: true }));
  const betas = [];
  if (info.fallback) { corpo.fallbacks = 'default'; betas.push(BETA_FALLBACK); }
  if (info.progresso) betas.push(BETA_PROGRESSO);
  return { corpo, betas };
}

// ---------- Streaming (SSE) ----------

// Separa um texto SSE em eventos { evento, dados }. Devolve também o resto ainda incompleto.
export function separarSSE(texto) {
  const partes = texto.replace(/\r\n/g, '\n').split('\n\n');
  const resto = partes.pop() ?? '';
  const eventos = [];
  for (const bloco of partes) {
    let evento = 'message';
    const dados = [];
    for (const linha of bloco.split('\n')) {
      if (linha.startsWith('event:')) evento = linha.slice(6).trim();
      else if (linha.startsWith('data:')) dados.push(linha.slice(5).replace(/^ /, ''));
    }
    if (dados.length) eventos.push({ evento, dados: dados.join('\n') });
  }
  return { eventos, resto };
}

// Junta os eventos do stream numa mensagem final. A entrada de uma ferramenta chega em pedaços
// (input_json_delta) e só é lida, estrita, no fim do bloco; o que não for JSON válido fica em `invalidas`.
export function criarMontagem() {
  let mensagem = null;
  const blocos = [];
  const parciais = new Map();
  const invalidas = new Map(); // id do tool_use -> texto recebido
  return {
    aplicar(ev) {
      switch (ev.type) {
        case 'message_start':
          mensagem = { ...ev.message, content: [] };
          break;
        case 'content_block_start': {
          const b = structuredClone(ev.content_block);
          if (b.type === 'tool_use') { parciais.set(ev.index, ''); b.input = {}; }
          blocos[ev.index] = b;
          break;
        }
        case 'content_block_delta': {
          const b = blocos[ev.index];
          const d = ev.delta ?? {};
          if (!b) break;
          if (d.type === 'text_delta') b.text = (b.text ?? '') + d.text;
          else if (d.type === 'input_json_delta') parciais.set(ev.index, (parciais.get(ev.index) ?? '') + d.partial_json);
          else if (d.type === 'thinking_delta') b.thinking = (b.thinking ?? '') + d.thinking;
          else if (d.type === 'signature_delta') b.signature = (b.signature ?? '') + d.signature;
          else if (d.type === 'citations_delta') (b.citations ??= []).push(d.citation);
          break;
        }
        case 'content_block_stop': {
          const b = blocos[ev.index];
          if (b?.type === 'tool_use') {
            const bruto = parciais.get(ev.index) ?? '';
            if (bruto.trim() === '') b.input = {};
            else {
              try {
                const v = JSON.parse(bruto);
                if (v && typeof v === 'object' && !Array.isArray(v)) b.input = v; else invalidas.set(b.id, bruto);
              } catch { invalidas.set(b.id, bruto); }
            }
          }
          break;
        }
        case 'message_delta':
          if (!mensagem) break;
          if (ev.delta?.stop_reason !== undefined) mensagem.stop_reason = ev.delta.stop_reason;
          if (ev.delta?.stop_details !== undefined) mensagem.stop_details = ev.delta.stop_details;
          if (ev.usage) mensagem.usage = { ...(mensagem.usage ?? {}), ...ev.usage };
          break;
        default:
          break;
      }
    },
    final() {
      if (!mensagem) throw new ErroClaude('rede', 'A resposta do Claude terminou antes de começar.');
      return { ...mensagem, content: blocos.filter(Boolean), invalidas };
    },
  };
}

// O que volta para o histórico. Depois de um fallback no meio da resposta, o que veio antes do último
// bloco `fallback` (pensamento, chamadas de ferramenta e blocos internos) é da tentativa recusada e sai;
// texto e o próprio bloco `fallback` ficam onde estavam.
export function paraEcoar(conteudo) {
  const ultimo = conteudo.map((b) => b.type).lastIndexOf('fallback');
  if (ultimo < 0) return conteudo;
  return conteudo.filter((b, i) => i >= ultimo || b.type === 'text' || b.type === 'fallback');
}

const espere = (ms, sinal) => new Promise((ok, falha) => {
  const t = setTimeout(ok, ms);
  sinal?.addEventListener?.('abort', () => { clearTimeout(t); falha(new ErroClaude('cancelado', 'Interrompido.')); }, { once: true });
});

async function erroDaResposta(r) {
  let mensagem = '';
  try { mensagem = String((await r.json())?.error?.message ?? ''); } catch { /* corpo ausente */ }
  const espera = Number(r.headers?.get?.('retry-after'));
  const ms = Number.isFinite(espera) && espera > 0 ? Math.min(espera, 60) * 1000 : null;
  if (r.status === 401) return new ErroClaude('chave', 'A API da Anthropic recusou a chave. Confira em Configurações.');
  if (r.status === 403) return new ErroClaude('permissao', 'A chave não tem permissão para este pedido.');
  if (r.status === 429) return new ErroClaude('limite', 'Limite de uso da API da Anthropic atingido.', { espera: ms });
  if (r.status === 529) return new ErroClaude('sobrecarga', 'A API da Anthropic está sobrecarregada.', { espera: ms });
  if (r.status >= 500) return new ErroClaude('rede', `A API da Anthropic respondeu HTTP ${r.status}.`, { espera: ms });
  return new ErroClaude('pedido', mensagem ? `Pedido recusado: ${mensagem.slice(0, 300)}` : `A API da Anthropic respondeu HTTP ${r.status}.`);
}

const repete = (e) => e instanceof ErroClaude && ['limite', 'sobrecarga', 'rede'].includes(e.codigo);

// Faz um pedido com streaming e devolve a mensagem final. `aoEvento(ev)` recebe cada evento do stream.
// Repete até `tentativas` vezes um erro passageiro (429, 529, 5xx, rede) que aconteça antes do primeiro byte.
export async function chamar({ chave, modelo, sistema, ferramentas, mensagens, esforco, fetchFn = fetch, sinal, aoEvento = () => {}, tentativas = 2, esperaBase = 1000 }) {
  if (!chaveValida(chave)) throw new ErroClaude('chave', 'Falta a chave da API da Anthropic (começa com sk-ant-).');
  const { corpo, betas } = montarPedido({ modelo, sistema, ferramentas, mensagens, esforco });
  const cabecalhos = {
    'content-type': 'application/json',
    'x-api-key': chave,
    'anthropic-version': VERSAO_API,
    'anthropic-dangerous-direct-browser-access': 'true',
  };
  if (betas.length) cabecalhos['anthropic-beta'] = betas.join(',');
  const texto = JSON.stringify(corpo);

  for (let tentativa = 0; ; tentativa += 1) {
    let r;
    try {
      r = await fetchFn(API_CLAUDE, { method: 'POST', headers: cabecalhos, body: texto, signal: sinal, cache: 'no-store' });
      if (!r.ok) throw await erroDaResposta(r);
      if (!r.body?.getReader) throw new ErroClaude('rede', 'O navegador não entregou a resposta em streaming.');
    } catch (e) {
      if (sinal?.aborted) throw new ErroClaude('cancelado', 'Interrompido.');
      const erro = e instanceof ErroClaude ? e : new ErroClaude('rede', 'Sem conexão com a API da Anthropic.');
      if (!repete(erro) || tentativa >= tentativas) throw erro;
      await espere(erro.espera ?? esperaBase * 2 ** tentativa, sinal);
      continue;
    }
    return lerStream(r.body, aoEvento, sinal);
  }
}

async function lerStream(corpo, aoEvento, sinal) {
  const leitor = corpo.getReader();
  const decodificador = new TextDecoder();
  const montagem = criarMontagem();
  let resto = '';
  try {
    for (;;) {
      let pedaco;
      try {
        pedaco = await leitor.read();
      } catch {
        if (sinal?.aborted) throw new ErroClaude('cancelado', 'Interrompido.');
        throw new ErroClaude('rede', 'A conexão com a API da Anthropic caiu no meio da resposta.');
      }
      if (pedaco.done) break;
      const separado = separarSSE(resto + decodificador.decode(pedaco.value, { stream: true }));
      resto = separado.resto;
      for (const { dados } of separado.eventos) {
        let ev;
        try { ev = JSON.parse(dados); } catch { continue; }
        if (ev.type === 'error') {
          const tipo = ev.error?.type;
          throw new ErroClaude(tipo === 'overloaded_error' ? 'sobrecarga' : tipo === 'rate_limit_error' ? 'limite' : 'rede',
            `A API da Anthropic interrompeu a resposta${ev.error?.message ? `: ${String(ev.error.message).slice(0, 200)}` : '.'}`);
        }
        montagem.aplicar(ev);
        aoEvento(ev);
      }
    }
  } finally {
    leitor.releaseLock?.();
  }
  return montagem.final();
}

// ---------- Custo ----------

// Soma o uso de uma resposta num acumulador { entrada, saida, cacheLeitura, cacheEscrita }.
export function somarUso(acc, uso) {
  const a = acc ?? { entrada: 0, saida: 0, cacheLeitura: 0, cacheEscrita: 0 };
  if (!uso) return a;
  return {
    entrada: a.entrada + (uso.input_tokens ?? 0),
    saida: a.saida + (uso.output_tokens ?? 0),
    cacheLeitura: a.cacheLeitura + (uso.cache_read_input_tokens ?? 0),
    cacheEscrita: a.cacheEscrita + (uso.cache_creation_input_tokens ?? 0),
  };
}

// Estimativa em US$ (a gravação no cache custa 1,25x a entrada). É estimativa: o faturamento é o da Anthropic.
export function custo(modelo, uso) {
  const p = MODELOS[modelo];
  if (!p || !uso) return 0;
  return (uso.entrada * p.entrada + uso.saida * p.saida + uso.cacheLeitura * p.cacheLeitura + uso.cacheEscrita * p.entrada * 1.25) / 1e6;
}
