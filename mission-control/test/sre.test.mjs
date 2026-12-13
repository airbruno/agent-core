// Testes do Console SRE (mission-control/sre): cliente da Messages API, laço do agente,
// ferramentas sobre o documento do painel e o Markdown seguro.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import { separarSSE, criarMontagem, paraEcoar, chamar, montarPedido, ErroClaude, custo, somarUso, chaveValida, API_CLAUDE } from '../sre/src/claude.mjs';
import { rodarAgente, delegar, validarEntrada, acrescentarUsuario } from '../sre/src/agente.mjs';
import { paginasAbertas, incidentesResolvidos, perguntaDoIncidente, estadoDosProjetos, repoDoProjeto, eventosDoPainel, filtrarEventos, executarFerramenta, FERRAMENTAS_COMANDANTE,
  FERRAMENTAS_INVESTIGADOR, nomeDeArquivo, caminhoDoCadernoValido, decodificarConteudo, mergesDeExemplo, diffDoPr } from '../sre/src/ferramentas.mjs';
import { analisarMarkdown, trechos } from '../sre/src/markdown.mjs';

const doc = JSON.parse(readFileSync(new URL('../exemplo/metricas.json', import.meta.url), 'utf8'));
const CHAVE = 'sk-ant-api03-teste_teste_teste_teste';

// Corpo SSE a partir de eventos, partido em pedaços de tamanho fixo (para testar a remontagem).
function corpoSSE(eventos, tamanho = 37) {
  const texto = eventos.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join('');
  const bytes = new TextEncoder().encode(texto);
  let pos = 0;
  return new ReadableStream({
    pull(c) {
      if (pos >= bytes.length) { c.close(); return; }
      c.enqueue(bytes.slice(pos, pos + tamanho));
      pos += tamanho;
    },
  });
}
const resposta = (eventos, status = 200) => new Response(status === 200 ? corpoSSE(eventos) : JSON.stringify({ error: { message: 'falhou' } }), { status });

// Uma mensagem completa em eventos de stream.
function eventosDe({ texto = null, ferramentas = [], parar = 'end_turn', modelo = 'claude-opus-5-5', pensamento = null }) {
  const ev = [{ type: 'message_start', message: { id: 'msg_1', type: 'message', role: 'assistant', model: modelo, content: [], usage: { input_tokens: 100, output_tokens: 1, cache_read_input_tokens: 50 } } }];
  let i = 0;
  if (pensamento !== null) {
    ev.push({ type: 'content_block_start', index: i, content_block: { type: 'thinking', thinking: '' } },
      { type: 'content_block_delta', index: i, delta: { type: 'thinking_delta', thinking: pensamento } },
      { type: 'content_block_delta', index: i, delta: { type: 'signature_delta', signature: 'assinatura' } },
      { type: 'content_block_stop', index: i });
    i += 1;
  }
  if (texto !== null) {
    ev.push({ type: 'content_block_start', index: i, content_block: { type: 'text', text: '' } });
    for (const parte of texto.match(/.{1,5}/gs) ?? []) ev.push({ type: 'content_block_delta', index: i, delta: { type: 'text_delta', text: parte } });
    ev.push({ type: 'content_block_stop', index: i });
    i += 1;
  }
  for (const f of ferramentas) {
    ev.push({ type: 'content_block_start', index: i, content_block: { type: 'tool_use', id: f.id, name: f.nome, input: {} } });
    const j = f.bruto ?? JSON.stringify(f.entrada ?? {});
    for (const parte of j.match(/.{1,4}/gs) ?? []) ev.push({ type: 'content_block_delta', index: i, delta: { type: 'input_json_delta', partial_json: parte } });
    ev.push({ type: 'content_block_stop', index: i });
    i += 1;
  }
  ev.push({ type: 'message_delta', delta: { stop_reason: parar }, usage: { output_tokens: 42 } }, { type: 'message_stop' });
  return ev;
}

test('separarSSE junta linhas de dados e guarda o resto incompleto', () => {
  const { eventos, resto } = separarSSE('event: a\ndata: {"x":1}\n\nevent: b\r\ndata: {"y"\r\n\r\nevent: c\ndata: {"z"');
  assert.deepEqual(eventos.map((e) => e.evento), ['a', 'b']);
  assert.equal(eventos[1].dados, '{"y"');
  assert.equal(resto, 'event: c\ndata: {"z"');
});

test('a montagem junta texto, pensamento com assinatura, entrada de ferramenta e uso', () => {
  const m = criarMontagem();
  for (const ev of eventosDe({ texto: 'Olá, mundo', pensamento: 'Vou olhar o CI.', ferramentas: [{ id: 'tu1', nome: 'listar_paginas', entrada: { a: 'b' } }, { id: 'tu2', nome: 'x', bruto: '{"a": "sem fim' }] })) m.aplicar(ev);
  const r = m.final();
  assert.equal(r.stop_reason, 'end_turn');
  assert.equal(r.usage.output_tokens, 42);
  assert.equal(r.usage.input_tokens, 100);
  assert.deepEqual(r.content[0], { type: 'thinking', thinking: 'Vou olhar o CI.', signature: 'assinatura' });
  assert.equal(r.content[1].text, 'Olá, mundo');
  assert.deepEqual(r.content[2].input, { a: 'b' });
  assert.deepEqual(r.content[3].input, {});
  assert.equal(r.invalidas.get('tu2'), '{"a": "sem fim');
});

test('paraEcoar tira o que a tentativa recusada fez antes do último fallback', () => {
  const conteudo = [
    { type: 'thinking', thinking: '', signature: 's1' }, { type: 'text', text: 'parcial' }, { type: 'tool_use', id: 'a', name: 'x', input: {} },
    { type: 'fallback', from: { model: 'claude-opus-5-5' }, to: { model: 'claude-opus-4-8' } },
    { type: 'thinking', thinking: '', signature: 's2' }, { type: 'tool_use', id: 'b', name: 'y', input: {} },
  ];
  assert.deepEqual(paraEcoar(conteudo).map((b) => b.type), ['text', 'fallback', 'thinking', 'tool_use']);
  const sem = [{ type: 'text', text: 'oi' }];
  assert.equal(paraEcoar(sem), sem);
});

test('montarPedido liga cache, esforço, ferramentas com streaming de entrada e o fallback certo por modelo', () => {
  const ferramentas = FERRAMENTAS_INVESTIGADOR.slice(0, 1);
  const opus = montarPedido({ modelo: 'claude-opus-5-5', sistema: 's', ferramentas, mensagens: [] });
  assert.equal(opus.corpo.fallbacks, 'default');
  assert.deepEqual(opus.corpo.thinking, { type: 'adaptive', display: 'updates' });
  assert.deepEqual(opus.corpo.output_config, { effort: 'medium' });
  assert.deepEqual(opus.corpo.cache_control, { type: 'ephemeral' });
  assert.equal(opus.corpo.tools[0].eager_input_streaming, true);
  assert.deepEqual(opus.betas, ['server-side-fallback-2026-07-01', 'thinking-display-updates-2026-08-18']);
  const haiku = montarPedido({ modelo: 'claude-haiku-5-5', sistema: 's', mensagens: [] });
  assert.equal(haiku.corpo.fallbacks, undefined);
  assert.deepEqual(haiku.betas, []);
  assert.equal(haiku.corpo.tools, undefined);
  assert.throws(() => montarPedido({ modelo: 'gpt', sistema: 's', mensagens: [] }), ErroClaude);
});

test('chamar manda os cabeçalhos do navegador e a chave só no x-api-key', async () => {
  let pedido;
  const r = await chamar({
    chave: CHAVE, modelo: 'claude-sonnet-5-5', sistema: 'S', mensagens: [{ role: 'user', content: 'oi' }],
    fetchFn: async (url, opcoes) => { pedido = { url, opcoes }; return resposta(eventosDe({ texto: 'pronto' })); },
  });
  assert.equal(pedido.url, API_CLAUDE);
  assert.equal(pedido.opcoes.headers['x-api-key'], CHAVE);
  assert.equal(pedido.opcoes.headers['anthropic-version'], '2026-10-21');
  assert.equal(pedido.opcoes.headers['anthropic-dangerous-direct-browser-access'], 'true');
  assert.ok(!pedido.opcoes.body.includes(CHAVE));
  assert.equal(JSON.parse(pedido.opcoes.body).stream, true);
  assert.equal(r.content[0].text, 'pronto');
});

test('chamar repete 529 e 429 antes de desistir, e não repete 401', async () => {
  let n = 0;
  const r = await chamar({
    chave: CHAVE, modelo: 'claude-opus-5-5', sistema: 'S', mensagens: [], esperaBase: 1,
    fetchFn: async () => { n += 1; return n < 3 ? new Response('{}', { status: n === 1 ? 529 : 429, headers: { 'retry-after': '0' } }) : resposta(eventosDe({ texto: 'ok' })); },
  });
  assert.equal(n, 3);
  assert.equal(r.content[0].text, 'ok');
  let m = 0;
  await assert.rejects(chamar({ chave: CHAVE, modelo: 'claude-opus-5-5', sistema: 'S', mensagens: [], fetchFn: async () => { m += 1; return new Response('{}', { status: 401 }); } }),
    (e) => e instanceof ErroClaude && e.codigo === 'chave');
  assert.equal(m, 1);
  await assert.rejects(chamar({ chave: 'errada', modelo: 'claude-opus-5-5', sistema: 'S', mensagens: [] }), (e) => e.codigo === 'chave');
});

test('chamar transforma o evento de erro no meio do stream em ErroClaude', async () => {
  const ev = [eventosDe({ texto: 'a' })[0], { type: 'error', error: { type: 'overloaded_error', message: 'Overloaded' } }];
  await assert.rejects(chamar({ chave: CHAVE, modelo: 'claude-opus-5-5', sistema: 'S', mensagens: [], fetchFn: async () => resposta(ev) }),
    (e) => e instanceof ErroClaude && e.codigo === 'sobrecarga');
});

test('custo e uso somam entrada, saída e cache', () => {
  const uso = somarUso(somarUso(null, { input_tokens: 1_000_000, output_tokens: 0 }), { output_tokens: 1_000_000, cache_read_input_tokens: 1_000_000, cache_creation_input_tokens: 0 });
  assert.deepEqual(uso, { entrada: 1_000_000, saida: 1_000_000, cacheLeitura: 1_000_000, cacheEscrita: 0 });
  assert.equal(custo('claude-opus-5-5', uso), 4 + 20 + 0.2);
  assert.equal(chaveValida(CHAVE), true);
  assert.equal(chaveValida('sk-ant-x'), false);
});

test('validarEntrada confere obrigatórios, tipos, enum e listas de objetos', () => {
  const def = FERRAMENTAS_COMANDANTE.find((f) => f.name === 'delegar_investigacoes').input_schema;
  assert.equal(validarEntrada(def, { investigacoes: [{ pagina: 'a#1', briefing: 'b' }] }), null);
  assert.match(validarEntrada(def, {}), /falta/);
  assert.match(validarEntrada(def, { investigacoes: [{ pagina: 1, briefing: 'b' }] }), /investigacoes\[0\]/);
  const ev = FERRAMENTAS_COMANDANTE.find((f) => f.name === 'ler_eventos').input_schema;
  assert.match(validarEntrada(ev, { nivel: 'FATAL' }), /deve ser um de/);
  assert.match(validarEntrada(ev, { outro: 1 }), /desconhecido/);
});

test('rodarAgente roda ferramentas, devolve resultado a cada chamada e para no fim da vez', async () => {
  const respostas = [
    eventosDe({ pensamento: 'Primeiro as páginas.', ferramentas: [{ id: 'a', nome: 'listar_paginas', entrada: {} }, { id: 'b', nome: 'ler_eventos', entrada: { nivel: 'FATAL' } }, { id: 'c', nome: 'obter_diff', bruto: '{"projeto": ' }], parar: 'tool_use' }),
    eventosDe({ texto: 'Causa raiz: CI.' }),
  ];
  const pedidos = [];
  const eventos = [];
  const mensagens = [{ role: 'user', content: 'Conduza o incidente.' }];
  const r = await rodarAgente({
    chave: CHAVE, modelo: 'claude-opus-5-5', sistema: 'S', ferramentas: FERRAMENTAS_COMANDANTE, mensagens,
    fetchFn: async (url, o) => { pedidos.push(JSON.parse(o.body)); return resposta(respostas.shift()); },
    executar: async (nome) => `resultado de ${nome}`,
    aoEvento: (e) => eventos.push(e),
  });
  assert.equal(r.fim, 'end_turn');
  assert.equal(r.texto, 'Causa raiz: CI.');
  assert.equal(pedidos.length, 2);
  const resultados = mensagens[2].content;
  assert.deepEqual(resultados.map((x) => [x.tool_use_id, x.is_error === true]), [['a', false], ['b', true], ['c', true]]);
  assert.equal(resultados[0].content, 'resultado de listar_paginas');
  assert.match(resultados[2].content, /INVALID_JSON/);
  // O pensamento volta igual, com a assinatura, no segundo pedido.
  assert.deepEqual(pedidos[1].messages[1].content[0], { type: 'thinking', thinking: 'Primeiro as páginas.', signature: 'assinatura' });
  assert.ok(eventos.some((e) => e.tipo === 'progresso' && e.texto === 'Primeiro as páginas.'));
  assert.equal(eventos.filter((e) => e.tipo === 'ferramenta-fim').length, 3);
  assert.equal(r.uso.saida, 84);
});

test('chamar recusa o stream que acaba sem message_stop', async () => {
  const cortado = eventosDe({ texto: 'resposta pela met' }).filter((e) => e.type !== 'message_stop' && e.type !== 'message_delta');
  await assert.rejects(chamar({ chave: CHAVE, modelo: 'claude-opus-5-5', sistema: 'S', mensagens: [], tentativas: 0, fetchFn: async () => resposta(cortado) }),
    (e) => e instanceof ErroClaude && e.codigo === 'rede' && /cortada/.test(e.message));
});

test('rodarAgente não grava resposta vazia no histórico', async () => {
  const mensagens = [{ role: 'user', content: 'x' }];
  const r = await rodarAgente({ chave: CHAVE, modelo: 'claude-opus-5-5', sistema: 'S', ferramentas: [], mensagens, executar: async () => '',
    fetchFn: async () => resposta(eventosDe({ parar: 'refusal' })) });
  assert.equal(r.fim, 'recusa');
  assert.equal(mensagens.length, 1);
  acrescentarUsuario(mensagens, [{ type: 'text', text: 'de novo' }]);
  assert.deepEqual(mensagens.map((m) => m.role), ['user']);
});

test('rodarAgente para na recusa sem rodar ferramentas e deixa o histórico válido', async () => {
  let rodou = false;
  const mensagens = [{ role: 'user', content: 'x' }];
  const r = await rodarAgente({
    chave: CHAVE, modelo: 'claude-opus-5-5', sistema: 'S', ferramentas: FERRAMENTAS_COMANDANTE, mensagens,
    fetchFn: async () => resposta(eventosDe({ ferramentas: [{ id: 'z', nome: 'listar_paginas', entrada: {} }], parar: 'refusal' })),
    executar: async () => { rodou = true; return ''; },
  });
  assert.equal(r.fim, 'recusa');
  assert.equal(rodou, false);
  assert.equal(mensagens.at(-1).content[0].tool_use_id, 'z');
});

test('acrescentarUsuario responde chamadas pendentes e não repete o papel', () => {
  const m = [{ role: 'user', content: 'a' }, { role: 'assistant', content: [{ type: 'tool_use', id: 'p', name: 'x', input: {} }] }];
  acrescentarUsuario(m, [{ type: 'text', text: 'b' }]);
  assert.deepEqual(m[2].content.map((b) => b.type), ['tool_result', 'text']);
  acrescentarUsuario(m, [{ type: 'text', text: 'c' }]);
  assert.equal(m.length, 3);
  assert.equal(m[2].content.at(-1).text, 'c');
});

test('delegar roda os investigadores em paralelo e junta os relatórios', async () => {
  let emCurso = 0;
  let pico = 0;
  const eventos = [];
  let t = 1000;
  const texto = await delegar([{ pagina: 'logbook#1', briefing: 'a' }, { pagina: 'yield-maker#2', briefing: 'b' }, { pagina: 'x#3', briefing: 'c' }], {
    agora: () => (t += 1),
    aoEvento: (e) => eventos.push(e),
    investigar: async ({ pagina }) => {
      emCurso += 1; pico = Math.max(pico, emCurso);
      await new Promise((ok) => setTimeout(ok, 10));
      emCurso -= 1;
      if (pagina === 'x#3') throw new Error('sem rede');
      return { texto: `Causa raiz de ${pagina}`, uso: null, modelo: 'claude-sonnet-5-5', fim: 'end_turn' };
    },
  });
  assert.equal(pico, 3);
  assert.match(texto, /## logbook#1\nCausa raiz de logbook#1/);
  assert.match(texto, /## x#3\nO investigador falhou: sem rede/);
  assert.deepEqual(eventos.filter((e) => e.tipo === 'thread-fim').map((e) => e.estado).sort(), ['concluiu', 'concluiu', 'falhou']);
});

test('páginas abertas: quebrou é crítica, atenção é alta, com id projeto#número', () => {
  const p = paginasAbertas(doc);
  const n = doc.escopos.geral.quebrou.length + doc.escopos.geral.atencao.length;
  assert.equal(p.length, n);
  assert.ok(p[0].severidade === 'critica');
  assert.ok(p.some((x) => x.id === 'yield-maker#18' && x.sinal === 'prova-falhou'));
  assert.ok(p.some((x) => x.id === 'logbook#60' && x.severidade === 'alta'));
  const estados = estadoDosProjetos(doc);
  assert.equal(estados.find((e) => e.id === 'yield-maker').tom, 'critico');
  assert.equal(repoDoProjeto(doc, 'logbook', 'outro'), 'airbruno/logbook');
  assert.equal(repoDoProjeto({ escopos: {} }, 'x', 'dono'), 'dono/x');
});

test('eventos do painel saem em ordem e filtram por nível, projeto e texto', () => {
  const ev = eventosDoPainel(doc, { merges: mergesDeExemplo(doc) });
  assert.ok(ev.length > 10);
  for (let i = 1; i < ev.length; i += 1) assert.ok(Date.parse(ev[i - 1].ts) >= Date.parse(ev[i].ts));
  const erros = filtrarEventos(ev, { nivel: 'ERROR' });
  assert.ok(erros.length && erros.every((e) => e.nivel === 'ERROR'));
  const avisos = filtrarEventos(ev, { nivel: 'WARN' });
  assert.ok(avisos.every((e) => e.nivel === 'ERROR' || e.nivel === 'WARN'));
  assert.ok(filtrarEventos(ev, { projeto: 'logbook' }).every((e) => e.projeto === 'logbook'));
  assert.ok(filtrarEventos(ev, { contem: 'MERGE PR' }).length >= 4);
  assert.equal(filtrarEventos(ev, { limite: 3 }).length, 3);
});

function contexto(extra = {}) {
  const notas = new Map();
  const saidas = [];
  return {
    doc, sessoes: [], dono: 'airbruno', gh: null, vault: 'airbruno/knowledge-vault', agora: () => Date.parse(doc.geradoEm),
    caderno: {
      listar: () => [...notas.values()],
      ler: (c) => notas.get(c) ?? null,
      gravar: (c, t) => notas.set(c, { caminho: c, conteudo: t, atualizada: 'agora' }),
    },
    saidas: { gravar: (nome, texto) => saidas.push({ nome, texto }) },
    _saidas: saidas,
    ...extra,
  };
}

test('ferramentas sobre o documento: páginas, métrica, nome inválido, merges e eventos', async () => {
  const ctx = contexto();
  const paginas = JSON.parse(await executarFerramenta('listar_paginas', {}, ctx));
  assert.equal(paginas.paginas.length, paginasAbertas(doc).length);
  const m = JSON.parse(await executarFerramenta('obter_metrica', { projeto: 'logbook', metrica: 'ciclo-tarefa' }, ctx));
  assert.equal(m.unidade, 'horas');
  assert.ok(Array.isArray(m.serie));
  const errada = JSON.parse(await executarFerramenta('obter_metrica', { projeto: 'geral', metrica: 'latencia' }, ctx));
  assert.ok(errada.metricas.confiabilidade.includes('taxa-falha-ci'));
  assert.ok(errada.projetos.includes('logbook'));
  const merges = JSON.parse(await executarFerramenta('listar_merges', { horas: 12 }, ctx));
  assert.ok(merges.merges.length >= 2 && merges.merges.every((x) => x.exemplo));
  assert.match(await executarFerramenta('obter_diff', { projeto: 'logbook', numero: 58 }, ctx), /cache\.ler/);
  assert.match(await executarFerramenta('obter_diff', { projeto: 'nenhum', numero: 1 }, ctx), /Projeto desconhecido/);
  assert.match(await executarFerramenta('ler_eventos', { nivel: 'ERROR', limite: 5 }, ctx), /ERROR/);
  assert.match(await executarFerramenta('ler_issue', { projeto: 'logbook', numero: 1 }, ctx), /modo de exemplo/);
  assert.match(await executarFerramenta('ler_runbook', {}, ctx), /Causa raiz/);
});

test('caderno e relatório só aceitam caminhos e nomes simples', async () => {
  const ctx = contexto();
  assert.match(await executarFerramenta('anotar_no_caderno', { caminho: '/incidentes/2026-12-04-logbook.md', conteudo: 'CI externo.' }, ctx), /gravada/);
  assert.match(await executarFerramenta('anotar_no_caderno', { caminho: '/../fora.md', conteudo: 'x' }, ctx), /inválido/);
  assert.match(await executarFerramenta('ler_caderno', {}, ctx), /2026-12-04-logbook/);
  assert.equal(await executarFerramenta('ler_caderno', { caminho: '/incidentes/2026-12-04-logbook.md' }, ctx), 'CI externo.');
  assert.match(await executarFerramenta('escrever_postmortem', { nome: '../../pm 1', markdown: '# PM' }, ctx), /pm_1\.md/);
  assert.deepEqual(ctx._saidas, [{ nome: 'pm_1.md', texto: '# PM' }]);
  assert.equal(nomeDeArquivo('..'), null);
  assert.equal(caminhoDoCadernoValido('/a/b.md'), true);
  assert.equal(caminhoDoCadernoValido('a.md'), false);
});

test('ferramentas com GitHub: issue, diff e vault pelo cliente injetado', async () => {
  const chamadas = [];
  const gh = {
    async get(caminho, params) {
      chamadas.push(caminho);
      if (caminho === '/repos/airbruno/logbook/issues/18') return { number: 18, title: 'T', state: 'open', labels: [{ name: 'agente:bloqueada' }], body: 'Motivo: 3', user: { login: 'b' } };
      if (caminho === '/repos/airbruno/logbook/issues/18/comments') return [{ user: { login: 'bot' }, created_at: '2026-12-04T00:00:00Z', body: 'Rodada 2 de 3' }];
      if (caminho === '/repos/airbruno/logbook/pulls/5/files') return [{ filename: 'a.ts', patch: '@@ -1 +1 @@\n-a\n+b', status: 'modified' }];
      if (caminho === '/repos/airbruno/knowledge-vault') return { default_branch: 'main' };
      if (caminho === '/repos/airbruno/knowledge-vault/git/trees/main') { assert.equal(params.recursive, 1); return { tree: [{ type: 'blob', path: 'notas/ci.md', size: 9 }, { type: 'blob', path: 'img.png' }] }; }
      if (caminho === '/repos/airbruno/knowledge-vault/contents/notas/ci.md') return { type: 'file', content: Buffer.from('CI ok ✓').toString('base64') };
      return null;
    },
    async paginar(caminho, params) { const r = await this.get(caminho, params); return Array.isArray(r) ? r : []; },
  };
  const ctx = contexto({ gh });
  const issue = JSON.parse(await executarFerramenta('ler_issue', { projeto: 'logbook', numero: 18 }, ctx));
  assert.deepEqual(issue.etiquetas, ['agente:bloqueada']);
  assert.equal(issue.comentarios[0].texto, 'Rodada 2 de 3');
  assert.match(await executarFerramenta('obter_diff', { projeto: 'logbook', numero: 5 }, ctx), /diff --git a\/a\.ts b\/a\.ts\n@@/);
  assert.deepEqual(JSON.parse(await executarFerramenta('ler_memoria', {}, ctx)).notas, [{ caminho: 'notas/ci.md', bytes: 9 }]);
  assert.equal(await executarFerramenta('ler_memoria', { caminho: 'notas/ci.md' }, ctx), 'CI ok ✓');
  await assert.rejects(executarFerramenta('ler_memoria', { caminho: '../x.md' }, ctx));
  assert.equal(await diffDoPr(gh, 'airbruno/logbook', 99), null);
  assert.equal(decodificarConteudo(Buffer.from('é').toString('base64')), 'é');
});

test('ler_issue lê todas as páginas de comentários e devolve os últimos', async () => {
  const comentarios = Array.from({ length: 130 }, (_, i) => ({ user: { login: 'bot' }, created_at: '2026-12-04T00:00:00Z', body: `c${i}` }));
  const gh = {
    async get(caminho) { return caminho.endsWith('/issues/18') ? { number: 18, title: 'T', state: 'open', labels: [], body: '', user: { login: 'b' } } : null; },
    async paginar(caminho) { assert.ok(caminho.endsWith('/issues/18/comments')); return comentarios; },
  };
  const issue = JSON.parse(await executarFerramenta('ler_issue', { projeto: 'logbook', numero: 18 }, contexto({ gh })));
  assert.equal(issue.totalDeComentarios, 130);
  assert.equal(issue.comentarios.at(-1).texto, 'c129');
  assert.equal(issue.comentarios[0].texto, 'c100');
});

test('merges: falha de leitura vira aviso, não "nenhum merge", e ler_eventos lê os merges sem a tela', async () => {
  const fim = Date.parse(doc.geradoEm);
  const pedidos = [];
  const gh = {
    async get() { return null; },
    async paginar(caminho, params, parar) {
      pedidos.push(caminho);
      if (caminho.includes('/logbook/')) throw new Error('rede');
      const pr = { number: 7, title: 'PR', user: { login: 'b' }, merged_at: new Date(fim - 3_600_000).toISOString(), updated_at: new Date(fim - 3_600_000).toISOString(), html_url: 'https://github.com/x/y/pull/7', base: { ref: 'main' }, merge_commit_sha: 'abcdef123' };
      const velho = { ...pr, number: 1, updated_at: new Date(fim - 400 * 3_600_000).toISOString() };
      return [pr, velho].filter((p) => !(parar && parar(p)));
    },
  };
  const ctx = contexto({ gh });
  const r = JSON.parse(await executarFerramenta('listar_merges', { horas: 48 }, ctx));
  assert.match(r.aviso, /logbook/);
  assert.ok(r.merges.every((m) => m.numero === 7 && m.projeto !== 'logbook'));
  assert.ok(r.merges.length > 0);
  pedidos.length = 0;
  const ev = await executarFerramenta('ler_eventos', { limite: 300 }, ctx);
  assert.ok(pedidos.length > 0); // sem `ctx.merges`, a ferramenta lê
  assert.match(ev, /aviso: não consegui ler os merges de logbook/);
});

test('diff: primeiro arquivo grande entra cortado e a contagem do resto é certa', async () => {
  const grande = { filename: 'a.ts', patch: 'x'.repeat(30_000), status: 'modified' };
  const outro = { filename: 'b.ts', patch: 'diff --git dentro do patch', status: 'modified' };
  const texto = await diffDoPr({ async get() { return [grande, outro, outro]; } }, 'a/b', 1);
  assert.match(texto, /^diff --git a\/a\.ts/);
  assert.match(texto, /patch de a\.ts cortado/);
  assert.match(texto, /mais 2 arquivo\(s\) fora do limite/);
});

test('caderno: gravação recusada pelo aparelho não é anunciada como feita', async () => {
  const ctx = contexto();
  ctx.caderno.gravar = () => false;
  assert.match(await executarFerramenta('anotar_no_caderno', { caminho: '/n.md', conteudo: 'x' }, ctx), /Não consegui gravar/);
});

test('Markdown: tabela, lista, código, citação e link só para o GitHub', () => {
  const b = analisarMarkdown('# Resumo\n\n| página | causa |\n|---|---|\n| logbook#1 | **CI** |\n\n- um\n- dois `x`\n\n```\ncodigo <b>\n```\n\n> **Causa raiz:** `ci` — frase\n\nVeja [PR](https://github.com/a/b/pull/1) e [mal](javascript:alert(1)).');
  assert.deepEqual(b.map((x) => x.tipo), ['titulo', 'tabela', 'lista', 'codigo', 'citacao', 'paragrafo']);
  assert.equal(b[1].linhas[0][1][0].t, 'forte');
  assert.equal(b[3].texto, 'codigo <b>');
  const ult = b[5].trechos;
  assert.deepEqual(ult.find((t) => t.t === 'link'), { t: 'link', v: 'PR', href: 'https://github.com/a/b/pull/1' });
  assert.ok(!ult.some((t) => String(t.href ?? '').startsWith('javascript')));
  assert.deepEqual(trechos('a *b* c'), [{ t: 'texto', v: 'a ' }, { t: 'enfase', v: 'b' }, { t: 'texto', v: ' c' }]);
});

test('incidentes resolvidos: ordem, duração, MTTR, o mais longo e contagens', () => {
  const d = { periodo: { dias: 7 }, escopos: { geral: { incidentes: [
    { tipo: 'tarefa-bloqueada', projeto: 'a', titulo: 'T1', link: 'https://github.com/x/a/issues/5', inicio: '2026-12-01T00:00:00Z', fim: '2026-12-01T02:00:00Z' },
    { tipo: 'prova-falhou', projeto: 'b', titulo: 'T2', link: 'https://github.com/x/b/issues/9', inicio: '2026-12-02T00:00:00Z', fim: '2026-12-02T10:00:00Z' },
    { tipo: 'tarefa-bloqueada', projeto: 'a', titulo: 'T3', link: 'https://github.com/x/a/issues/7', inicio: '2026-12-03T00:00:00Z', fim: '2026-12-03T04:00:00Z' },
    { tipo: 'tarefa-bloqueada', projeto: 'a', titulo: 'ruim', link: '', inicio: 'x', fim: '2026-11-30T00:00:00Z' },
  ] } } };
  const { itens, resumo } = incidentesResolvidos(d);
  assert.deepEqual(itens.map((i) => i.titulo), ['T3', 'T2', 'T1', 'ruim']);
  assert.deepEqual(itens.map((i) => i.horas), [4, 10, 2, null]);
  assert.equal(resumo.total, 4);
  assert.equal(resumo.mttrHoras, 4);
  assert.equal(resumo.maisLongoHoras, 10);
  assert.deepEqual(resumo.porProjeto, [{ id: 'a', n: 3 }, { id: 'b', n: 1 }]);
  assert.deepEqual(resumo.porTipo, [{ id: 'tarefa-bloqueada', n: 3 }, { id: 'prova-falhou', n: 1 }]);
  assert.equal(resumo.dias, 7);
  assert.match(perguntaDoIncidente(itens[0]), /incidente a#7 \(tarefa-bloqueada: T3\)/);
  const vazio = incidentesResolvidos({ escopos: { geral: {} } });
  assert.equal(vazio.resumo.total, 0);
  assert.equal(vazio.resumo.mttrHoras, null);
});

test('a ferramenta listar_incidentes devolve o resumo e filtra por projeto', async () => {
  const ctx = { doc, sessoes: [], dono: null, gh: null, agora: () => Date.parse(doc.geradoEm) };
  assert.ok(FERRAMENTAS_INVESTIGADOR.some((f) => f.name === 'listar_incidentes'));
  const tudo = JSON.parse(await executarFerramenta('listar_incidentes', {}, ctx));
  assert.equal(tudo.resumo.total, doc.escopos.geral.incidentes.length);
  assert.ok(tudo.incidentes.every((i) => typeof i.horas === 'number'));
  const projeto = doc.escopos.geral.incidentes[0].projeto;
  const so = JSON.parse(await executarFerramenta('listar_incidentes', { projeto }, ctx));
  assert.ok(so.incidentes.length >= 1 && so.incidentes.every((i) => i.projeto === projeto));
  assert.match(await executarFerramenta('listar_incidentes', { projeto: 'nada' }, ctx), /Projeto desconhecido/);
});
