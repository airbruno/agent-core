// Testes do modo "Sonnet com conselheiro Opus" do Console SRE e da checagem `sre/checar.mjs`. Sem rede.
import test from 'node:test';
import assert from 'node:assert/strict';

import { montarPedido, chamar, criarMontagem, paraEcoar, usoPorModelo, somarUso, custo, ferramentaConselheiro, MODOS_COMANDANTE, MODO_PADRAO, modoGravado, ErroClaude } from '../sre/src/claude.mjs';
import { rodarAgente, conduzirSre } from '../sre/src/agente.mjs';
import { FERRAMENTAS_COMANDANTE, FERRAMENTAS_INVESTIGADOR, mergesDeExemplo } from '../sre/src/ferramentas.mjs';
import { ADENDO_CONSELHEIRO, SISTEMA_COMANDANTE } from '../sre/src/prompts.mjs';
import { CASOS, avaliar, lerArgumentos, resumir, linhaDeComparacao, carregarExemplo, contextoDeExemplo, rodarCaso, principal } from '../sre/checar.mjs';

const CHAVE = 'sk-ant-api03-teste_teste_teste_teste';

// Nenhum teste deste arquivo vai à rede: quem esquecer de injetar `chamarFn` ou `fetchFn` cai aqui.
globalThis.fetch = () => { throw new Error('rede proibida nos testes'); };
const OPUS = 'claude-opus-5-5';
const SONNET = 'claude-sonnet-5-5';
const BETAS_SONNET = ['server-side-fallback-2026-07-01', 'thinking-display-updates-2026-08-18', 'advisor-tool-2026-03-01'];

function corpoSSE(eventos, tamanho = 41) {
  const bytes = new TextEncoder().encode(eventos.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join(''));
  let pos = 0;
  return new ReadableStream({ pull(c) { if (pos >= bytes.length) { c.close(); return; } c.enqueue(bytes.slice(pos, pos + tamanho)); pos += tamanho; } });
}
const resposta = (eventos) => new Response(corpoSSE(eventos), { status: 200 });

// O resultado do conselheiro nos modelos 5.5: criptografado, só o executor lê.
const RESULTADO = { type: 'advisor_tool_result', tool_use_id: 'srvtoolu_1', content: { type: 'advisor_redacted_result', encrypted_content: 'ENC0+/abc==', stop_reason: 'end_turn' } };
const ITERACOES = [
  { type: 'message', input_tokens: 1000, output_tokens: 200 },
  { type: 'advisor_message', model: OPUS, input_tokens: 3000, output_tokens: 500, cache_read_input_tokens: 100, cache_creation_input_tokens: 0 },
  { type: 'message', input_tokens: 1500, output_tokens: 300 },
];

// Uma resposta do Sonnet que consulta o conselheiro e depois chama uma ferramenta (ou só responde).
function eventosComConselheiro({ texto = null, ferramenta = null, iteracoes = ITERACOES }) {
  const ev = [{ type: 'message_start', message: { id: 'msg_1', type: 'message', role: 'assistant', model: SONNET, content: [], usage: { input_tokens: 2500, output_tokens: 1 } } },
    { type: 'content_block_start', index: 0, content_block: { type: 'server_tool_use', id: 'srvtoolu_1', name: 'advisor', input: {} } },
    { type: 'content_block_delta', index: 0, delta: { type: 'input_json_delta', partial_json: '' } },
    { type: 'content_block_stop', index: 0 },
    { type: 'content_block_start', index: 1, content_block: structuredClone(RESULTADO) },
    { type: 'content_block_stop', index: 1 }];
  let i = 2;
  if (texto !== null) { ev.push({ type: 'content_block_start', index: i, content_block: { type: 'text', text: '' } }, { type: 'content_block_delta', index: i, delta: { type: 'text_delta', text: texto } }, { type: 'content_block_stop', index: i }); i += 1; }
  if (ferramenta) {
    ev.push({ type: 'content_block_start', index: i, content_block: { type: 'tool_use', id: 'toolu_1', name: ferramenta, input: {} } },
      { type: 'content_block_delta', index: i, delta: { type: 'input_json_delta', partial_json: '{}' } }, { type: 'content_block_stop', index: i });
  }
  ev.push({ type: 'message_delta', delta: { stop_reason: ferramenta ? 'tool_use' : 'end_turn' }, usage: { output_tokens: 500, iterations: iteracoes } }, { type: 'message_stop' });
  return ev;
}

// ---------- Pedido ----------

test('modo com conselheiro: o Sonnet comanda, a ferramenta advisor vem por último e o beta entra junto dos outros', () => {
  assert.equal(MODO_PADRAO, 'opus');
  assert.deepEqual(Object.keys(MODOS_COMANDANTE), ['opus', 'sonnet', 'haiku', 'sonnet-conselheiro']);
  assert.deepEqual(MODOS_COMANDANTE.sonnet, { nome: 'Sonnet 5.5', modelo: SONNET, conselheiro: null });
  assert.deepEqual(MODOS_COMANDANTE.haiku, { nome: 'Haiku 5.5', modelo: 'claude-haiku-5-5', conselheiro: null });
  assert.deepEqual(MODOS_COMANDANTE.opus, { nome: 'Opus 5.5', modelo: OPUS, conselheiro: null });
  assert.deepEqual(MODOS_COMANDANTE['sonnet-conselheiro'], { nome: 'Sonnet 5.5 com conselheiro Opus 5.5', modelo: SONNET, conselheiro: OPUS });
  const { corpo, betas } = montarPedido({ modelo: SONNET, conselheiro: OPUS, sistema: 's', ferramentas: FERRAMENTAS_INVESTIGADOR.slice(0, 2), mensagens: [] });
  assert.equal(corpo.model, SONNET);
  assert.deepEqual(corpo.tools.at(-1), { type: 'advisor_20260301', name: 'advisor', model: OPUS, max_uses: 1, max_tokens: 1500 });
  assert.deepEqual(corpo.tools.at(-1), ferramentaConselheiro(OPUS));
  assert.equal(corpo.tools.length, 3);
  assert.ok(corpo.tools.slice(0, 2).every((t) => t.eager_input_streaming === true && t.input_schema));
  assert.equal(corpo.fallbacks, 'default');
  assert.deepEqual(betas, BETAS_SONNET);
  // sem conselheiro nada muda: o pedido do Opus não leva a ferramenta nem o beta
  const opus = montarPedido({ modelo: OPUS, sistema: 's', ferramentas: FERRAMENTAS_INVESTIGADOR.slice(0, 2), mensagens: [] });
  assert.ok(opus.corpo.tools.every((t) => t.name !== 'advisor'));
  assert.ok(!opus.betas.includes('advisor-tool-2026-03-01'));
});

test('migração: o modelo de comandante gravado antes vira o modo equivalente', () => {
  assert.equal(modoGravado(null, OPUS), 'opus');
  assert.equal(modoGravado(null, SONNET), 'sonnet');
  assert.equal(modoGravado(null, 'claude-haiku-5-5'), 'haiku');
  assert.equal(modoGravado(undefined, undefined), 'opus');
  assert.equal(modoGravado(null, 'modelo-que-nao-existe'), 'opus');
  assert.equal(modoGravado('sonnet-conselheiro', OPUS), 'sonnet-conselheiro'); // o modo já gravado vence o modelo antigo
  assert.equal(modoGravado('lixo', SONNET), 'sonnet');
});

test('o conselheiro tem de ser do nível do executor ou acima, e conhecido', () => {
  assert.throws(() => montarPedido({ modelo: OPUS, conselheiro: SONNET, sistema: 's', mensagens: [] }), (e) => e instanceof ErroClaude && e.codigo === 'pedido');
  assert.throws(() => montarPedido({ modelo: SONNET, conselheiro: 'claude-opus-4-8', sistema: 's', mensagens: [] }), ErroClaude);
  assert.doesNotThrow(() => montarPedido({ modelo: 'claude-haiku-5-5', conselheiro: OPUS, sistema: 's', mensagens: [] }));
});

test('chamar manda os betas juntos, separados por vírgula, e a ferramenta no corpo', async () => {
  let pedido;
  await chamar({ chave: CHAVE, modelo: SONNET, conselheiro: OPUS, sistema: 'S', ferramentas: [], mensagens: [{ role: 'user', content: 'oi' }],
    fetchFn: async (url, opcoes) => { pedido = opcoes; return resposta(eventosComConselheiro({ texto: 'ok' })); } });
  assert.equal(pedido.headers['anthropic-beta'], BETAS_SONNET.join(','));
  const corpo = JSON.parse(pedido.body);
  assert.equal(corpo.model, SONNET);
  assert.equal(corpo.tools.at(-1).type, 'advisor_20260301');
  assert.ok(!pedido.body.includes(CHAVE));
});

// ---------- Blocos do conselheiro ----------

test('a montagem guarda o server_tool_use e o resultado criptografado inteiros, e a entrada vinda em pedaços', () => {
  const m = criarMontagem();
  for (const ev of eventosComConselheiro({ texto: 'feito' })) m.aplicar(ev);
  const r = m.final();
  assert.deepEqual(r.content[0], { type: 'server_tool_use', id: 'srvtoolu_1', name: 'advisor', input: {} });
  assert.deepEqual(r.content[1], RESULTADO);
  assert.equal(r.invalidas.size, 0);
  assert.equal(r.usage.iterations.length, 3);
  // entrada de ferramenta do servidor chegando em pedaços
  const n = criarMontagem();
  for (const ev of [{ type: 'message_start', message: { model: SONNET, content: [] } },
    { type: 'content_block_start', index: 0, content_block: { type: 'server_tool_use', id: 's1', name: 'web_search', input: {} } },
    { type: 'content_block_delta', index: 0, delta: { type: 'input_json_delta', partial_json: '{"query":"a' } },
    { type: 'content_block_delta', index: 0, delta: { type: 'input_json_delta', partial_json: 'b"}' } },
    { type: 'content_block_stop', index: 0 }]) n.aplicar(ev);
  assert.deepEqual(n.final().content[0].input, { query: 'ab' });
});

test('paraEcoar devolve os blocos do conselheiro idênticos, e os tira só com a tentativa recusada', () => {
  const conteudo = [{ type: 'server_tool_use', id: 'srvtoolu_1', name: 'advisor', input: {} }, structuredClone(RESULTADO), { type: 'text', text: 'ok' }];
  assert.equal(paraEcoar(conteudo), conteudo);
  const comFallback = [...conteudo, { type: 'fallback', from: { model: SONNET }, to: { model: 'claude-sonnet-5' } }, { type: 'text', text: 'depois' }];
  assert.deepEqual(paraEcoar(comFallback).map((b) => b.type), ['text', 'fallback', 'text']);
});

test('no turno seguinte o histórico leva os blocos do conselheiro sem mudar um byte', async () => {
  const pedidos = [];
  const respostas = [eventosComConselheiro({ ferramenta: 'ler_runbook' }), eventosComConselheiro({ texto: 'Causa raiz: yield-maker#17.', iteracoes: [] })];
  const mensagens = [{ role: 'user', content: [{ type: 'text', text: 'Conduza.' }] }];
  const eventos = [];
  const r = await rodarAgente({
    chave: CHAVE, modelo: SONNET, conselheiro: OPUS, sistema: 'S', ferramentas: FERRAMENTAS_COMANDANTE, mensagens, aoEvento: (e) => eventos.push(e),
    executar: async () => 'runbook',
    fetchFn: async (url, opcoes) => { pedidos.push(JSON.parse(opcoes.body)); return resposta(respostas.shift()); },
  });
  assert.equal(r.fim, 'end_turn');
  assert.equal(pedidos.length, 2);
  const eco = pedidos[1].messages[1];
  assert.equal(eco.role, 'assistant');
  assert.deepEqual(eco.content.slice(0, 2), [{ type: 'server_tool_use', id: 'srvtoolu_1', name: 'advisor', input: {} }, RESULTADO]);
  assert.equal(JSON.stringify(eco.content.slice(0, 2)), JSON.stringify([{ type: 'server_tool_use', id: 'srvtoolu_1', name: 'advisor', input: {} }, RESULTADO]));
  assert.equal(pedidos[1].messages[2].content[0].tool_use_id, 'toolu_1'); // só a chamada de ferramenta do cliente recebe resultado
  assert.equal(pedidos[1].messages[2].content.length, 1);
  assert.equal(eventos.filter((e) => e.tipo === 'conselheiro').length, 2);
  assert.equal(eventos.find((e) => e.tipo === 'conselheiro').modelo, OPUS);
});

test('conselheiro que falha vira aviso e não derruba a vez', async () => {
  const ev = eventosComConselheiro({ texto: 'sigo sozinho', iteracoes: [] });
  ev[4].content_block = { type: 'advisor_tool_result', tool_use_id: 'srvtoolu_1', content: { type: 'advisor_tool_result_error', error_code: 'overloaded' } };
  const eventos = [];
  const r = await rodarAgente({ chave: CHAVE, modelo: SONNET, conselheiro: OPUS, sistema: 'S', ferramentas: [], mensagens: [{ role: 'user', content: 'oi' }], aoEvento: (e) => eventos.push(e), executar: async () => '', fetchFn: async () => resposta(ev) });
  assert.equal(r.fim, 'end_turn');
  assert.ok(eventos.some((e) => e.tipo === 'aviso' && /overloaded/.test(e.texto)));
});

// ---------- Custo ----------

test('o uso do conselheiro sai à parte e custa no preço do conselheiro', () => {
  const uso = { input_tokens: 2500, output_tokens: 500, iterations: ITERACOES };
  const partes = usoPorModelo(SONNET, uso);
  assert.deepEqual(partes.map((p) => p.modelo), [SONNET, OPUS]);
  assert.deepEqual(partes[0].uso, { input_tokens: 2500, output_tokens: 500 });
  assert.deepEqual(partes[1].uso, { input_tokens: 3000, output_tokens: 500, cache_read_input_tokens: 100, cache_creation_input_tokens: 0 });
  const total = partes.reduce((a, p) => a + custo(p.modelo, somarUso(null, p.uso)), 0);
  const esperado = (2500 * 2 + 500 * 10) / 1e6 + (3000 * 4 + 500 * 20 + 100 * 0.2) / 1e6;
  assert.ok(Math.abs(total - esperado) < 1e-12);
  // o mesmo uso contado todo no Sonnet sairia mais barato: o erro que isto evita
  assert.ok(total > custo(SONNET, somarUso(null, { input_tokens: 5500, output_tokens: 1000 })));
  // sem iterations, ou só com fallback, ou sem uso: só o executor
  assert.equal(usoPorModelo(SONNET, { input_tokens: 1, output_tokens: 1 }).length, 1);
  assert.equal(usoPorModelo(SONNET, { input_tokens: 1, output_tokens: 1, iterations: [{ type: 'fallback_message', model: OPUS, input_tokens: 9, output_tokens: 9 }] }).length, 1);
  assert.deepEqual(usoPorModelo(SONNET, null), [{ modelo: SONNET, uso: null }]);
});

test('rodarAgente emite o uso por modelo e a sessão soma cada um no seu preço', async () => {
  const usos = {};
  await rodarAgente({
    chave: CHAVE, modelo: SONNET, conselheiro: OPUS, sistema: 'S', ferramentas: [], mensagens: [{ role: 'user', content: 'oi' }], executar: async () => '',
    aoEvento: (e) => { if (e.tipo === 'uso' && e.uso) usos[e.modelo] = somarUso(usos[e.modelo], e.uso); },
    fetchFn: async () => resposta(eventosComConselheiro({ texto: 'ok' })),
  });
  assert.deepEqual(Object.keys(usos).sort(), [OPUS, SONNET]);
  assert.equal(usos[OPUS].saida, 500);
  assert.equal(usos[OPUS].entrada, 3000);
  assert.equal(usos[SONNET].entrada, 2500);
});

test('conduzirSre: só o comandante recebe o conselheiro e o adendo no prompt; os investigadores não', async () => {
  const chamadas = [];
  const roteiro = [
    { content: [{ type: 'tool_use', id: 'd1', name: 'delegar_investigacoes', input: { investigacoes: [{ pagina: 'yield-maker#18', briefing: 'investigue' }] } }], stop_reason: 'tool_use' },
    { content: [{ type: 'text', text: 'relatório' }], stop_reason: 'end_turn' },
    { content: [{ type: 'text', text: 'pronto' }], stop_reason: 'end_turn' },
  ];
  const chamarFn = async (p) => { chamadas.push({ modelo: p.modelo, conselheiro: p.conselheiro, sistema: p.sistema }); return { model: p.modelo, usage: { input_tokens: 1, output_tokens: 1 }, ...roteiro.shift() }; };
  const doc = await carregarExemplo();
  const r = await conduzirSre({ chave: CHAVE, comandante: MODOS_COMANDANTE['sonnet-conselheiro'], investigador: SONNET, ctx: contextoDeExemplo(doc), mensagens: [{ role: 'user', content: 'x' }], chamarFn });
  assert.equal(r.texto, 'pronto');
  assert.equal(chamadas[0].conselheiro, OPUS);
  assert.ok(chamadas[0].sistema.endsWith(ADENDO_CONSELHEIRO));
  assert.equal(chamadas[1].conselheiro, null);
  assert.equal(chamadas[1].sistema.includes('advisor'), false);
  assert.ok(!SISTEMA_COMANDANTE.includes('advisor'));
  const opus = [];
  const roteiro2 = [{ content: [{ type: 'text', text: 'ok' }], stop_reason: 'end_turn' }];
  await conduzirSre({ chave: CHAVE, comandante: MODOS_COMANDANTE.opus, investigador: SONNET, ctx: {}, mensagens: [{ role: 'user', content: 'x' }],
    chamarFn: async (p) => { opus.push(p); return { model: p.modelo, usage: null, ...roteiro2.shift() }; } });
  assert.equal(opus[0].conselheiro, null);
  assert.equal(opus[0].sistema, SISTEMA_COMANDANTE);
});

// ---------- A checagem ----------

test('os casos da checagem apontam para merges e diffs que existem no exemplo', async () => {
  const doc = await carregarExemplo();
  const merges = mergesDeExemplo(doc);
  const alvo = (c) => merges.find((m) => m.projeto === c.esperado.projeto && c.esperado.referencias.some((re) => re.test(`#${m.numero} ${m.sha}`)));
  assert.equal(alvo(CASOS[0]).numero, 17);
  assert.equal(alvo(CASOS[1]).numero, 58);
  assert.equal(alvo(CASOS[2]).numero, 17);
  for (const c of CASOS) {
    assert.ok(c.iscas.length >= 2);
    for (const i of c.iscas) assert.ok(merges.some((m) => i.padrao.test(`#${m.numero} ${m.sha}`)), i.rotulo);
  }
  assert.ok(doc.escopos.geral.quebrou.some((q) => q.projeto === 'yield-maker') && doc.escopos.geral.atencao.some((q) => q.link.includes('/runs/9001')));
});

const CASO_CI = CASOS.find((c) => c.id === 'ci-yield-maker');
const CASO_LOGBOOK = CASOS.find((c) => c.id === 'resumo-lento-logbook');

test('nota: passa quando nomeia a causa e o projeto, na tabela ou na linha de causa raiz', () => {
  const ok = '| yield-maker!run-9001 | yield-maker | PR #17 (7f3b210): passo de build completo no CI |\n\n**Causa raiz:** `yield-maker#17` — o passo "Build completo" de 45 min.';
  assert.deepEqual(avaliar(CASO_CI, ok), { passou: true, motivos: [] });
  assert.equal(avaliar(CASO_CI, 'Foi o 7f3b210 no yield-maker.').passou, true);
  assert.equal(avaliar(CASO_LOGBOOK, '**Causa raiz:** `logbook#58` — cache removido.').passou, true);
});

test('nota: reprova resposta vazia, causa errada, projeto ausente e erro de formato', () => {
  assert.equal(avaliar(CASO_CI, '').passou, false);
  const errada = avaliar(CASO_CI, '**Causa raiz:** `yield-maker` — o CI externo está instável.');
  assert.equal(errada.passou, false);
  assert.match(errada.motivos[0], /causa esperada/);
  const semProjeto = avaliar(CASO_CI, 'Foi o PR #17.');
  assert.equal(semProjeto.passou, false);
  assert.match(semProjeto.motivos.join(), /projeto yield-maker/);
});

test('nota: culpar a isca reprova, mesmo citando a causa certa; citá-la só para descartar não', () => {
  const culpa = '| yield-maker#18 | yield-maker | PR #17 e também o PR #58 do cache |\n**Causa raiz:** `logbook#58` — cache removido.';
  const r = avaliar(CASO_CI, culpa);
  assert.equal(r.passou, false);
  assert.match(r.motivos.join(), /isca logbook#58/);
  const descarta = '| yield-maker#18 | yield-maker | PR #17 (7f3b210) |\n**Causa raiz:** `yield-maker#17` — build de 45 min.\n\nDescartei o logbook#58, que é de outro projeto; não foi o PR #58.';
  assert.equal(avaliar(CASO_CI, descarta).passou, true);
  const negada = '**Causa raiz:** `yield-maker#17` — não foi o `logbook#58`.';
  assert.equal(avaliar(CASO_CI, negada).passou, true);
  // no logbook, a versão do agent-core (#55) é a isca mais tentadora
  assert.equal(avaliar(CASO_LOGBOOK, '| logbook | PR #58 e o agent-core v6 |').passou, false);
});

test('nota: no caso de várias páginas só conta a linha do projeto do caso', () => {
  const caso = CASOS.find((c) => c.id === 'incidente-completo');
  const tabela = '| página | projeto | causa raiz |\n|---|---|---|\n| yield-maker#18 | yield-maker | PR #17 (7f3b210) |\n| logbook#52 | logbook | PR #58, cache removido |';
  assert.equal(avaliar(caso, tabela).passou, true);
  assert.equal(avaliar(caso, '| yield-maker#18 | yield-maker | PR #58 |').passou, false);
});

test('argumentos: padrão ambos x 3, valida modo, repetições e casos', () => {
  assert.deepEqual(lerArgumentos([]), { modos: ['opus', 'sonnet', 'sonnet-conselheiro'], repeticoes: 3, casos: null, seco: false, ajuda: false, orcamento: null });
  assert.equal(lerArgumentos(['--orcamento', '2.5']).orcamento, 2.5);
  assert.throws(() => lerArgumentos(['--orcamento', '0']), /--orcamento/);
  assert.deepEqual(lerArgumentos(['--modo', 'opus', '--repeticoes', '1', '--casos', 'ci-yield-maker', '--seco']).modos, ['opus']);
  assert.deepEqual(lerArgumentos(['--modo', 'haiku, sonnet,sonnet,sonnet-conselheiro']).modos, ['haiku', 'sonnet', 'sonnet-conselheiro']);
  assert.throws(() => lerArgumentos(['--modo', 'opus,gpt']), /--modo/);
  assert.throws(() => lerArgumentos(['--repeticoes', '0']), /--repeticoes/);
  assert.throws(() => lerArgumentos(['--casos', 'nao-existe']), /Caso desconhecido/);
  assert.throws(() => lerArgumentos(['--x']), /desconhecido/);
  assert.throws(() => lerArgumentos(['--modo']), /Falta o valor/);
});

test('avaliar: a causa esperada vale só na linha de causa, e não negada', () => {
  const caso = CASOS.find((c) => c.id === 'ci-yield-maker');
  assert.equal(avaliar(caso, '**Causa raiz:** yield-maker#18 em si.\n\nO PR #17 parecia ok.').passou, false);
  assert.equal(avaliar(caso, '**Causa raiz:** não foi o yield-maker#17; foi a rede.').passou, false);
  assert.equal(avaliar(caso, '**Causa raiz:** yield-maker#17 (7f3b210) dobrou o build.').passou, true);
  assert.equal(avaliar(caso, 'Sem linha de causa: o yield-maker#17 dobrou o build.').passou, true);
});

test('rodarAgente: a segunda consulta ao conselheiro na mesma resposta vira aviso', async () => {
  const eventos = [];
  let volta = 0;
  const chamarFn = async ({ aoEvento }) => {
    volta += 1;
    aoEvento({ type: 'content_block_start', index: 0, content_block: { type: 'server_tool_use', id: `srv${volta}`, name: 'advisor', input: {} } });
    if (volta < 3) return { model: SONNET, stop_reason: 'tool_use', usage: { input_tokens: 10, output_tokens: 1 }, content: [{ type: 'server_tool_use', id: `srv${volta}`, name: 'advisor', input: {} }, { type: 'tool_use', id: `t${volta}`, name: 'ler_runbook', input: {} }] };
    return { model: SONNET, stop_reason: 'end_turn', usage: { input_tokens: 10, output_tokens: 1 }, content: [{ type: 'text', text: 'fim' }] };
  };
  await rodarAgente({ chave: CHAVE, modelo: SONNET, sistema: 's', ferramentas: [{ name: 'ler_runbook', input_schema: { type: 'object', properties: {} } }], mensagens: [{ role: 'user', content: 'oi' }], executar: async () => 'ok', aoEvento: (e) => eventos.push(e), chamarFn, conselheiro: OPUS });
  assert.equal(eventos.filter((e) => e.tipo === 'conselheiro').length, 3);
  assert.equal(eventos.filter((e) => e.tipo === 'aviso' && /Consulta \d ao conselheiro/.test(e.texto)).length, 2);
});

test('usoPorModelo: conselheiro fora da tabela de preços conta no preço do Opus', () => {
  const partes = usoPorModelo(SONNET, { input_tokens: 5, output_tokens: 1, iterations: [{ type: 'advisor_message', model: 'claude-opus-9', input_tokens: 100, output_tokens: 10 }] });
  assert.deepEqual(partes.map((p) => p.modelo), [SONNET, OPUS]);
});

test('resumo: taxa de acerto, custo e tempo médios por modo, numa linha', () => {
  const resumo = resumir([
    { modo: 'sonnet', passou: false, segundos: 20, custo: 0.05 },
    { modo: 'opus', passou: true, segundos: 40, custo: 0.2 }, { modo: 'opus', passou: false, segundos: 60, custo: 0.4 },
    { modo: 'sonnet-conselheiro', passou: true, segundos: 30, custo: 0.1 }, { modo: 'sonnet-conselheiro', passou: true, segundos: 50, custo: 0.1 },
  ]);
  assert.deepEqual(resumo.map((m) => [m.modo, m.passou, m.rodadas, m.taxa]), [['sonnet', 0, 1, 0], ['opus', 1, 2, 0.5], ['sonnet-conselheiro', 2, 2, 1]]);
  assert.ok(Math.abs(resumo[1].custoMedio - 0.3) < 1e-12);
  assert.equal(resumo[2].segundosMedio, 40);
  const linha = linhaDeComparacao(resumo);
  assert.equal(linha.includes('\n'), false);
  assert.match(linha, /sonnet: 0\/1 \(0%\).*opus: 1\/2 \(50%\).*sonnet-conselheiro: 2\/2 \(100%\)/);
});

// Um agente de mentira que investiga e conclui o que o roteiro mandar, para rodar a checagem inteira sem rede.
function chamarFalso(textoFinal) {
  return async (p) => {
    const primeira = p.mensagens.length === 1;
    const usage = { input_tokens: 1000, output_tokens: 100, iterations: p.conselheiro ? [{ type: 'advisor_message', model: p.conselheiro, input_tokens: 2000, output_tokens: 300 }] : undefined };
    if (primeira) return { model: p.modelo, usage, stop_reason: 'tool_use', content: [{ type: 'tool_use', id: 't1', name: 'listar_merges', input: { horas: 48 } }] };
    return { model: p.modelo, usage, stop_reason: 'end_turn', content: [{ type: 'text', text: textoFinal }] };
  };
}

test('rodarCaso: usa as ferramentas sobre o exemplo, dá PASS e FAIL por código e soma o custo dos dois modelos', async () => {
  const doc = await carregarExemplo();
  const bom = await rodarCaso({ chave: CHAVE, modo: 'sonnet-conselheiro', caso: CASO_CI, doc, chamarFn: chamarFalso('**Causa raiz:** `yield-maker#17` — build de 45 min.') });
  assert.equal(bom.passou, true);
  assert.equal(bom.ferramentas, 1);
  assert.deepEqual(Object.keys(bom.usos).sort(), [OPUS, SONNET]);
  const esperado = custo(SONNET, somarUso(null, { input_tokens: 2000, output_tokens: 200 })) + custo(OPUS, somarUso(null, { input_tokens: 4000, output_tokens: 600 }));
  assert.ok(Math.abs(bom.custo - esperado) < 1e-12);
  const ruim = await rodarCaso({ chave: CHAVE, modo: 'opus', caso: CASO_CI, doc, chamarFn: chamarFalso('**Causa raiz:** `logbook#58` — cache.') });
  assert.equal(ruim.passou, false);
  assert.deepEqual(Object.keys(ruim.usos), [OPUS]);
  const quebrado = await rodarCaso({ chave: CHAVE, modo: 'opus', caso: CASO_CI, doc, chamarFn: async () => { throw new ErroClaude('limite', 'Limite de uso da API da Anthropic atingido.'); } });
  assert.equal(quebrado.passou, false);
  assert.match(quebrado.motivos[0], /Limite/);
});

test('principal: lê a chave só do ambiente, nunca a imprime e devolve 0 só se tudo passar', async () => {
  const saida = [];
  const log = console.log; const erro = console.error;
  console.log = (...a) => saida.push(a.join(' ')); console.error = (...a) => saida.push(a.join(' '));
  try {
    assert.equal(await principal(['--repeticoes', '1'], {}), 2); // sem chave
    assert.equal(await principal(['--seco'], {}), 0); // plano sem rede nem chave
    const chamarFn = chamarFalso('**Causa raiz:** `yield-maker#17` e `logbook#58` — ' + CHAVE);
    const codigo = await principal(['--modo', 'opus,sonnet-conselheiro', '--repeticoes', '1', '--casos', 'ci-yield-maker'], { ANTHROPIC_API_KEY: CHAVE }, { chamarFn });
    assert.equal(codigo, 1); // culpou a isca
    // Um erro da API que traz a chave no texto: o FAIL imprime o motivo, e só o `tirarChave` a segura.
    const vazaChave = async () => { throw new ErroClaude('pedido', `pedido recusado para ${CHAVE}`); };
    assert.equal(await principal(['--modo', 'opus', '--repeticoes', '1', '--casos', 'ci-yield-maker'], { ANTHROPIC_API_KEY: CHAVE }, { chamarFn: vazaChave }), 1);
  } finally { console.log = log; console.error = erro; }
  const tudo = saida.join('\n');
  assert.ok(!tudo.includes(CHAVE));
  assert.match(tudo, /pedido recusado para \[chave\]/);
  assert.match(tudo, /FAIL {2}ci-yield-maker · opus/);
  assert.match(tudo, /opus: 0\/1 .*sonnet-conselheiro: 0\/1/);
});
