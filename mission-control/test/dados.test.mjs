import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { GRUPOS, validar, montarEscopo, listarEscopos, formatarValor, formatarIdade, calcularTendencia, lerExemplo } from '../src/dados.mjs';

const caminhoExemplo = fileURLToPath(new URL('../exemplo/metricas.json', import.meta.url));
const exemplo = () => JSON.parse(readFileSync(caminhoExemplo, 'utf8'));

const resposta = (status, corpo, cabecalhos = {}) => ({
  ok: status >= 200 && status < 300,
  status,
  headers: { get: (k) => cabecalhos[k.toLowerCase()] ?? null },
  json: async () => (typeof corpo === 'string' ? JSON.parse(corpo) : corpo),
});

test('o exemplo segue o esquema', () => {
  assert.deepEqual(validar(exemplo()), []);
});

test('o exemplo traz todas as métricas do catálogo em cada escopo', () => {
  const doc = exemplo();
  for (const [id, e] of Object.entries(doc.escopos)) {
    for (const g of GRUPOS) {
      const ids = e.metricas[g.id].map((m) => m.id);
      assert.deepEqual(ids, g.metricas.map((m) => m.id), `${id}.${g.id}`);
    }
  }
});

test('esquema com outra versão é recusado', () => {
  const doc = exemplo();
  doc.esquema = 1;
  assert.match(validar(doc)[0], /Versão do esquema não suportada/);
});

test('escopo de projeto faltando é erro', () => {
  const doc = exemplo();
  delete doc.escopos.logbook;
  assert.ok(validar(doc).some((e) => e.includes('escopos.logbook ausente')));
});

test('motivo fora da lista fechada é erro', () => {
  const doc = exemplo();
  doc.escopos.geral.quebrou.find((q) => q.tipo === 'tarefa-bloqueada').motivo = 7;
  assert.ok(validar(doc).some((e) => e.includes('motivo fora da lista fechada')));
});

test('estado de agente desconhecido é erro', () => {
  const doc = exemplo();
  doc.escopos.geral.agentes[0].estado = 'dormindo';
  assert.ok(validar(doc).some((e) => e.includes('estado desconhecido (dormindo)')));
});

test('não JSON objeto é erro', () => {
  assert.deepEqual(validar([]), ['O arquivo não é um objeto JSON.']);
});

test('listarEscopos começa por Geral e segue a ordem de projetos', () => {
  assert.deepEqual(listarEscopos(exemplo()).map((e) => e.id), ['geral', 'logbook', 'pronto-pra-linha', 'yield-maker']);
});

test('montarEscopo: geral, sem dados e detalhe por motivo', () => {
  const v = montarEscopo(exemplo(), 'pronto-pra-linha');
  assert.equal(v.nome, 'pronto-pra-linha');
  assert.equal(v.exemplo, true);
  const ciclo = v.grupos[0].cartoes.find((c) => c.id === 'ciclo-feature');
  assert.equal(ciclo.valor, 'sem dados');
  assert.equal(ciclo.semDados, true);
  const bloq = v.grupos.flatMap((g) => g.cartoes).find((c) => c.id === 'tarefas-bloqueadas');
  assert.deepEqual(bloq.detalhe, [{ rotulo: 'Requisito ambíguo', valor: '1' }]);
  assert.equal(v.quebrou[0].detalhe.startsWith('Motivo: requisito ambíguo'), true);
});

test('montarEscopo: métrica ausente vira sem dados; id desconhecido é ignorado', () => {
  const doc = exemplo();
  doc.escopos.geral.metricas.vazao = [{ id: 'inventada', valor: 3 }];
  const v = montarEscopo(doc, 'geral');
  assert.deepEqual(v.grupos[0].cartoes.map((c) => c.valor), ['sem dados', 'sem dados', 'sem dados', 'sem dados']);
});

test('montarEscopo: escopo inexistente cai no geral', () => {
  assert.equal(montarEscopo(exemplo(), 'nao-existe').id, 'geral');
});

test('montarEscopo: progresso, estado e rodada', () => {
  const v = montarEscopo(exemplo(), 'geral');
  const f = v.features.find((x) => x.issue === '#15');
  assert.equal(f.pct, 100);
  assert.equal(f.tom, 'erro');
  assert.equal(f.estado, 'Prova da feature falhou: Tentativa 1 de 2');
  assert.equal(v.prs.find((p) => p.numero === '#24').estado, 'Aprovado · Rodada 2 de 3');
  assert.equal(v.agentes.find((a) => a.projeto === 'Todos os projetos').nome, 'Mantenedor diário');
});

test('formatarValor', () => {
  assert.equal(formatarValor('horas', 3.1667), '3 h 10');
  assert.equal(formatarValor('horas', 0.5), '30 min');
  assert.equal(formatarValor('dias', 36), '1,5 dia');
  assert.equal(formatarValor('dias', 50.4), '2,1 dias');
  assert.equal(formatarValor('fracao', 0.615), '62%');
  assert.equal(formatarValor('decimal', 1.25), '1,3');
  assert.equal(formatarValor('inteiro', null), 'sem dados');
});

test('lerExemplo: JSON inválido e esquema inválido', async () => {
  const quebrado = { ok: true, status: 200, json: async () => { throw new SyntaxError('x'); } };
  assert.equal((await lerExemplo('x', async () => quebrado)).erro, 'formato');
  assert.equal((await lerExemplo('x', async () => resposta(200, { esquema: 9 }))).erro, 'esquema');
});

test('chaves do protótipo não passam: escopo, estado e motivo', () => {
  const doc = exemplo();
  assert.equal(montarEscopo(doc, 'constructor').id, 'geral');
  assert.equal(montarEscopo(doc, '__proto__').id, 'geral');
  const x = exemplo();
  x.escopos.geral.agentes[0].estado = 'constructor';
  x.escopos.geral.quebrou.find((q) => q.tipo === 'tarefa-bloqueada').motivo = 'toString';
  const erros = validar(x);
  assert.ok(erros.some((e) => e.includes('estado desconhecido (constructor)')));
  assert.ok(erros.some((e) => e.includes('motivo fora da lista fechada')));
});

test('id de projeto fora do kebab-case é erro', () => {
  const doc = exemplo();
  doc.projetos[0].id = 'Constructor';
  assert.ok(validar(doc).some((e) => e.includes('kebab-case')));
});

test('ação retomar-feature da vigia é aceita', () => {
  const doc = exemplo();
  doc.escopos.geral.suaVez.push({ projeto: 'logbook', acao: 'retomar-feature', titulo: 'Retomar a feature #52', detalhe: 'Parada há 13 h', link: 'https://github.com/x/y/issues/52' });
  assert.deepEqual(validar(doc), []);
});

test('formatarIdade', () => {
  const agora = '2026-12-04T12:00:00Z';
  assert.equal(formatarIdade(agora, '2026-12-04T11:59:40Z'), 'agora');
  assert.equal(formatarIdade(agora, '2026-12-04T11:30:00Z'), 'há 30 min');
  assert.equal(formatarIdade(agora, '2026-12-04T09:00:00Z'), 'há 3 h');
  assert.equal(formatarIdade(agora, '2026-12-01T12:00:00Z'), 'há 3 dias');
  assert.equal(formatarIdade(agora, 'lixo'), '');
});

test('calcularTendencia: direção, cor pelo que é melhor e casos sem base', () => {
  assert.deepEqual(calcularTendencia(8, 10, 'menor'), { texto: '▼ 20% vs semana anterior', tom: 'ok' });
  assert.deepEqual(calcularTendencia(12, 10, 'menor'), { texto: '▲ 20% vs semana anterior', tom: 'erro' });
  assert.equal(calcularTendencia(12, 10, 'maior').tom, 'ok');
  assert.equal(calcularTendencia(12, 10, null).tom, 'neutro');
  assert.equal(calcularTendencia(10.2, 10, 'menor').tom, 'neutro'); // menos de 5%: estável
  assert.equal(calcularTendencia(3, 0, 'menor').tom, 'erro');
  assert.equal(calcularTendencia(0, 0, 'menor').texto, 'igual à semana anterior');
  assert.equal(calcularTendencia(null, 5, 'menor'), null);
  assert.equal(calcularTendencia(5, undefined, 'menor'), null);
});

test('montarEscopo: p90, tendência, série e idade da fila', () => {
  const v = montarEscopo(exemplo(), 'geral');
  const cartao = (id) => v.grupos.flatMap((g) => g.cartoes).find((c) => c.id === id);
  assert.match(cartao('espera-pelo-dono').p90, /^p90 /);
  assert.ok(cartao('espera-pelo-dono').tendencia);
  assert.equal(cartao('espera-pelo-dono').serie.length, 7);
  assert.equal(cartao('autonomia').tendencia, null); // métrica de estado: sem comparação
  assert.deepEqual(cartao('autonomia').serie, []);
  assert.ok(v.suaVez.every((i) => /^(agora|há )/.test(i.idade)));
  assert.ok(cartao('fila-sua-vez').detalhe.every((d) => /^[A-ZÀ-Ú]/.test(d.rotulo))); // ação em palavras, não o código
});

test('série e p90 inválidos são recusados', () => {
  const doc = exemplo();
  const m = doc.escopos.geral.metricas.vazao[2];
  m.serie = [1, 'x'];
  m.p90 = 'alto';
  const erros = validar(doc);
  assert.ok(erros.some((e) => e.includes('serie inválida')));
  assert.ok(erros.some((e) => e.includes('p90 deve ser número')));
});
