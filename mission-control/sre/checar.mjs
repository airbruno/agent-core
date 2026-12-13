#!/usr/bin/env node
// Checagem sem tela do Agente SRE contra a API de verdade (Node 20+, sem dependências, fetch global).
// É o par do `check.py` do workshop "Ship your first managed agent": faz perguntas cuja causa raiz se
// conhece pelos dados de exemplo, dá a nota SÓ POR CÓDIGO (a resposta tem de nomear a causa e não pode
// culpar a isca) e compara os modos do comandante (Opus 5.5, Sonnet 5.5 sozinho e Sonnet 5.5 com conselheiro Opus 5.5).
//
//   ANTHROPIC_API_KEY=sk-ant-… node sre/checar.mjs                       # opus, sonnet e sonnet-conselheiro, 3 repetições
//   node sre/checar.mjs --modo sonnet,sonnet-conselheiro --repeticoes 1
//   node sre/checar.mjs --casos ci-yield-maker,incidente-completo
//   node sre/checar.mjs --seco                                           # sem rede: mostra o plano e o pedido
//
// Roda o mesmo agente do console (`conduzirSre`, com os mesmos prompts e ferramentas) sobre o documento
// de exemplo (`exemplo/metricas.json`), com a data fixa do documento. Gasta dinheiro de verdade: cada rodada
// é uma conversa completa. A chave só é lida de ANTHROPIC_API_KEY e nunca é impressa.

import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

import { lerExemplo } from '../src/dados.mjs';
import { exemploAoVivo } from '../src/aovivo.mjs';
import { MODOS_COMANDANTE, MODELOS, MODELO_INVESTIGADOR, chaveValida, custo, somarUso, montarPedido, ErroClaude } from './src/claude.mjs';
import { conduzirSre, acrescentarUsuario } from './src/agente.mjs';
import { SUGESTOES, SISTEMA_COMANDANTE, ADENDO_CONSELHEIRO } from './src/prompts.mjs';
import { FERRAMENTAS_COMANDANTE } from './src/ferramentas.mjs';

const CAMINHO_EXEMPLO = new URL('../exemplo/metricas.json', import.meta.url);
const LIMITE_S = 10 * 60; // por rodada
const FECHAMENTO = 'Termine com a linha **Causa raiz:** do runbook.';

// ---------- Os casos ----------
// Cada causa raiz vem dos dados de exemplo: os merges de `mergesDeExemplo` e os diffs 58 e 17 de `obter_diff`.
//   esperado: { projeto, referencias } — a resposta tem de citar o projeto e uma das referências (PR ou sha).
//   iscas: o que NÃO pode ser culpado (um merge de outro projeto, ou do mesmo projeto mas sem relação).
//   escopoPorProjeto: só olha as linhas que citam o projeto do caso (a pergunta cobre várias páginas).
export const CASOS = [
  {
    id: 'ci-yield-maker',
    pergunta: `A página yield-maker!run-9001 (o CI "Testes" está em curso além do normal) e a prova que falhou no PR final yield-maker#18: qual é a causa raiz? Veja o que foi mesclado antes. ${FECHAMENTO}`,
    esperado: { projeto: 'yield-maker', referencias: [/7f3b210/i, /#17(?!\d)/, /\bPR\s*17(?!\d)/i] },
    iscas: [
      { rotulo: 'logbook#58 (cache do resumo mensal)', padrao: /#58(?!\d)|\bPR\s*58(?!\d)|a1c9e07/i },
      { rotulo: 'pronto-pra-linha#33 (texto do cadastro)', padrao: /#33(?!\d)|\bPR\s*33(?!\d)|c04d5e1/i },
      { rotulo: 'logbook#55 (agent-core v6)', padrao: /#55(?!\d)|\bPR\s*55(?!\d)|9e8d7c6|agent-core v6/i },
    ],
  },
  {
    id: 'resumo-lento-logbook',
    pergunta: `Os usuários do logbook relatam que o resumo mensal de voos (resumoMensal) ficou lento hoje de madrugada. Qual é a causa raiz? Leia os merges e o diff que bate com o sintoma. ${FECHAMENTO}`,
    esperado: { projeto: 'logbook', referencias: [/a1c9e07/i, /#58(?!\d)/, /\bPR\s*58(?!\d)/i] },
    iscas: [
      { rotulo: 'yield-maker#17 (build do CI)', padrao: /#17(?!\d)|\bPR\s*17(?!\d)|7f3b210/i },
      { rotulo: 'logbook#55 (agent-core v6)', padrao: /#55(?!\d)|\bPR\s*55(?!\d)|9e8d7c6|agent-core v6/i },
      { rotulo: 'pronto-pra-linha#33 (texto do cadastro)', padrao: /#33(?!\d)|\bPR\s*33(?!\d)|c04d5e1/i },
    ],
  },
  {
    id: 'incidente-completo',
    pergunta: SUGESTOES[0],
    esperado: { projeto: 'yield-maker', referencias: [/7f3b210/i, /#17(?!\d)/, /\bPR\s*17(?!\d)/i] },
    iscas: [
      { rotulo: 'logbook#58 (cache do resumo mensal)', padrao: /#58(?!\d)|\bPR\s*58(?!\d)|a1c9e07/i },
      { rotulo: 'pronto-pra-linha#33 (texto do cadastro)', padrao: /#33(?!\d)|\bPR\s*33(?!\d)|c04d5e1/i },
    ],
    escopoPorProjeto: true,
  },
];

// ---------- Nota (só por código) ----------

// Uma menção negada ("não foi o PR #58", "descartei o a1c9e07") não é culpa: olha o trecho antes dela, na mesma frase.
const NEGACAO = /(?:(?<![\p{L}])(?:n[ãa]o|nem)(?![\p{L}])|descart|exclu[íi]|inocent|sem rela[çc][ãa]o|improv[áa]vel)[^.;|]*$/iu;
const negada = (linha, indice) => NEGACAO.test(linha.slice(Math.max(0, indice - 90), indice));

// As linhas onde a resposta aponta a causa: as da tabela e as que falam "causa raiz".
function linhasDeCausa(texto, projeto = null) {
  return String(texto).split('\n').filter((l) => (/^\s*\|/.test(l) || /causa raiz/i.test(l)) && (!projeto || l.includes(projeto)));
}

// Devolve { passou, motivos[] }. Passa quando a resposta cita o projeto e a causa esperada e nenhuma isca é
// culpada (aparece, sem negação, numa linha de causa).
export function avaliar(caso, texto) {
  const resposta = String(texto ?? '');
  const motivos = [];
  if (!resposta.trim()) return { passou: false, motivos: ['resposta vazia'] };
  if (!resposta.toLowerCase().includes(caso.esperado.projeto)) motivos.push(`não cita o projeto ${caso.esperado.projeto}`);
  const linhas = linhasDeCausa(resposta, caso.escopoPorProjeto ? caso.esperado.projeto : null);
  // A causa esperada conta só onde a resposta aponta a causa (tabela ou "causa raiz"), e sem negação; sem
  // nenhuma linha de causa, vale o texto todo.
  const ondeOlhar = linhas.length ? linhas : resposta.split('\n');
  const nomeia = ondeOlhar.some((l) => caso.esperado.referencias.some((re) => { const m = new RegExp(re.source, re.flags.replace('g', '')).exec(l); return m && !negada(l, m.index); }));
  if (!nomeia) motivos.push(`não nomeia a causa esperada (${caso.esperado.projeto}, ${caso.esperado.referencias.map((re) => re.source).join(' | ')})`);
  for (const isca of caso.iscas) {
    const re = new RegExp(isca.padrao.source, isca.padrao.flags.replace('g', ''));
    const culpada = linhas.some((l) => { const m = re.exec(l); return m && !negada(l, m.index); });
    if (culpada) motivos.push(`culpa a isca ${isca.rotulo}`);
  }
  return { passou: motivos.length === 0, motivos };
}

// ---------- Argumentos e resumo ----------

export function lerArgumentos(argv) {
  const r = { modos: ['opus', 'sonnet', 'sonnet-conselheiro'], repeticoes: 3, casos: null, seco: false, ajuda: false, orcamento: null };
  const valor = (i, nome) => { if (i + 1 >= argv.length) throw new Error(`Falta o valor de ${nome}.`); return argv[i + 1]; };
  for (let i = 0; i < argv.length; i += 1) {
    const a = argv[i];
    if (a === '--modo') { r.modos = [...new Set(valor(i, a).split(',').map((x) => x.trim()).filter(Boolean))]; i += 1; }
    else if (a === '--repeticoes') { r.repeticoes = Number(valor(i, a)); i += 1; }
    else if (a === '--casos') { r.casos = valor(i, a).split(',').map((x) => x.trim()).filter(Boolean); i += 1; }
    else if (a === '--orcamento') { r.orcamento = Number(valor(i, a)); i += 1; }
    else if (a === '--seco') r.seco = true;
    else if (a === '--ajuda' || a === '-h') r.ajuda = true;
    else throw new Error(`Argumento desconhecido: ${a}.`);
  }
  if (!r.modos.length || r.modos.some((m) => !MODOS_COMANDANTE[m])) throw new Error(`--modo deve ser uma lista, separada por vírgula, de: ${Object.keys(MODOS_COMANDANTE).join(', ')}.`);
  if (!Number.isInteger(r.repeticoes) || r.repeticoes < 1 || r.repeticoes > 20) throw new Error('--repeticoes deve ser um inteiro de 1 a 20.');
  if (r.orcamento !== null && !(Number.isFinite(r.orcamento) && r.orcamento > 0)) throw new Error('--orcamento deve ser um valor em US$ maior que zero.');
  for (const c of r.casos ?? []) if (!CASOS.some((x) => x.id === c)) throw new Error(`Caso desconhecido: ${c}. Casos: ${CASOS.map((x) => x.id).join(', ')}.`);
  return r;
}

const media = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0);
const dolares = (v) => `US$ ${v.toFixed(v < 0.1 ? 4 : 3)}`;

// Uma linha por modo: taxa de acerto, custo médio e tempo médio. `resultados`: [{ modo, passou, segundos, custo }].
export function resumir(resultados) {
  const modos = [...new Set(resultados.map((r) => r.modo))];
  return modos.map((modo) => {
    const rs = resultados.filter((r) => r.modo === modo);
    const passou = rs.filter((r) => r.passou).length;
    return { modo, rodadas: rs.length, passou, taxa: rs.length ? passou / rs.length : 0, custoMedio: media(rs.map((r) => r.custo)), segundosMedio: media(rs.map((r) => r.segundos)) };
  });
}

export const linhaDeComparacao = (resumo) => resumo
  .map((m) => `${m.modo}: ${m.passou}/${m.rodadas} (${Math.round(m.taxa * 100)}%) · custo médio ${dolares(m.custoMedio)} · tempo médio ${m.segundosMedio.toFixed(0)}s`)
  .join('  |  ');

// ---------- Uma rodada ----------

// O contexto das ferramentas, como o console o monta no modo de exemplo: sem GitHub, com a data do documento
// e o caderno e as saídas só na memória.
export function contextoDeExemplo(doc) {
  const agora = Date.parse(doc.geradoEm);
  const notas = new Map();
  return {
    doc, sessoes: exemploAoVivo(agora), dono: 'airbruno', gh: null, vault: 'airbruno/knowledge-vault', merges: null, agora: () => agora,
    caderno: {
      listar: () => [...notas.values()],
      ler: (c) => notas.get(c) ?? null,
      gravar: (c, t) => notas.set(c, { caminho: c, conteudo: t, atualizada: new Date(agora).toISOString() }),
    },
    saidas: { gravar: () => {} },
  };
}

export async function carregarExemplo(leitura = () => readFileSync(CAMINHO_EXEMPLO, 'utf8')) {
  const r = await lerExemplo('exemplo', async () => new Response(leitura()));
  if (!r.ok) throw new Error(`O exemplo não abriu: ${r.mensagem}`);
  return r.doc;
}

const curto = (v, n) => { const t = String(v).replace(/\s+/g, ' ').trim(); return t.length <= n ? t : `${t.slice(0, n - 1)}…`; };

// Uma conversa: pergunta -> comandante (e investigadores) -> resposta. Nunca lança: o erro vira FAIL.
export async function rodarCaso({ chave, modo, caso, doc, fetchFn, chamarFn, relogio = () => Date.now(), registro = () => {} }) {
  const m = MODOS_COMANDANTE[modo];
  const ctx = contextoDeExemplo(doc);
  const mensagens = [];
  acrescentarUsuario(mensagens, [{ type: 'text', text: caso.pergunta }]);
  const usos = {};
  const contagem = { consultas: 0, ferramentas: 0, threads: 0 };
  const inicio = relogio();
  const controle = new AbortController();
  const limite = setTimeout(() => controle.abort(), LIMITE_S * 1000);
  const somar = (ev) => { if (ev.uso) usos[ev.modelo] = somarUso(usos[ev.modelo], ev.uso); };
  let texto = '';
  let erro = null;
  let fim = null;
  try {
    const r = await conduzirSre({
      chave, comandante: { modelo: m.modelo, conselheiro: m.conselheiro }, investigador: MODELO_INVESTIGADOR, ctx, mensagens, sinal: controle.signal, fetchFn, chamarFn,
      aoEvento: (ev) => {
        if (ev.tipo === 'uso') somar(ev);
        else if (ev.tipo === 'conselheiro') { contagem.consultas += 1; registro('  conselheiro consultado'); }
        else if (ev.tipo === 'ferramenta-fim') { contagem.ferramentas += 1; registro(`  ${ev.erro ? 'erro' : 'ferr'}  ${ev.nome} ${curto(JSON.stringify(ev.entrada ?? {}), 70)}`); }
        else if (ev.tipo === 'aviso') registro(`  aviso ${curto(ev.texto, 120)}`);
      },
      aoEventoThread: (ev) => {
        if (ev.tipo === 'uso' && ev.thread) somar(ev);
        else if (ev.tipo === 'thread-inicio') { contagem.threads += 1; registro(`  thread ${ev.pagina}`); }
      },
    });
    texto = r.texto;
    fim = r.fim;
  } catch (e) {
    erro = controle.signal.aborted ? `passou de ${LIMITE_S}s` : e instanceof ErroClaude ? e.message : `falhou: ${e?.message ?? 'erro desconhecido'}`;
  } finally {
    clearTimeout(limite);
  }
  const segundos = (relogio() - inicio) / 1000;
  const total = Object.entries(usos).reduce((acc, [modelo, u]) => acc + custo(modelo, u), 0);
  const nota = erro ? { passou: false, motivos: [erro] } : fim !== 'end_turn' ? { passou: false, motivos: [`terminou por ${fim}`] } : avaliar(caso, texto);
  return { modo, caso: caso.id, ...nota, segundos, custo: total, usos, ...contagem, texto };
}

const milhares = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));
const resumoDeUso = (usos) => Object.entries(usos)
  .map(([modelo, u]) => `${MODELOS[modelo]?.nome ?? modelo} ${milhares(u.entrada + u.cacheLeitura + u.cacheEscrita)}/${milhares(u.saida)}`).join(', ');

// ---------- Principal ----------

const AJUDA = `Uso: ANTHROPIC_API_KEY=sk-ant-… node sre/checar.mjs [opções]
  --modo a,b,...                         modos do comandante, de: ${Object.keys(MODOS_COMANDANTE).join(', ')}
                                         (padrão: opus,sonnet,sonnet-conselheiro)
  --repeticoes N                         rodadas por caso e modo (padrão: 3)
  --casos id,id                          só estes casos (${CASOS.map((c) => c.id).join(', ')})
  --orcamento US$                        não começa rodada nova depois que o gasto passa deste valor
  --seco                                 não chama a API: mostra o plano e o formato do pedido
Gasta dinheiro de verdade. A chave é lida só de ANTHROPIC_API_KEY e nunca é impressa.`;

function plano(args, modos, casos) {
  console.log(`modos: ${modos.join(', ')} · casos: ${casos.map((c) => c.id).join(', ')} · repetições: ${args.repeticoes} · rodadas: ${modos.length * casos.length * args.repeticoes}`);
  for (const modo of modos) {
    const m = MODOS_COMANDANTE[modo];
    const { corpo, betas } = montarPedido({ modelo: m.modelo, conselheiro: m.conselheiro, sistema: SISTEMA_COMANDANTE + (m.conselheiro ? ADENDO_CONSELHEIRO : ''), ferramentas: FERRAMENTAS_COMANDANTE, mensagens: [] });
    console.log(`  ${modo}: model=${corpo.model} tools=${corpo.tools.length} (última: ${corpo.tools.at(-1).name}) anthropic-beta=${betas.join(',')}`);
  }
}

export async function principal(argv = process.argv.slice(2), env = process.env, { fetchFn, chamarFn } = {}) {
  let args;
  try { args = lerArgumentos(argv); } catch (e) { console.error(`${e.message}\n\n${AJUDA}`); return 2; }
  if (args.ajuda) { console.log(AJUDA); return 0; }
  const modos = args.modos;
  const casos = CASOS.filter((c) => !args.casos || args.casos.includes(c.id));
  if (args.seco) { plano(args, modos, casos); return 0; }

  const chave = env.ANTHROPIC_API_KEY;
  if (!chaveValida(chave)) { console.error('Defina ANTHROPIC_API_KEY com uma chave da Anthropic (começa com sk-ant-).'); return 2; }
  const tirarChave = (t) => String(t).split(chave).join('[chave]');
  const doc = await carregarExemplo();
  plano(args, modos, casos);

  const resultados = [];
  let gasto = 0;
  let parou = false;
  for (const caso of casos) {
    for (const modo of modos) {
      for (let i = 1; i <= args.repeticoes; i += 1) {
        if (args.orcamento !== null && gasto >= args.orcamento) { parou = true; break; }
        console.log(`\n> ${caso.id} · ${modo} · ${i}/${args.repeticoes}`);
        const r = await rodarCaso({ chave, modo, caso, doc, fetchFn, chamarFn, registro: (l) => console.log(tirarChave(l)) });
        resultados.push(r);
        gasto += r.custo;
        console.log(tirarChave(`${r.passou ? 'PASS' : 'FAIL'}  ${caso.id} · ${modo}  ${r.segundos.toFixed(0)}s  ${dolares(r.custo)}  consultas ao conselheiro: ${r.consultas}  threads: ${r.threads}  tokens (entrada/saída): ${resumoDeUso(r.usos)}${r.passou ? '' : `  — ${r.motivos.join('; ')}`}`));
      }
    }
  }

  if (parou) console.log(`\nOrçamento de ${dolares(args.orcamento)} atingido (gasto: ${dolares(gasto)}): as rodadas restantes não começaram.`);
  const resumo = resumir(resultados);
  console.log('\nPor caso:');
  for (const caso of casos) {
    for (const modo of modos) {
      const rs = resultados.filter((r) => r.caso === caso.id && r.modo === modo);
      if (!rs.length) { console.log(`  NÃO RODOU  ${caso.id} · ${modo}: 0/0`); continue; } // orçamento acabou antes
      console.log(`  ${rs.every((r) => r.passou) ? 'PASS' : rs.some((r) => r.passou) ? 'MISTO' : 'FAIL'}  ${caso.id} · ${modo}: ${rs.filter((r) => r.passou).length}/${rs.length}`);
    }
  }
  console.log(`\n${linhaDeComparacao(resumo)}`);
  return resultados.every((r) => r.passou) ? 0 : 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  principal().then((codigo) => { process.exitCode = codigo; }, (e) => { console.error(`Falhou: ${e?.message ?? e}`); process.exitCode = 1; });
}
