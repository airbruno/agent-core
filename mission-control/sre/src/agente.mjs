// O laço do agente SRE: um comandante e, quando há várias páginas abertas, investigadores em paralelo.
// É o padrão do workshop "Ship your first managed agent" (comandante + investigadores em threads),
// rodando no navegador sobre a Messages API. Sem DOM e sem armazenamento.
//
// Regras do laço:
// - O histórico só cresce (nada é editado depois de enviado): é o que o pensamento preservado exige.
// - Toda chamada de ferramenta recebe um resultado, mesmo quando falha ou a entrada vem inválida.
// - Recusa (`stop_reason: refusal`) encerra a vez sem rodar ferramentas.

import { chamar, paraEcoar, somarUso, ErroClaude, MODELOS } from './claude.mjs';

const MAX_VOLTAS = 40;
const MAX_RESULTADO = 24_000; // caracteres por resultado de ferramenta

// Confere a entrada contra o esquema da ferramenta (o subconjunto que as ferramentas usam).
export function validarEntrada(esquema, entrada) {
  if (!entrada || typeof entrada !== 'object' || Array.isArray(entrada)) return 'a entrada não é um objeto';
  const props = esquema?.properties ?? {};
  for (const k of esquema?.required ?? []) if (!(k in entrada)) return `falta o campo "${k}"`;
  for (const [k, v] of Object.entries(entrada)) {
    const p = props[k];
    if (!p) return `campo desconhecido "${k}"`;
    const ok = p.type === 'string' ? typeof v === 'string'
      : p.type === 'integer' ? Number.isInteger(v)
        : p.type === 'number' ? Number.isFinite(v)
          : p.type === 'boolean' ? typeof v === 'boolean'
            : p.type === 'array' ? Array.isArray(v)
              : p.type === 'object' ? v !== null && typeof v === 'object' && !Array.isArray(v) : true;
    if (!ok) return `o campo "${k}" deveria ser ${p.type}`;
    if (p.enum && !p.enum.includes(v)) return `o campo "${k}" deve ser um de: ${p.enum.join(', ')}`;
    if (p.type === 'array' && p.items?.type === 'object') {
      for (const [i, item] of v.entries()) {
        const erro = validarEntrada(p.items, item);
        if (erro) return `${k}[${i}]: ${erro}`;
      }
    }
  }
  return null;
}

const cortar = (texto) => (texto.length > MAX_RESULTADO ? `${texto.slice(0, MAX_RESULTADO)}\n[… cortado em ${MAX_RESULTADO} caracteres]` : texto);

// Antes de mandar uma mensagem nova: uma vez interrompida, a última resposta pode ter chamadas sem
// resultado. Devolve os blocos a somar à próxima mensagem do usuário.
export function pendencias(mensagens) {
  const ultima = mensagens.at(-1);
  if (!ultima || ultima.role !== 'assistant' || !Array.isArray(ultima.content)) return [];
  return ultima.content.filter((b) => b.type === 'tool_use')
    .map((b) => ({ type: 'tool_result', tool_use_id: b.id, is_error: true, content: 'Interrompido pelo usuário antes de rodar.' }));
}

// Acrescenta uma mensagem do usuário sem deixar duas seguidas do mesmo papel nem chamadas sem resultado.
export function acrescentarUsuario(mensagens, blocos) {
  const antes = pendencias(mensagens);
  const ultima = mensagens.at(-1);
  if (ultima?.role === 'user') {
    const conteudo = Array.isArray(ultima.content) ? ultima.content : [{ type: 'text', text: String(ultima.content) }];
    mensagens[mensagens.length - 1] = { role: 'user', content: [...conteudo, ...blocos] };
  } else {
    mensagens.push({ role: 'user', content: [...antes, ...blocos] });
  }
  return mensagens;
}

// Roda um agente até ele parar de chamar ferramentas. `executar(nome, entrada, { id })` devolve texto.
// `aoEvento` recebe: pedido, texto, progresso, ferramenta-inicio, ferramenta-fim, uso, recusa, aviso.
export async function rodarAgente({ chave, modelo, sistema, ferramentas, mensagens, executar, aoEvento = () => {}, sinal, chamarFn = chamar, fetchFn, maxVoltas = MAX_VOLTAS, esforco }) {
  let uso = null;
  let textoFinal = '';
  for (let volta = 1; volta <= maxVoltas; volta += 1) {
    if (sinal?.aborted) throw new ErroClaude('cancelado', 'Interrompido.');
    aoEvento({ tipo: 'pedido', volta });
    const tipos = new Map();
    const r = await chamarFn({
      chave, modelo, sistema, ferramentas, mensagens, sinal, fetchFn, esforco,
      aoEvento: (ev) => {
        if (ev.type === 'content_block_start') {
          tipos.set(ev.index, ev.content_block?.type);
          if (ev.content_block?.type === 'tool_use') aoEvento({ tipo: 'ferramenta-inicio', id: ev.content_block.id, nome: ev.content_block.name });
          if (ev.content_block?.type === 'fallback') aoEvento({ tipo: 'aviso', texto: `${ev.content_block.from?.model ?? 'o modelo'} recusou; ${ev.content_block.to?.model ?? 'outro modelo'} continuou.` });
          if (ev.content_block?.type === 'text') aoEvento({ tipo: 'texto-novo' });
        } else if (ev.type === 'content_block_delta') {
          if (ev.delta?.type === 'text_delta') aoEvento({ tipo: 'texto', texto: ev.delta.text });
          else if (ev.delta?.type === 'thinking_delta' && ev.delta.thinking) aoEvento({ tipo: 'progresso', texto: ev.delta.thinking, indice: ev.index });
        }
      },
    });
    uso = somarUso(uso, r.usage);
    // O uso fica no modelo que respondeu (um fallback pode trocar); modelo fora da tabela conta no pedido.
    aoEvento({ tipo: 'uso', modelo: MODELOS[r.model] ? r.model : modelo, uso: r.usage ?? null });

    const conteudo = paraEcoar(r.content);
    mensagens.push({ role: 'assistant', content: conteudo });
    textoFinal = conteudo.filter((b) => b.type === 'text').map((b) => b.text).join('');

    if (r.stop_reason === 'refusal') {
      // A recusa pode cortar uma chamada no meio: nenhuma ferramenta roda, e as chamadas recebem erro
      // para o histórico continuar válido na próxima mensagem.
      const chamadas = conteudo.filter((b) => b.type === 'tool_use');
      if (chamadas.length) mensagens.push({ role: 'user', content: chamadas.map((b) => ({ type: 'tool_result', tool_use_id: b.id, is_error: true, content: 'Resposta recusada; nada rodou.' })) });
      aoEvento({ tipo: 'recusa', detalhes: r.stop_details ?? null });
      return { fim: 'recusa', texto: textoFinal, uso, modelo: r.model ?? modelo };
    }
    if (r.stop_reason === 'pause_turn') continue;

    const chamadas = conteudo.filter((b) => b.type === 'tool_use');
    if (!chamadas.length) return { fim: r.stop_reason ?? 'end_turn', texto: textoFinal, uso, modelo: r.model ?? modelo };

    const cortada = r.stop_reason === 'max_tokens';
    const resultados = await Promise.all(chamadas.map(async (b) => {
      let conteudoResultado;
      let erro = false;
      const invalida = r.invalidas?.get?.(b.id);
      const def = ferramentas.find((f) => f.name === b.name);
      if (cortada) { conteudoResultado = 'A entrada foi cortada no limite de tokens da resposta. Repita a chamada com uma entrada menor.'; erro = true; }
      else if (invalida !== undefined) { conteudoResultado = JSON.stringify({ INVALID_JSON: invalida.slice(0, 2000) }); erro = true; }
      else if (!def) { conteudoResultado = `Ferramenta desconhecida: ${b.name}.`; erro = true; }
      else {
        const problema = validarEntrada(def.input_schema, b.input);
        if (problema) { conteudoResultado = `Entrada inválida: ${problema}.`; erro = true; }
        else {
          try {
            conteudoResultado = cortar(String(await executar(b.name, b.input, { id: b.id })));
          } catch (e) {
            if (e instanceof ErroClaude && e.codigo === 'cancelado') throw e;
            conteudoResultado = `Falhou: ${e?.message ?? 'erro desconhecido'}`;
            erro = true;
          }
        }
      }
      aoEvento({ tipo: 'ferramenta-fim', id: b.id, nome: b.name, entrada: b.input, resultado: conteudoResultado, erro });
      return { type: 'tool_result', tool_use_id: b.id, content: conteudoResultado, ...(erro ? { is_error: true } : {}) };
    }));
    mensagens.push({ role: 'user', content: resultados });
  }
  aoEvento({ tipo: 'aviso', texto: `Parei depois de ${maxVoltas} voltas sem terminar.` });
  return { fim: 'voltas', texto: textoFinal, uso, modelo };
}

// Um investigador por página, todos ao mesmo tempo, cada um no próprio contexto.
// `investigar({ id, pagina, briefing, aoEvento })` roda um investigador e devolve { texto, uso, modelo }.
// Devolve o texto que volta ao comandante.
export async function delegar(investigacoes, { investigar, aoEvento = () => {}, agora = () => Date.now(), sinal, maximo = 4 }) {
  const lista = investigacoes.slice(0, maximo);
  const resultados = await Promise.all(lista.map(async (inv, i) => {
    const id = `t${agora().toString(36)}-${i}`;
    const inicio = agora();
    aoEvento({ tipo: 'thread-inicio', id, pagina: inv.pagina, briefing: inv.briefing, inicio });
    try {
      const r = await investigar({ id, pagina: inv.pagina, briefing: inv.briefing, aoEvento: (ev) => aoEvento({ ...ev, thread: id }) });
      aoEvento({ tipo: 'thread-fim', id, relatorio: r.texto, uso: r.uso, modelo: r.modelo, fim: agora(), estado: r.fim === 'recusa' ? 'recusou' : 'concluiu' });
      return `## ${inv.pagina}\n${r.texto || '(sem relatório)'}`;
    } catch (e) {
      if (sinal?.aborted || (e instanceof ErroClaude && e.codigo === 'cancelado')) throw e;
      aoEvento({ tipo: 'thread-fim', id, relatorio: `Falhou: ${e?.message ?? 'erro'}`, fim: agora(), estado: 'falhou' });
      return `## ${inv.pagina}\nO investigador falhou: ${e?.message ?? 'erro desconhecido'}`;
    }
  }));
  const fora = investigacoes.length - lista.length;
  return resultados.join('\n\n') + (fora > 0 ? `\n\n(${fora} investigação(ões) não rodaram: o máximo é ${maximo} por vez.)` : '');
}
