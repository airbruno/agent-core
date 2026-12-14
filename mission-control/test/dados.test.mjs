import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { GRUPOS, RESUMO, validar, montarEscopo, listarEscopos, formatarValor, formatarIdade, calcularTendencia, lerExemplo, lerMetas, metasEmTexto, avaliarMeta, METAS, exportarMarkdown, resumoDoDia, juntarHistorico, serieDoHistorico } from '../src/dados.mjs';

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
  assert.equal(formatarValor('dias', 47.5), '2 dias'); // arredonda antes do singular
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
  m.serieP90 = 'alto';
  m.p90 = 'alto';
  const erros = validar(doc);
  assert.ok(erros.some((e) => e.includes('serie inválida')));
  assert.ok(erros.some((e) => e.includes('serieP90 inválida')));
  assert.ok(erros.some((e) => e.includes('p90 deve ser número')));
});

test('montarEscopo: resumo traz os indicadores principais, com variação curta e valor anterior', () => {
  const v = montarEscopo(exemplo(), 'geral');
  assert.deepEqual(v.resumo.map((c) => c.id), RESUMO.map((r) => r.id));
  assert.deepEqual(v.resumo.map((c) => c.id), ['autonomia', 'espera-pelo-dono', 'ciclo-feature', 'taxa-falha-de-mudanca', 'tempo-de-recuperacao', 'taxa-falha-ci']);
  const espera = v.resumo.find((c) => c.id === 'espera-pelo-dono');
  assert.equal(espera.rotulo, 'Espera por você');
  assert.equal(espera.numero, 7.5);
  assert.equal(espera.anterior, '9 h 45');
  assert.deepEqual(espera.tendencia, { texto: '▼ 23% vs semana anterior', tom: 'ok', curto: '▼ 23%' });
  assert.match(espera.faixa, /mínimo 5 h 10, máximo 9 h 02/);
  const autonomia = v.resumo[0];
  assert.equal(autonomia.fracao, true);
  assert.equal(autonomia.numero, 0.58);
  assert.equal(autonomia.anterior, ''); // métrica de estado: sem semana anterior
  assert.equal(autonomia.faixa, '');
});

test('montarEscopo: variação curta sem percentual (estável, novo, igual)', () => {
  const doc = exemplo();
  const m = (id) => Object.values(doc.escopos.geral.metricas).flat().find((x) => x.id === id);
  m('taxa-falha-ci').anterior = m('taxa-falha-ci').valor;
  m('tempo-de-recuperacao').anterior = 0;
  const v = montarEscopo(doc, 'geral');
  const cartao = (id) => v.resumo.find((c) => c.id === id);
  assert.equal(cartao('taxa-falha-ci').tendencia.curto, 'estável');
  assert.equal(cartao('tempo-de-recuperacao').tendencia.curto, 'novo');
  assert.equal(cartao('tempo-de-recuperacao').tendencia.tom, 'erro');
});

test('montarEscopo: "Sua vez" vem do item mais antigo para o mais novo; sem data fica no fim', () => {
  const doc = exemplo();
  doc.escopos.geral.suaVez.unshift({ projeto: 'logbook', acao: 'fazer-merge', titulo: 'Sem data', detalhe: 'x', link: 'https://github.com/x/y/pull/1' });
  const v = montarEscopo(doc, 'geral');
  assert.deepEqual(v.suaVez.map((i) => i.idade), ['há 26 h', 'há 19 h', 'há 11 h', 'há 7 h', 'há 3 h', '']);
  assert.equal(v.suaVez[0].rotuloAcao, 'Revisar');
  assert.equal(v.suaVez.at(-1).titulo, 'Sem data');
  assert.equal(doc.escopos.geral.suaVez[0].titulo, 'Sem data'); // o documento não é reordenado
});

test('montarEscopo: dependência — esperando você, com fila, idade e features', () => {
  const d = montarEscopo(exemplo(), 'geral').dependencia;
  assert.equal(d.estado, 'esperando');
  assert.equal(d.tom, 'atencao');
  assert.equal(d.titulo, 'Esperando você');
  assert.equal(d.texto, '5 itens esperam por você; o mais antigo, há 26 h.');
  assert.equal(d.fila, 5);
  assert.equal(d.maisAntigo, '26 h');
  assert.deepEqual(d.features, { total: 5, esperando: 2 }); // bloqueada e plano aguardando aprovação
  assert.equal(d.porAcao.reduce((s, a) => s + a.valor, 0), 5);
  assert.ok(d.porAcao.every((a) => /^[A-ZÀ-Ú]/.test(a.rotulo) && Number.isInteger(a.valor)));
});

test('montarEscopo: dependência — fluindo sozinho quando a fila está vazia', () => {
  const doc = exemplo();
  const e = doc.escopos.geral;
  e.suaVez = [];
  e.metricas.dependencia.find((m) => m.id === 'fila-sua-vez').valor = 0;
  e.metricas.dependencia.find((m) => m.id === 'item-mais-antigo').valor = null;
  const d = montarEscopo(doc, 'geral').dependencia;
  assert.equal(d.estado, 'fluindo');
  assert.equal(d.tom, 'ok');
  assert.equal(d.fila, 0);
  assert.equal(d.maisAntigo, '');
  assert.deepEqual(d.porAcao, []);
});

test('montarEscopo: dependência — parado quando toda feature em andamento espera um passo seu', () => {
  const doc = exemplo();
  for (const f of doc.escopos.geral.features) f.estado = 'aguardando-merge';
  const d = montarEscopo(doc, 'geral').dependencia;
  assert.equal(d.estado, 'parado');
  assert.equal(d.tom, 'erro');
  assert.deepEqual(d.features, { total: 6, esperando: 6 });
  assert.match(d.texto, /Toda feature em andamento depende de um passo seu\.$/);
});

test('montarEscopo: dependência — sem a métrica da fila, conta os itens de "Sua vez"', () => {
  const doc = exemplo();
  doc.escopos.geral.metricas.dependencia = [];
  const d = montarEscopo(doc, 'geral').dependencia;
  assert.equal(d.fila, 5);
  assert.equal(d.estado, 'esperando');
  assert.equal(d.texto, '5 itens esperam por você.');
});

test('montarEscopo: no escopo de um projeto, o detalhe por projeto fica de fora', () => {
  const cartao = (v, id) => v.grupos.flatMap((g) => g.cartoes).find((c) => c.id === id);
  assert.equal(cartao(montarEscopo(exemplo(), 'geral'), 'execucoes-por-projeto').detalhe.length, 3);
  assert.deepEqual(cartao(montarEscopo(exemplo(), 'logbook'), 'execucoes-por-projeto').detalhe, []);
  assert.deepEqual(cartao(montarEscopo(exemplo(), 'logbook'), 'execucoes-ci-com-falha').detalhe, []);
});

test('metas: leitura do texto, avaliação e orçamento de erro', () => {
  const { metas, erros } = lerMetas('autonomia = 90%\ntaxa-falha-ci: 0,2; ciclo-feature = 48\nxyz = 1\nci-externo-por-feature = 2');
  assert.equal(metas.autonomia, 0.9);
  assert.equal(metas['taxa-falha-ci'], 0.2);
  assert.equal(metas['ciclo-feature'], 48);
  assert.equal(metas['tempo-de-recuperacao'], METAS['tempo-de-recuperacao']);
  assert.deepEqual(erros, ['xyz = 1', 'ci-externo-por-feature = 2']); // id desconhecido e métrica sem direção
  assert.deepEqual({ ...lerMetas(metasEmTexto(METAS)).metas }, { ...METAS });
  // fração acima de 100% e "%" em horas são erro, não 8000% ou 0,5 hora
  assert.deepEqual(lerMetas('autonomia = 80\nciclo-feature = 50%\nautonomia = 0,8').erros, ['autonomia = 80', 'ciclo-feature = 50%']);
  assert.equal(lerMetas('autonomia = 0,8').metas.autonomia, 0.8);
  const def = (id) => GRUPOS.flatMap((g) => g.metricas).find((m) => m.id === id);
  assert.deepEqual(avaliarMeta(def('taxa-falha-ci'), 0.05, 0.1), { tom: 'ok', texto: 'meta máxima 10%', orcamento: '50% do orçamento de erro usado', dentro: true });
  assert.equal(avaliarMeta(def('taxa-falha-ci'), 0.12, 0.1).tom, 'atencao');
  assert.equal(avaliarMeta(def('taxa-falha-ci'), 0.2, 0.1).tom, 'erro');
  assert.equal(avaliarMeta(def('autonomia'), 0.58, 0.8).orcamento, '210% do orçamento de erro usado');
  assert.equal(avaliarMeta(def('features-paradas'), 1, 0).tom, 'erro');
  assert.equal(avaliarMeta(def('ciclo-feature'), null, 72), null);
});

test('visão: meta, amostra pequena sem cor, itens, funil, comparação e ocultas sem dados', () => {
  const doc = exemplo();
  const v = montarEscopo(doc, 'geral');
  const cartao = (id, w = v) => w.grupos.flatMap((g) => g.cartoes).find((c) => c.id === id);
  assert.equal(cartao('autonomia').meta.tom, 'erro');
  assert.equal(cartao('autonomia').amostra, 'n = 12');
  assert.equal(cartao('prs-com-falha-de-ci').itens.length, 3);
  assert.equal(cartao('skills-criadas'), undefined);
  assert.equal(v.funil.etapas.length, 5);
  assert.equal(v.funil.etapas.filter((e) => e.gargalo).map((e) => e.id).join(), 'etapa-merge');
  assert.deepEqual(v.comparacao.linhas.map((l) => l.versao), ['v6', 'v6', 'v5']);
  assert.equal(montarEscopo(doc, 'logbook').comparacao, null);
  assert.equal(v.incidentes[0].duracao, '7 h 00');
  assert.equal(v.batimentos[0].nome, 'Orquestrador');
  // amostra abaixo de 5: a variação perde a cor
  doc.escopos.geral.metricas.confiabilidade.find((m) => m.id === 'taxa-falha-de-mudanca').n = 3;
  const pequena = cartao('taxa-falha-de-mudanca', montarEscopo(doc, 'geral'));
  assert.equal(pequena.amostraPequena, true);
  assert.equal(pequena.tendencia.tom, 'neutro');
  // metas do aparelho valem por cima das padrão
  assert.equal(cartao('autonomia', montarEscopo(doc, 'geral', { metas: lerMetas('autonomia = 50%').metas })).meta.tom, 'ok');
  // janela de 30 dias: o texto fala em período anterior
  assert.equal(calcularTendencia(8, 10, 'menor', 30).texto, '▼ 20% vs período anterior');
});

test('documento antigo, sem os campos novos, continua válido e desenhável', () => {
  const doc = exemplo();
  delete doc.periodo.dias;
  for (const e of Object.values(doc.escopos)) { delete e.incidentes; delete e.atencao; delete e.batimentos; delete e.metricas.funil; }
  assert.deepEqual(validar(doc), []);
  const v = montarEscopo(doc, 'geral');
  assert.equal(v.funil, null);
  assert.deepEqual([v.incidentes, v.atencao, v.batimentos], [[], [], []]);
});

test('exportação em Markdown: seções, tabela de métricas e links só do GitHub', () => {
  const doc = exemplo();
  doc.escopos.geral.quebrou[0].link = 'javascript:alert(1)';
  doc.escopos.geral.quebrou[0].titulo = 'Com | barra';
  const md = exportarMarkdown(doc, 'geral');
  assert.match(md, /^# Mission Control: Todos os projetos/);
  assert.match(md, /## Sua vez\n\n- \[Revisar o PR #46\]\(https:\/\/github\.com\//);
  assert.match(md, /\| Autonomia \| 58% \(n = 12\) \|  \|  \| meta mínima 80%: fora \|/);
  assert.ok(md.includes('- Com \\| barra:'));
  assert.ok(!md.includes('javascript:'));
  // título do GitHub com Markdown não vira link para outro lugar
  doc.escopos.geral.suaVez[0].titulo = 'x](https://evil.example) [y';
  const md2 = exportarMarkdown(doc, 'geral');
  assert.ok(md2.includes('[x\\]\\(https://evil.example\\) \\[y]('));
  assert.ok(!/\]\(https:\/\/evil/.test(md2.replace(/\\\]/g, '')));
});

test('histórico local: um resumo por dia, no máximo 90, e as séries por escopo', () => {
  const doc = exemplo();
  const hoje = resumoDoDia(doc);
  assert.equal(hoje.dia, '2026-12-04');
  assert.deepEqual(hoje.escopos.geral.i, [6, 3, 1, 1, 1]);
  assert.equal(hoje.escopos.geral.m.autonomia, 0.58);
  assert.deepEqual(hoje.versoes, { logbook: 'v6', 'pronto-pra-linha': 'v6', 'yield-maker': 'v5' });
  const ontem = { ...hoje, dia: '2026-12-03', versoes: { ...hoje.versoes, logbook: 'v5' } };
  let h = juntarHistorico([ontem, { lixo: true }, { ...hoje, escopos: {} }], hoje);
  assert.deepEqual(h.map((x) => x.dia), ['2026-12-03', '2026-12-04']);
  assert.deepEqual(h[1], hoje); // o resumo novo do mesmo dia vence
  const s = serieDoHistorico(h, 'logbook');
  assert.deepEqual(s.dias, ['03/12/2026', '04/12/2026']);
  assert.deepEqual(s.trocas, ['', 'v6']);
  assert.equal(s.issues[0].valores.length, 2);
  for (let k = 0; k < 120; k += 1) h = juntarHistorico(h, { ...hoje, dia: `2027-${String(1 + Math.floor(k / 28)).padStart(2, '0')}-${String(1 + (k % 28)).padStart(2, '0')}` });
  assert.equal(h.length, 90);
  // janela de 30 dias: os indicadores não entram no histórico
  doc.periodo.dias = 30;
  const mensal = resumoDoDia(doc);
  assert.deepEqual(mensal.escopos.geral.m, {});
  // ... e uma leitura de 30 dias não apaga os indicadores que a de 7 já gravou no mesmo dia
  const juntos = juntarHistorico([hoje], mensal);
  assert.equal(juntos.length, 1);
  assert.equal(juntos[0].escopos.geral.m.autonomia, 0.58);
  assert.ok(!('parcial' in juntos[0]));
  assert.deepEqual(juntarHistorico([], mensal)[0].escopos.geral.m, {});
});

test('agente próprio do projeto passa na validação e ganha rótulo pelo nome', async () => {
  const { nomeDoAgente } = await import('../src/dados.mjs');
  assert.equal(nomeDoAgente('regulatorio'), 'Regulatório');
  assert.equal(nomeDoAgente('revisor-de-plano'), 'Revisor de plano');
  assert.equal(nomeDoAgente('agente-extra'), 'Agente extra');
});
