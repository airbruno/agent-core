// Tela do Console SRE: a versão "plantão" do Mission Control, no formato do painel do workshop
// "Ship your first managed agent" (anthropics/cwc-workshops): páginas abertas, métricas com os
// merges marcados, eventos, merges com diff, memória e um Agente SRE ao lado, com investigadores
// em paralelo. Os dados vêm da mesma leitura ao vivo do Mission Control (../../src); o painel
// clássico continua em ../ para comparação.
// Segurança: texto de fora só entra por textContent; link só para https://github.com/; a chave
// da Anthropic e o token do GitHub ficam neste aparelho e só vão nos cabeçalhos das APIs.

import { lerExemplo, GRUPOS, formatarValor, calcularTendencia, nomeDoAgente } from '../../src/dados.mjs';
import { criarFonte, listaDeRepos, PERIODOS } from '../../src/vivo.mjs';
import { criarCacheGuardado, identidadeDoCache } from '../../src/cache.mjs';
import { criarGitHub } from '../../src/github.mjs';
import { exemploAoVivo, formatarDecorrido } from '../../src/aovivo.mjs';
import { MODELOS, MODELO_INVESTIGADOR, MODOS_COMANDANTE, modoGravado, chaveValida, custo, somarUso, ErroClaude } from './claude.mjs';
import { conduzirSre, acrescentarUsuario } from './agente.mjs';
import { SUGESTOES } from './prompts.mjs';
import { paginasAbertas, incidentesResolvidos, perguntaDoIncidente, estadoDosProjetos, eventosDoPainel, filtrarEventos, linhaDeEvento, NIVEIS_EVENTO, executarFerramenta,
  lerMerges, mergesDeExemplo, diffDoPr, repoDoProjeto, notasDoVault, notaDoVault } from './ferramentas.mjs';
import { analisarMarkdown } from './markdown.mjs';

if (window.top !== window.self) {
  document.documentElement.hidden = true;
  throw new Error('O Console SRE não abre dentro de outra página.');
}

// ---------- Armazenamento ----------

const CHAVES = {
  token: 'mc.token', dono: 'mc.dono', repos: 'mc.repos', dias: 'mc.dias', bots: 'mc.bots', ciExterno: 'mc.ciexterno', vault: 'mc.vault', intervalo: 'mc.intervalo',
  graphql: 'mc.graphql', chave: 'sre.chave', modo: 'sre.modo', comandante: 'sre.comandante', investigador: 'sre.investigador', caderno: 'sre.caderno', sessao: 'sre.sessao',
};
const guardado = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
const guardar = (k, v) => { try { localStorage.setItem(k, v); return true; } catch { return false; } };
const esquecer = (k) => { try { localStorage.removeItem(k); } catch { /* sem armazenamento */ } };
const lerJson = (k, padrao) => { try { return JSON.parse(guardado(k) ?? 'null') ?? padrao; } catch { return padrao; } };

const dono = () => guardado(CHAVES.dono) || 'airbruno';
const dias = () => { const n = Number(guardado(CHAVES.dias)); return PERIODOS.includes(n) ? n : 7; };
const intervaloMs = () => ([15, 30, 60].includes(Number(guardado(CHAVES.intervalo))) ? Number(guardado(CHAVES.intervalo)) : 30) * 1000;
const vault = () => { const v = (guardado(CHAVES.vault) ?? '').trim(); return !v ? `${dono()}/knowledge-vault` : v.includes('/') ? v : `${dono()}/${v}`; };
const modeloOu = (k, padrao) => (MODELOS[guardado(k)] ? guardado(k) : padrao);
// `sre.comandante` (o modelo, de antes dos modos) vira o modo equivalente na primeira leitura e sai do aparelho.
const modoComandante = () => {
  const atual = guardado(CHAVES.modo);
  if (MODOS_COMANDANTE[atual]) return atual;
  const modo = modoGravado(atual, guardado(CHAVES.comandante));
  if (guardar(CHAVES.modo, modo)) esquecer(CHAVES.comandante);
  return modo;
};
const modeloInvestigador = () => modeloOu(CHAVES.investigador, MODELO_INVESTIGADOR);

// Sessões do agente no IndexedDB (o histórico pode passar do limite do localStorage).
const banco = (() => {
  let aberto = null;
  const memoria = new Map();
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
  const pedir = (db, modo, fn) => new Promise((ok, falha) => {
    const t = db.transaction('sessoes', modo);
    const r = fn(t.objectStore('sessoes'));
    t.oncomplete = () => ok(r?.result);
    t.onerror = () => falha(t.error);
    t.onabort = () => falha(t.error ?? new Error('transação abortada')); // cota cheia: não fica pendente para sempre
  });
  return {
    async listar() {
      const db = await abrir();
      const todas = db ? await pedir(db, 'readonly', (s) => s.getAll()).catch(() => []) : [...memoria.values()];
      return (todas ?? []).sort((a, b) => b.criadaEm - a.criadaEm);
    },
    async salvar(s) {
      const db = await abrir();
      const copia = structuredClone(s);
      if (db) await pedir(db, 'readwrite', (st) => st.put(copia)).catch(() => memoria.set(s.id, copia)); else memoria.set(s.id, copia);
    },
    async apagar(id) {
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

// O caderno do agente (memória de leitura e escrita), com o histórico de versões.
const caderno = {
  dados() { const d = lerJson(CHAVES.caderno, null); return d && typeof d === 'object' && d.notas ? d : { notas: {}, versoes: [] }; },
  listar() { return Object.entries(this.dados().notas).map(([caminho, n]) => ({ caminho, ...n })).sort((a, b) => a.caminho.localeCompare(b.caminho)); },
  ler(c) { const n = this.dados().notas[c]; return n ? { caminho: c, ...n } : null; },
  gravar(c, conteudo, sessao = null) {
    const d = this.dados();
    const operacao = d.notas[c] ? 'mudou' : 'criou';
    d.notas[c] = { conteudo, atualizada: new Date().toISOString() };
    d.versoes = [{ quando: new Date().toISOString(), operacao, caminho: c, sessao }, ...d.versoes].slice(0, 100);
    return guardar(CHAVES.caderno, JSON.stringify(d));
  },
};

// ---------- DOM ----------

const $ = (id) => document.getElementById(id);
function el(tag, classe, texto) {
  const no = document.createElement(tag);
  if (classe) no.className = classe;
  if (texto !== undefined && texto !== null) no.textContent = String(texto);
  return no;
}
const limpar = (no) => { no.replaceChildren(); return no; };
function link(texto, href, classe) {
  if (typeof href === 'string' && href.startsWith('https://github.com/')) {
    const a = el('a', classe, texto);
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    return a;
  }
  return el('span', classe, texto);
}
const NS = 'http://www.w3.org/2000/svg';
function svg(tag, atributos = {}) {
  const no = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(atributos)) no.setAttribute(k, String(v));
  return no;
}
const hora = (iso) => { const d = new Date(iso); return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }); };
const diaHora = (iso) => { const d = new Date(iso); return Number.isNaN(d.getTime()) ? '' : d.toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }); };
const dolares = (v) => `US$ ${v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: v < 1 ? 3 : 2 })}`;
const milhares = (n) => (n >= 1e6 ? `${(n / 1e6).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} mi` : n >= 1e3 ? `${Math.round(n / 1e3)} mil` : String(n));

// Desenha um texto em Markdown (árvore de markdown.mjs) dentro de `alvo`, só com nós de texto.
function desenharMarkdown(alvo, texto) {
  const pintarTrechos = (no, trechos) => {
    for (const t of trechos) {
      if (t.t === 'texto') no.append(document.createTextNode(t.v));
      else if (t.t === 'forte') no.append(el('strong', null, t.v));
      else if (t.t === 'enfase') no.append(el('em', null, t.v));
      else if (t.t === 'codigo') no.append(el('code', null, t.v));
      else if (t.t === 'link') no.append(link(t.v, t.href));
    }
    return no;
  };
  for (const b of analisarMarkdown(texto)) {
    if (b.tipo === 'titulo') alvo.append(pintarTrechos(el(`h${Math.min(b.nivel + 2, 6)}`, 'md-titulo'), b.trechos));
    else if (b.tipo === 'paragrafo') alvo.append(pintarTrechos(el('p'), b.trechos));
    else if (b.tipo === 'citacao') alvo.append(pintarTrechos(el('blockquote'), b.trechos));
    else if (b.tipo === 'codigo') alvo.append(el('pre', 'md-codigo', b.texto));
    else if (b.tipo === 'regua') alvo.append(el('hr'));
    else if (b.tipo === 'lista') {
      const l = el(b.ordenada ? 'ol' : 'ul');
      for (const item of b.itens) l.append(pintarTrechos(el('li'), item));
      alvo.append(l);
    } else if (b.tipo === 'tabela') {
      const caixa = el('div', 'md-tabela');
      const t = el('table');
      const cab = el('tr');
      for (const c of b.cabecalho) cab.append(pintarTrechos(el('th'), c));
      t.append(el('thead'), el('tbody'));
      t.tHead.append(cab);
      for (const linha of b.linhas) {
        const tr = el('tr');
        for (const c of linha) tr.append(pintarTrechos(el('td'), c));
        t.tBodies[0].append(tr);
      }
      caixa.append(t);
      alvo.append(caixa);
    }
  }
  return alvo;
}

// ---------- Estado ----------

const estado = {
  doc: null, fonte: null, gh: null, exemplo: true, lidoEm: null, erro: null,
  aoVivo: [], merges: null, // { lista, lidoEm }
  apagamentos: 0, // conta os "apagar tudo": uma resposta em curso não regrava a sessão apagada
  vista: 'visao', chaveVista: null,
  eventos: { projeto: '', nivel: '', limite: 300, contem: '' },
  prEscolhido: null,
  vault: null, // { notas, lidoEm, erro }
  sessoes: [], sessao: null, rodando: null, abertos: new Set(),
};
const VISTAS = ['visao', 'metricas', 'eventos', 'merges', 'memoria', 'agente'];
const CORES = ['#ff5c5c', '#7fd962', '#39bae6', '#ffb454', '#c792ea', '#5ccfe6', '#f29e74', '#a6accd'];
const corDoProjeto = (id) => CORES[Math.max(0, (estado.doc?.projetos ?? []).findIndex((p) => p.id === id)) % CORES.length];

// ---------- Leitura dos dados ----------

let temporizador = null;
let temporizadorVivo = null;

// O mesmo cache de respostas do painel clássico (cache.mjs): abrir o console também começa em 304.
const cacheGuardado = criarCacheGuardado();
let cacheTentado = false;
let cacheVersaoGuardada = -1;
let cacheGuardadoEm = 0;
const identidadeAtual = () => identidadeDoCache({ dono: dono(), repos: guardado(CHAVES.repos) ?? '' });
function guardarCache({ agora = false } = {}) {
  const f = estado.fonte;
  if (!f || !cacheTentado || f.versaoCache === cacheVersaoGuardada) return;
  if (!agora && Date.now() - cacheGuardadoEm < 60_000) return;
  cacheVersaoGuardada = f.versaoCache;
  cacheGuardadoEm = Date.now();
  cacheGuardado.gravar(identidadeAtual(), f.exportarCache());
}

function novaFonte() {
  cacheTentado = false;
  cacheVersaoGuardada = -1;
  cacheGuardadoEm = 0;
  const token = guardado(CHAVES.token);
  estado.fonte?.abortar();
  estado.exemplo = !token;
  estado.fonte = token ? criarFonte({ token, dono: dono(), repos: listaDeRepos(guardado(CHAVES.repos) ?? ''), dias: dias(),
    bots: listaDeRepos(guardado(CHAVES.bots) ?? ''), ciExterno: listaDeRepos(guardado(CHAVES.ciExterno) ?? ''), vault: vault(),
    graphql: guardado(CHAVES.graphql) === '1' }) : null;
  estado.gh = token ? criarGitHub({ token }) : null;
  estado.merges = null;
  estado.vault = null;
}

async function carregar({ completo = false } = {}) {
  clearTimeout(temporizador);
  if (estado.fonte) {
    const f = estado.fonte;
    if (!cacheTentado) { cacheTentado = true; const entradas = await cacheGuardado.ler(identidadeAtual()); if (entradas && f === estado.fonte) f.importarCache(entradas); }
    const r = await f.ler({ completo });
    if (r.ok) { estado.doc = r.doc; estado.erro = null; estado.lidoEm = Date.now(); guardarCache(); } else estado.erro = r.mensagem;
    if (r.recusado) { cacheGuardado.apagar(); cacheVersaoGuardada = -1; }
  } else {
    const r = await lerExemplo('../exemplo/metricas.json');
    if (r.ok) { estado.doc = r.doc; estado.erro = null; estado.lidoEm = Date.now(); } else estado.erro = r.mensagem;
  }
  desenharTopo();
  desenharVista();
  if (!document.hidden) temporizador = setTimeout(carregar, estado.fonte ? intervaloMs() : 300_000);
  if (!temporizadorVivo) lerVivo();
}

async function lerVivo() {
  clearTimeout(temporizadorVivo);
  if (estado.fonte) {
    const r = await estado.fonte.lerAoVivo();
    if (r.ok) estado.aoVivo = r.sessoes;
  } else estado.aoVivo = exemploAoVivo(Date.now());
  if (estado.vista === 'visao') desenharVista();
  const ativo = estado.aoVivo.some((s) => s.situacao === 'rodando' || s.situacao === 'esperando-voce');
  temporizadorVivo = document.hidden ? null : setTimeout(lerVivo, ativo ? 10_000 : 30_000);
}

async function garantirMerges({ forcar = false } = {}) {
  if (!estado.doc) return [];
  if (!estado.gh) { estado.merges = { lista: mergesDeExemplo(estado.doc), lidoEm: Date.now() }; return estado.merges.lista; }
  if (!forcar && estado.merges && Date.now() - estado.merges.lidoEm < 120_000) return estado.merges.lista;
  const lista = await lerMerges(contextoDasFerramentas(), 48).catch(() => estado.merges?.lista ?? []);
  estado.merges = { lista, lidoEm: Date.now() };
  return lista;
}

// ---------- Topo e navegação ----------

function desenharTopo() {
  const paginas = estado.doc ? paginasAbertas(estado.doc) : [];
  const criticas = paginas.filter((p) => p.severidade === 'critica').length;
  const s = $('situacao');
  s.className = `situacao ${estado.erro ? 'tom-erro' : estado.exemplo ? 'tom-atencao' : 'tom-ok'}`;
  s.textContent = estado.erro ? `Sem leitura: ${estado.erro}` : estado.exemplo ? 'EXEMPLO · sem token do GitHub' : `AO VIVO · ${hora(estado.lidoEm)}`;
  $('ponto').className = `ponto ${criticas ? 'critico' : paginas.length ? 'atencao' : 'ok'}`;
  document.title = paginas.length ? `On-call · ${paginas.length} ${paginas.length === 1 ? 'página aberta' : 'páginas abertas'}` : 'On-call · tudo calmo';
}

function vistaDoHash() {
  const v = location.hash.replace(/^#/, '');
  return VISTAS.includes(v) ? v : 'visao';
}

function trocarVista() {
  estado.vista = vistaDoHash();
  estado.chaveVista = null;
  for (const a of document.querySelectorAll('[data-aba]')) {
    if (a.dataset.aba === estado.vista) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  }
  document.body.dataset.vista = estado.vista;
  desenharVista();
}

function desenharVista(forcar = false) {
  if (!estado.doc || estado.vista === 'agente') return;
  const v = estado.vista;
  const chave = [v, estado.doc.geradoEm, v === 'visao' ? JSON.stringify(estado.aoVivo.map((s) => [s.sessao, s.atualizado, s.situacao])) : '',
    v === 'merges' || v === 'metricas' ? estado.merges?.lidoEm ?? '' : '', v === 'merges' ? estado.prEscolhido ?? '' : '',
    v === 'eventos' ? JSON.stringify(estado.eventos) + (estado.merges?.lidoEm ?? '') + estado.aoVivo.length : '', v === 'memoria' ? estado.vault?.lidoEm ?? '' : ''].join('|');
  if (!forcar && chave === estado.chaveVista) return;
  estado.chaveVista = chave;
  const alvo = limpar($('conteudo'));
  ({ visao: vistaVisao, metricas: vistaMetricas, eventos: vistaEventos, merges: vistaMerges, memoria: vistaMemoria })[v](alvo);
}

// ---------- Páginas (alertas) ----------

function faixaDePaginas(alvo, compacta) {
  const paginas = paginasAbertas(estado.doc);
  if (!paginas.length) {
    alvo.append(el('div', 'sem-paginas', 'Nenhuma página aberta. Tudo calmo.'));
    return;
  }
  for (const p of paginas) {
    const caixa = el('div', `pager-alert ${p.severidade}${compacta ? ' compacta' : ''}`);
    caixa.append(el('span', 'selo', p.severidade === 'critica' ? 'CRÍTICO' : 'ALTO'));
    caixa.append(link(`${p.id} · ${p.titulo}`, p.link, 'titulo'));
    caixa.append(el('div', 'meta', `${p.desde ? `disparou ${diaHora(p.desde)}` : 'agora'} · ${p.sinal}${p.detalhe ? ` · ${p.detalhe}` : ''}`));
    alvo.append(caixa);
  }
}

// ---------- Visão geral ----------

const KPIS = [
  { id: 'ciclo-tarefa', rotulo: 'CICLO DA TAREFA P50' },
  { id: 'espera-pelo-dono', rotulo: 'ESPERA POR VOCÊ P50' },
  { id: 'taxa-falha-ci', rotulo: 'FALHA DO CI' },
  { id: 'aprovados-de-primeira', rotulo: 'APROVADOS DE 1ª' },
];
const DEFS = new Map(GRUPOS.flatMap((g) => g.metricas.map((m) => [m.id, m])));
const metricaDe = (escopo, id) => Object.values(escopo?.metricas ?? {}).flat().find((m) => m.id === id) ?? null;

function vistaVisao(alvo) {
  const paginas = paginasAbertas(estado.doc);
  alvo.append(el('h1', 'titulo-vista', paginas.length ? `ON-CALL · ${paginas.length} ${paginas.length === 1 ? 'PÁGINA ABERTA' : 'PÁGINAS ABERTAS'}` : 'ON-CALL · TUDO CALMO'));
  faixaDePaginas(alvo, false);

  const grade = el('div', 'kpis');
  const geral = estado.doc.escopos.geral;
  for (const k of KPIS) {
    const m = metricaDe(geral, k.id);
    const def = DEFS.get(k.id);
    const cartao = el('div', 'kpi');
    cartao.append(el('div', 'kpi-rotulo', k.rotulo), el('div', 'kpi-valor', m ? formatarValor(def.unidade, m.valor) : 'sem dados'));
    const t = m ? calcularTendencia(m.valor, m.anterior, def.melhor, estado.doc.periodo.dias ?? 7) : null;
    cartao.append(el('div', `kpi-delta ${t ? `tom-${t.tom}` : ''}`, t ? t.texto : m?.p90 ? `p90 ${formatarValor(def.unidade, m.p90)}` : ' '));
    grade.append(cartao);
  }
  alvo.append(grade);

  const pilulas = el('div', 'pilulas');
  for (const p of estadoDosProjetos(estado.doc)) {
    const pl = el('span', `pill ${p.tom === 'critico' ? 'crit' : p.tom === 'atencao' ? 'warn' : 'ok'}`, `${p.nome}${p.versao ? ` · ${p.versao}` : ''}`);
    pl.title = p.paginas ? `${p.paginas} página(s) aberta(s)` : 'sem página aberta';
    pilulas.append(pl);
  }
  alvo.append(pilulas);

  alvo.append(el('h2', 'subtitulo', 'AGENTES AGORA'));
  alvo.append(lanesAoVivo());

  alvo.append(blocoDeIncidentes());
}

// Os incidentes resolvidos no período: resumo (total, MTTR, o mais longo), contagem por projeto
// e a lista, com um botão que pede ao agente a causa raiz.
const VISIVEIS_INCIDENTES = 6;
const ROTULO_TIPO = { 'tarefa-bloqueada': 'BLOQUEIO', 'prova-falhou': 'PROVA' };
const horasLegiveis = (h) => (h === null ? '–' : formatarValor('horas', h));

function blocoDeIncidentes() {
  const { itens, resumo } = incidentesResolvidos(estado.doc);
  const caixa = el('section', 'incidentes');
  caixa.setAttribute('aria-labelledby', 'titulo-incidentes');
  const titulo = el('h2', 'subtitulo', `INCIDENTES · ${resumo.total} ${resumo.total === 1 ? 'RESOLVIDO' : 'RESOLVIDOS'}${resumo.dias ? ` EM ${resumo.dias} DIAS` : ''}`);
  titulo.id = 'titulo-incidentes';
  caixa.append(titulo);
  if (!itens.length) {
    caixa.append(el('div', 'sem-incidentes', 'Nenhum incidente resolvido no período.'));
    return caixa;
  }

  const grade = el('div', 'kpis kpis-3');
  for (const [rotulo, valor] of [['RESOLVIDOS', String(resumo.total)], ['MTTR (MEDIANA)', horasLegiveis(resumo.mttrHoras)], ['O MAIS LONGO', horasLegiveis(resumo.maisLongoHoras)]]) {
    const c = el('div', 'kpi');
    c.append(el('div', 'kpi-rotulo', rotulo), el('div', 'kpi-valor', valor));
    grade.append(c);
  }
  caixa.append(grade);

  const pilulas = el('div', 'pilulas');
  for (const p of resumo.porProjeto) pilulas.append(el('span', 'pill off', `${p.id} · ${p.n}`));
  caixa.append(pilulas);

  const linha = (i) => {
    const li = el('li', `incidente ${i.tipo}`);
    const topo = el('div', 'incidente-topo');
    topo.append(el('span', `selo-tipo ${i.tipo}`, ROTULO_TIPO[i.tipo] ?? i.tipo.toUpperCase()));
    topo.append(link(`${i.projeto} · ${i.titulo}`, i.link, 'titulo'));
    const botao = el('button', 'botao-sec causa', 'Causa raiz');
    botao.type = 'button';
    botao.title = 'Pedir ao Agente SRE a causa raiz deste incidente';
    botao.addEventListener('click', () => perguntarSobreIncidente(i));
    li.append(topo, el('div', 'meta', `${i.detalhe ? `${i.detalhe} · ` : ''}resolvido ${diaHora(i.fim)} · durou ${horasLegiveis(i.horas)}`), botao);
    return li;
  };
  const lista = el('ul', 'lista-incidentes');
  for (const i of itens.slice(0, VISIVEIS_INCIDENTES)) lista.append(linha(i));
  caixa.append(lista);
  if (itens.length > VISIVEIS_INCIDENTES) {
    const mais = el('details', 'mais-incidentes');
    mais.append(el('summary', null, `Mais ${itens.length - VISIVEIS_INCIDENTES}`));
    const resto = el('ul', 'lista-incidentes');
    for (const i of itens.slice(VISIVEIS_INCIDENTES)) resto.append(linha(i));
    mais.append(resto);
    caixa.append(mais);
  }
  return caixa;
}

// Sem chave, abre as configurações; com o agente ocupado, só preenche a pergunta.
function perguntarSobreIncidente(i) {
  const texto = perguntaDoIncidente(i);
  if (matchMedia('(max-width: 900px)').matches) location.hash = '#agente';
  if (!chaveValida(guardado(CHAVES.chave))) { $('texto').value = texto; abrirConfig(); return; }
  if (estado.rodando) { $('texto').value = texto; $('texto').focus(); return; }
  perguntar(texto);
}

// Uma faixa por sessão do Claude Code em andamento, com os agentes rodando e o cronômetro de cada um.
function lanesAoVivo() {
  const caixa = el('div', 'lanes');
  const ativas = estado.aoVivo.filter((s) => s.situacao !== 'encerrada');
  if (!ativas.length) {
    caixa.append(el('div', 'lane-vazia', estado.exemplo ? 'Sem sessões de exemplo.'
      : 'Nenhuma sessão publicando agora. As sessões aparecem aqui quando o projeto tem "ao-vivo: sim" no config.md (canal ao vivo do agent-core).'));
    return caixa;
  }
  for (const s of ativas.slice(0, 9)) {
    const rodando = s.situacao === 'rodando';
    const lane = el('div', `lane ${rodando ? 'running' : s.situacao === 'esperando-voce' ? 'waiting' : 'done'}`);
    const cab = el('div', 'lane-head');
    cab.append(el('span', 'lane-id', s.papel === 'orquestrador' ? `ORQUESTRADOR${s.feature ? ` #${s.feature}` : ''}` : 'SESSÃO'), el('span', 'lane-svc', `${s.projeto} · ${s.sessao.slice(0, 6)} · ${s.maquina}`));
    lane.append(cab);
    const st = el('div', 'lane-state');
    st.append(el('span', `dot ${s.situacao}`));
    const rotulo = { rodando: 'rodando', 'esperando-voce': 'esperando você', 'sem-sinal': 'sem sinal', ocioso: 'ocioso' }[s.situacao] ?? s.situacao;
    st.append(document.createTextNode(`${rotulo} · `));
    const t = el('span', 'cronometro');
    t.dataset.desde = s.inicio;
    t.textContent = formatarDecorrido(Date.now() - Date.parse(s.inicio));
    st.append(t);
    lane.append(st);
    if (s.motivo) lane.append(el('div', 'lane-motivo', s.motivo));
    const agentes = s.agentes.filter((a) => a.estado === 'rodando');
    for (const a of agentes) {
      const linha = el('div', 'lane-agente');
      linha.append(el('span', 'dot rodando'), el('strong', null, nomeDoAgente(a.agente)), el('span', 'lane-desc', a.descricao ?? a.alvo ?? ''));
      const c = el('span', 'cronometro');
      c.dataset.desde = a.inicio;
      c.textContent = formatarDecorrido(Date.now() - Date.parse(a.inicio));
      linha.append(c);
      if (a.ultimaFerramenta) linha.append(el('span', 'chip metric', a.ultimaFerramenta));
      lane.append(linha);
    }
    const chips = el('div', 'chips');
    for (const [nome, n] of s.ferramentas.slice(0, 6)) chips.append(el('span', 'chip', `${nome} ${n}`));
    const feitos = s.agentes.filter((a) => a.estado !== 'rodando').length;
    if (feitos) chips.append(el('span', 'chip more', `${feitos} agente(s) concluído(s)`));
    lane.append(chips);
    const pe = [s.ultima ? `última: ${s.ultima.ferramenta}${s.ultima.agente ? ` (${nomeDoAgente(s.ultima.agente)})` : ''} às ${hora(s.ultima.quando)}` : null,
      s.tokens ? `${milhares(s.tokens.saida)} tokens de saída` : null, s.falhas ? `${s.falhas} falha(s)` : null].filter(Boolean).join(' · ');
    if (pe) lane.append(el('div', 'lane-foot', pe));
    caixa.append(lane);
  }
  return caixa;
}

// ---------- Métricas ----------

const GRAFICOS = [
  { id: 'ciclo-tarefa', titulo: 'CICLO DA TAREFA (p50)' },
  { id: 'taxa-falha-ci', titulo: 'TAXA DE FALHA DO CI' },
  { id: 'espera-pelo-dono', titulo: 'ESPERA POR VOCÊ (p50)' },
  { id: 'rodadas-por-pr', titulo: 'RODADAS DE REVISÃO POR PR' },
  { id: 'prs-tarefa-por-dia', titulo: 'PRS DE TAREFA POR DIA' },
  { id: 'aprovados-de-primeira', titulo: 'APROVADOS DE PRIMEIRA' },
];

function vistaMetricas(alvo) {
  alvo.append(el('h1', 'titulo-vista', 'MÉTRICAS'));
  faixaDePaginas(alvo, true);
  const p = estado.doc.periodo;
  alvo.append(el('p', 'legenda-vista', `${p.dias ?? 7} dias, de ${p.inicio} a ${p.fim}, por projeto. As linhas pontilhadas são merges das últimas 48 h.`));
  if (!estado.merges) garantirMerges().then(() => { if (estado.vista === 'metricas') desenharVista(); });
  const inicio = Date.parse(`${p.inicio}T00:00:00Z`);
  const fim = Date.parse(`${p.fim}T00:00:00Z`) + 86_400_000;
  const marcas = (estado.merges?.lista ?? []).map((m) => ({ x: (Date.parse(m.mesclado) - inicio) / (fim - inicio), rotulo: `#${m.numero}`, projeto: m.projeto }))
    .filter((m) => m.x >= 0 && m.x <= 1);
  const grade = el('div', 'graficos');
  for (const g of GRAFICOS) {
    const def = DEFS.get(g.id);
    const series = estado.doc.projetos.map((pr) => ({ nome: pr.id, cor: corDoProjeto(pr.id), valores: metricaDe(estado.doc.escopos[pr.id], g.id)?.serie ?? null }))
      .filter((s) => Array.isArray(s.valores) && s.valores.some((v) => v !== null));
    grade.append(grafico({ titulo: g.titulo, unidade: def.unidade, series, marcas, rotulos: rotulosDoPeriodo(p, series[0]?.valores.length ?? 7) }));
  }
  alvo.append(grade);
}

function rotulosDoPeriodo(p, n) {
  const inicio = Date.parse(`${p.inicio}T00:00:00Z`);
  const passo = ((p.dias ?? 7) * 86_400_000) / n;
  return Array.from({ length: n }, (_, i) => new Date(inicio + i * passo).toISOString().slice(5, 10).split('-').reverse().join('/'));
}

function grafico({ titulo, unidade, series, marcas, rotulos }) {
  const figura = el('figure', 'grafico');
  figura.append(el('figcaption', null, titulo));
  if (!series.length) { figura.append(el('div', 'grafico-vazio', 'sem dados no período')); return figura; }
  const L = 600; const A = 220; const m = { e: 56, d: 12, t: 22, b: 28 };
  const todos = series.flatMap((s) => s.valores).filter((v) => v !== null);
  const max = Math.max(...todos, unidade === 'fracao' ? 0.1 : 1) * 1.1;
  const n = rotulos.length;
  const x = (i) => m.e + (n === 1 ? 0 : (i / (n - 1)) * (L - m.e - m.d));
  const y = (v) => A - m.b - (v / max) * (A - m.t - m.b);
  const desenho = svg('svg', { viewBox: `0 0 ${L} ${A}`, role: 'img', class: 'grafico-svg' });
  desenho.setAttribute('aria-label', `${titulo}: ${series.map((s) => `${s.nome} ${formatarValor(unidade, s.valores.at(-1))}`).join(', ')}`);
  for (let k = 0; k <= 4; k += 1) {
    const v = (max / 4) * k;
    desenho.append(svg('line', { x1: m.e, x2: L - m.d, y1: y(v), y2: y(v), class: 'grade-linha' }));
    const t = svg('text', { x: m.e - 6, y: y(v) + 4, class: 'eixo', 'text-anchor': 'end' });
    t.textContent = formatarValor(unidade, v);
    desenho.append(t);
  }
  rotulos.forEach((r, i) => {
    if (n > 8 && i % 2) return;
    const t = svg('text', { x: x(i), y: A - 8, class: 'eixo', 'text-anchor': 'middle' });
    t.textContent = r;
    desenho.append(t);
  });
  for (const mk of marcas) {
    const px = m.e + mk.x * (L - m.e - m.d);
    desenho.append(svg('line', { x1: px, x2: px, y1: m.t - 6, y2: A - m.b, class: 'marca-merge' }));
    const t = svg('text', { x: px, y: m.t - 9, class: 'eixo marca', 'text-anchor': 'middle' });
    t.textContent = mk.rotulo;
    desenho.append(t);
  }
  for (const s of series) {
    let d = '';
    s.valores.forEach((v, i) => { if (v !== null) d += `${d && s.valores[i - 1] !== null ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`; });
    desenho.append(svg('path', { d, fill: 'none', stroke: s.cor, 'stroke-width': 2, 'stroke-linejoin': 'round' }));
    s.valores.forEach((v, i) => { if (v !== null) desenho.append(svg('circle', { cx: x(i), cy: y(v), r: 2.5, fill: s.cor })); });
  }
  figura.append(desenho);
  const legenda = el('div', 'legenda');
  for (const s of series) {
    const item = el('span', 'legenda-item');
    const cor = el('span', 'legenda-cor');
    cor.style.background = s.cor;
    item.append(cor, document.createTextNode(`${s.nome} ${formatarValor(unidade, s.valores.filter((v) => v !== null).at(-1))}`));
    legenda.append(item);
  }
  figura.append(legenda);
  return figura;
}

// ---------- Eventos ----------

function vistaEventos(alvo) {
  alvo.append(el('h1', 'titulo-vista', 'EVENTOS'));
  faixaDePaginas(alvo, true);
  if (!estado.merges) garantirMerges().then(() => { if (estado.vista === 'eventos') desenharVista(); });
  const f = estado.eventos;
  const filtros = el('div', 'filtros');
  const campo = (rotulo, controle) => { const l = el('label', 'campo-filtro'); l.append(el('span', null, rotulo), controle); return l; };
  const sel = (opcoes, valor, aoMudar) => {
    const s = el('select');
    for (const [v, t] of opcoes) { const o = el('option', null, t); o.value = v; s.append(o); }
    s.value = valor;
    s.addEventListener('change', () => aoMudar(s.value));
    return s;
  };
  filtros.append(campo('projeto', sel([['', 'todos'], ...estado.doc.projetos.map((p) => [p.id, p.id])], f.projeto, (v) => { f.projeto = v; desenharVista(); })));
  filtros.append(campo('nível mínimo', sel([['', 'todos'], ...NIVEIS_EVENTO.map((n) => [n, n])], f.nivel, (v) => { f.nivel = v; desenharVista(); })));
  const busca = el('input');
  busca.type = 'search';
  busca.value = f.contem;
  busca.placeholder = 'contém…';
  busca.addEventListener('change', () => { f.contem = busca.value.trim(); desenharVista(); });
  filtros.append(campo('texto', busca));
  const linhas = el('input');
  linhas.type = 'number'; linhas.min = '20'; linhas.max = '2000'; linhas.step = '20';
  linhas.value = String(f.limite);
  linhas.addEventListener('change', () => { f.limite = Math.min(Math.max(Number(linhas.value) || 300, 20), 2000); desenharVista(); });
  filtros.append(campo('linhas', linhas));
  alvo.append(filtros);

  const todos = eventosDoPainel(estado.doc, { sessoes: estado.aoVivo, merges: estado.merges?.lista ?? [] });
  const lista = filtrarEventos(todos, { projeto: f.projeto || null, nivel: f.nivel || null, contem: f.contem || null, limite: f.limite });
  alvo.append(el('p', 'legenda-vista', `${lista.length} de ${todos.length} eventos · painel, canal ao vivo e merges · do mais novo para o mais velho`));
  const pre = el('pre', 'log');
  if (!lista.length) pre.textContent = '— nenhum evento com esses filtros —';
  for (const e of lista) {
    const linha = el('span', `log-linha nivel-${e.nivel.toLowerCase()}`);
    linha.append(e.link ? link(linhaDeEvento(e), e.link) : document.createTextNode(linhaDeEvento(e)));
    pre.append(linha, document.createTextNode('\n'));
  }
  alvo.append(pre);
}

// ---------- Merges ----------

function vistaMerges(alvo) {
  alvo.append(el('h1', 'titulo-vista', 'MERGES'));
  faixaDePaginas(alvo, true);
  alvo.append(el('p', 'legenda-vista', `últimas 48 h · todos os projetos${estado.gh ? '' : ' · dados de exemplo'}`));
  if (!estado.merges) {
    alvo.append(el('p', 'carregando', 'Lendo os merges…'));
    garantirMerges().then(() => { if (estado.vista === 'merges') desenharVista(); });
    return;
  }
  const lista = estado.merges.lista;
  if (!lista.length) alvo.append(el('p', 'legenda-vista', 'Nenhum merge nas últimas 48 h.'));
  for (const m of lista) {
    const linha = el('div', 'deploy-row');
    linha.append(el('span', 'ts', diaHora(m.mesclado)), document.createTextNode(' · '), el('b', null, m.projeto), document.createTextNode(' · '),
      link(`#${m.numero}`, m.link, 'sha'), document.createTextNode(` · ${m.autor} · `), el('span', null, m.titulo));
    alvo.append(linha);
  }
  if (!lista.length) return;
  const escolha = el('label', 'campo-filtro largo');
  escolha.append(el('span', null, 'inspecionar PR'));
  const s = el('select');
  for (const m of lista) { const o = el('option', null, `${m.projeto} #${m.numero} · ${m.titulo.slice(0, 70)}`); o.value = `${m.projeto}#${m.numero}`; s.append(o); }
  s.value = estado.prEscolhido ?? `${lista[0].projeto}#${lista[0].numero}`;
  s.addEventListener('change', () => { estado.prEscolhido = s.value; desenharVista(); });
  escolha.append(s);
  alvo.append(el('hr'), escolha);
  const pre = el('pre', 'diff', 'Lendo o diff…');
  alvo.append(pre);
  const [projeto, numero] = s.value.split('#');
  const pronto = (texto) => {
    limpar(pre);
    for (const l of String(texto).split('\n')) {
      pre.append(el('span', l.startsWith('+') ? 'add' : l.startsWith('-') ? 'del' : l.startsWith('@@') ? 'hunk' : l.startsWith('diff') ? 'arquivo' : null, l), document.createTextNode('\n'));
    }
  };
  if (!estado.gh) {
    executarFerramenta('obter_diff', { projeto, numero: Number(numero) }, contextoDasFerramentas()).then(pronto);
  } else {
    diffDoPr(estado.gh, repoDoProjeto(estado.doc, projeto, dono()), Number(numero)).then((t) => pronto(t ?? 'diff não disponível para este PR')).catch((e) => pronto(`Não consegui ler o diff: ${e.message}`));
  }
}

// ---------- Memória ----------

function vistaMemoria(alvo) {
  alvo.append(el('h1', 'titulo-vista', 'MEMÓRIA'));
  faixaDePaginas(alvo, true);
  const atualizar = el('button', 'botao-sec', 'Atualizar');
  atualizar.type = 'button';
  atualizar.addEventListener('click', () => { estado.vault = null; desenharVista(true); });
  alvo.append(atualizar);

  alvo.append(el('h2', 'subtitulo', 'MEMÓRIA DA EQUIPE · VAULT'));
  alvo.append(el('p', 'legenda-vista', `${vault()} · só leitura · o agente lê antes de investigar.`));
  if (!estado.gh) alvo.append(el('p', 'legenda-vista', 'Sem token do GitHub: o vault aparece quando o painel estiver ao vivo.'));
  else if (!estado.vault) {
    alvo.append(el('p', 'carregando', 'Lendo o vault…'));
    notasDoVault(estado.gh, vault()).then((notas) => { estado.vault = { notas: notas ?? [], lidoEm: Date.now(), erro: notas ? null : 'Vault fora do alcance do token.' }; if (estado.vista === 'memoria') desenharVista(); })
      .catch((e) => { estado.vault = { notas: [], lidoEm: Date.now(), erro: e.message }; if (estado.vista === 'memoria') desenharVista(); });
  } else if (estado.vault.erro) alvo.append(el('p', 'legenda-vista tom-erro', estado.vault.erro));
  else {
    if (!estado.vault.notas.length) alvo.append(el('p', 'legenda-vista', 'vazio'));
    for (const n of estado.vault.notas.slice(0, 200)) {
      const d = el('details', 'nota');
      const s = el('summary', null, `${n.caminho} · ${n.bytes} bytes`);
      const corpo = el('div', 'nota-corpo');
      d.append(s, corpo);
      d.addEventListener('toggle', () => {
        if (!d.open || corpo.dataset.lido) return;
        corpo.dataset.lido = '1';
        corpo.textContent = 'Lendo…';
        notaDoVault(estado.gh, vault(), n.caminho).then((t) => { limpar(corpo); desenharMarkdown(corpo, t ?? '(nota não encontrada)'); }).catch((e) => { corpo.textContent = e.message; });
      });
      alvo.append(d);
    }
  }

  alvo.append(el('h2', 'subtitulo', 'CADERNO DO AGENTE'));
  alvo.append(el('p', 'legenda-vista', 'Leitura e escrita · fica só neste aparelho · o agente anota aqui quando uma investigação termina.'));
  const notas = caderno.listar();
  if (!notas.length) alvo.append(el('p', 'legenda-vista', 'vazio'));
  for (const n of notas) {
    const d = el('details', 'nota');
    d.append(el('summary', null, `${n.caminho} · ${n.conteudo.length} caracteres · ${diaHora(n.atualizada)}`));
    d.append(desenharMarkdown(el('div', 'nota-corpo'), n.conteudo));
    alvo.append(d);
  }
  const versoes = caderno.dados().versoes;
  if (versoes.length) {
    const d = el('details', 'nota');
    d.append(el('summary', null, `histórico de versões · ${versoes.length}`));
    const t = el('table', 'tabela');
    const cab = el('tr');
    for (const c of ['quando', 'operação', 'caminho', 'sessão']) cab.append(el('th', null, c));
    t.append(cab);
    for (const v of versoes) {
      const tr = el('tr');
      for (const c of [diaHora(v.quando), v.operacao, v.caminho, (v.sessao ?? '').slice(-6)]) tr.append(el('td', null, c));
      t.append(tr);
    }
    d.append(t);
    alvo.append(d);
  }
}

// ---------- Agente SRE ----------

function contextoDasFerramentas(sessao = null) {
  return {
    doc: estado.doc, sessoes: estado.aoVivo, dono: dono(), gh: estado.gh, vault: vault(), merges: estado.merges?.lista ?? null,
    // No exemplo os horários são os do documento (de dias atrás): a janela das ferramentas conta a partir dele.
    agora: () => (estado.exemplo && estado.doc?.geradoEm ? Date.parse(estado.doc.geradoEm) : Date.now()),
    caderno: { listar: () => caderno.listar(), ler: (c) => caderno.ler(c), gravar: (c, t) => { caderno.gravar(c, t, sessao?.id ?? null); if (estado.vista === 'memoria') desenharVista(true); } },
    saidas: { gravar: (nome, texto) => { if (!sessao) return; sessao.saidas = [...(sessao.saidas ?? []).filter((s) => s.nome !== nome), { nome, texto, criadoEm: Date.now() }]; desenharSaidas(); } },
  };
}

function novaSessao() {
  const id = `sre_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
  return { id, criadaEm: Date.now(), atualizadaEm: Date.now(), titulo: '', estado: 'ociosa', modeloComandante: MODOS_COMANDANTE[modoComandante()].modelo, conselheiro: MODOS_COMANDANTE[modoComandante()].conselheiro, modeloInvestigador: modeloInvestigador(),
    mensagens: [], historico: [], linhas: [], uso: {}, saidas: [] };
}

async function carregarSessoes() {
  estado.sessoes = await banco.listar();
  const escolhida = estado.sessoes.find((s) => s.id === guardado(CHAVES.sessao)) ?? estado.sessoes[0] ?? null;
  estado.sessao = escolhida;
  desenharAgente();
}

const rotuloDaSessao = (s) => `${new Date(s.criadaEm).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' })} · ${s.estado} · ${s.titulo ? s.titulo.slice(0, 40) : s.id.slice(-6)}`;

function desenharAgente() {
  const chave = guardado(CHAVES.chave);
  const online = chaveValida(chave);
  $('agente-offline').hidden = online;
  $('agente-on').hidden = !online;
  if (!online) return;
  const sel = limpar($('sessao'));
  for (const s of estado.sessoes) { const o = el('option', null, rotuloDaSessao(s)); o.value = s.id; sel.append(o); }
  if (!estado.sessoes.length) { const o = el('option', null, 'sem sessões'); o.value = ''; sel.append(o); }
  sel.value = estado.sessao?.id ?? '';
  sel.disabled = !estado.sessoes.length || Boolean(estado.rodando);
  $('apagar-sessao').disabled = !estado.sessao || Boolean(estado.rodando);
  $('nova-sessao').disabled = Boolean(estado.rodando);
  const r = limpar($('recursos'));
  const s = estado.sessao;
  const modoAtual = MODOS_COMANDANTE[modoComandante()];
  const nomeComandante = s ? `${MODELOS[s.modeloComandante].nome}${s.conselheiro ? ` com conselheiro ${MODELOS[s.conselheiro].nome}` : ''}` : modoAtual.nome;
  for (const [k, v] of [['comandante', nomeComandante], ['investigadores', MODELOS[s?.modeloInvestigador ?? modeloInvestigador()].nome],
    ['chave', `${chave.slice(0, 10)}…${chave.slice(-4)}`], ['dados', estado.exemplo ? 'exemplo' : `${dono()} · ao vivo`], ['sessão', s?.id ?? '—']]) {
    const linha = el('div', 'recurso');
    linha.append(el('span', 'k', k), el('code', null, v));
    r.append(linha);
  }
  r.append(el('p', 'legenda-vista', 'As sessões ficam neste navegador (IndexedDB). A chave vai só para api.anthropic.com.'));
  desenharSaidas();
  desenharConversa();
  desenharLinhas();
  desenharUso();
  atualizarBotao();
}

function desenharSaidas() {
  const alvo = limpar($('saidas'));
  for (const s of estado.sessao?.saidas ?? []) {
    const a = el('a', 'botao-download', `⤓ ${s.nome} · ${Math.max(1, Math.round(s.texto.length / 1024))} KB`);
    a.href = URL.createObjectURL(new Blob([s.texto], { type: 'text/markdown;charset=utf-8' }));
    a.download = s.nome;
    alvo.append(a);
  }
}

function desenharConversa() {
  const alvo = limpar($('conversa'));
  const s = estado.sessao;
  if (!s || !s.historico.length) {
    const vazio = el('div', 'conversa-vazia');
    vazio.append(el('p', null, s ? 'Sessão nova. Tente:' : 'Nenhuma sessão. Escreva uma pergunta para começar uma, ou toque em +.'));
    for (const sug of SUGESTOES) {
      const b = el('button', 'sugestao', sug);
      b.type = 'button';
      b.addEventListener('click', () => { $('texto').value = sug; $('texto').focus(); });
      vazio.append(b);
    }
    alvo.append(vazio);
    return;
  }
  for (const [i, msg] of s.historico.entries()) alvo.append(desenharMensagem(msg, i));
  alvo.scrollTop = alvo.scrollHeight;
}

function desenharMensagem(msg, indice) {
  const caixa = el('div', `msg ${msg.papel}`);
  caixa.dataset.indice = String(indice);
  if (msg.papel === 'usuario') { caixa.append(el('div', 'msg-texto', msg.texto)); return caixa; }
  for (const p of msg.partes) {
    if (p.tipo === 'texto' && p.texto.trim()) caixa.append(desenharMarkdown(el('div', 'msg-md'), p.texto));
    else if (p.tipo === 'progresso' && p.texto.trim()) caixa.append(el('div', 'msg-progresso', p.texto.trim()));
    else if (p.tipo === 'aviso') caixa.append(el('div', 'msg-aviso', p.texto));
    else if (p.tipo === 'conselheiro') caixa.append(el('div', 'msg-conselheiro', p.texto));
    else if (p.tipo === 'ferramenta') caixa.append(caixaDeFerramenta(p));
  }
  if (msg.rodando) caixa.append(el('div', 'msg-digitando', '…'));
  return caixa;
}

function caixaDeFerramenta(p) {
  const d = el('details', `ferramenta ${p.estado}`);
  d.open = estado.abertos.has(p.id);
  d.addEventListener('toggle', () => { if (d.open) estado.abertos.add(p.id); else estado.abertos.delete(p.id); });
  const s = el('summary');
  s.append(el('span', `dot ${p.estado === 'rodando' ? 'rodando' : p.estado === 'erro' ? 'falhou' : 'ok'}`), document.createTextNode(` ${p.nome === 'delegar_investigacoes' ? 'multiagente' : 'local'} · ${p.nome}`));
  d.append(s);
  if (p.entrada !== undefined) { d.append(el('div', 'rotulo', 'entrada')); d.append(el('pre', null, JSON.stringify(p.entrada, null, 1) === '{}' ? '(nenhuma)' : JSON.stringify(p.entrada, null, 1))); }
  if (p.resultado !== undefined) { d.append(el('div', 'rotulo', 'resultado')); d.append(el('pre', null, String(p.resultado).slice(0, 1500) || '(vazio)')); }
  return d;
}

// Redesenha só a última mensagem, no máximo uma vez por quadro, durante o streaming.
let quadroPendente = false;
function redesenharUltima() {
  if (quadroPendente) return;
  quadroPendente = true;
  requestAnimationFrame(() => {
    quadroPendente = false;
    const s = estado.sessao;
    const alvo = $('conversa');
    if (!s || !s.historico.length) return;
    const i = s.historico.length - 1;
    const atual = alvo.querySelector(`.msg[data-indice="${i}"]`);
    const perto = alvo.scrollHeight - alvo.scrollTop - alvo.clientHeight < 80;
    const novo = desenharMensagem(s.historico[i], i);
    if (atual) atual.replaceWith(novo); else { alvo.querySelector('.conversa-vazia')?.remove(); alvo.append(novo); }
    if (perto) alvo.scrollTop = alvo.scrollHeight;
  });
}

const ROTULOS_CHIP = { obter_metrica: (e) => `${e.projeto ?? ''} ${e.metrica ?? ''}`.trim(), obter_diff: (e) => `diff #${e.numero ?? '?'}`, listar_merges: () => 'merges', listar_paginas: () => 'páginas',
  ler_eventos: (e) => `eventos${e.projeto ? ` ${e.projeto}` : ''}`, ler_issue: (e) => `#${e.numero ?? '?'}`, ler_memoria: () => 'vault', ler_caderno: () => 'caderno', ler_runbook: () => 'runbook' };
const TIPO_CHIP = { obter_metrica: 'metric', obter_diff: 'diff', listar_merges: 'deploy', ler_issue: 'diff' };

function causaRaiz(relatorio) {
  const plano = String(relatorio ?? '').replace(/[*`>#]/g, '');
  const m = /causa raiz\s*:?\s*(.+)/i.exec(plano);
  const linha = (m ? m[1] : plano).trim().split('\n')[0] ?? '';
  return linha.length > 170 ? `${linha.slice(0, 169)}…` : linha;
}

function desenharLinhas() {
  const alvo = limpar($('linhas'));
  const linhas = estado.sessao?.linhas ?? [];
  if (!linhas.length) return;
  const rodando = linhas.some((l) => l.estado === 'rodando');
  alvo.append(el('div', 'lanes-title', `${linhas.length} INVESTIGADORES · ${rodando ? 'trabalhando em paralelo' : 'rodaram em paralelo'}`));
  const grade = el('div', 'lanes');
  for (const l of linhas) {
    const pagina = paginasAbertas(estado.doc ?? {}).find((p) => p.id === l.pagina);
    const lane = el('div', `lane ${pagina?.severidade === 'critica' ? 'critical' : 'high'} ${l.estado === 'rodando' ? 'running' : 'done'}`);
    const cab = el('div', 'lane-head');
    cab.append(el('span', 'lane-id', l.pagina), el('span', 'lane-svc', pagina?.sinal ?? MODELOS[l.modelo]?.nome ?? ''));
    lane.append(cab);
    const st = el('div', `lane-state${l.estado === 'rodando' ? '' : ' done'}`);
    if (l.estado === 'rodando') {
      st.append(el('span', 'dot rodando'), document.createTextNode('investigando · '));
      const c = el('span', 'cronometro');
      c.dataset.desde = new Date(l.inicio).toISOString();
      c.textContent = formatarDecorrido(Date.now() - l.inicio);
      st.append(c);
    } else st.textContent = `${l.estado === 'concluiu' ? '✓ reportou' : l.estado === 'recusou' ? '✕ recusou' : '✕ falhou'} · ${formatarDecorrido((l.fim ?? Date.now()) - l.inicio)}`;
    lane.append(st);
    const chips = el('div', 'chips');
    const vistos = [...new Set(l.chamadas.map((c) => `${c.tipo}|${c.rotulo}`))];
    for (const c of vistos.slice(0, 9)) { const [tipo, rotulo] = c.split('|'); chips.append(el('span', `chip ${tipo}`, rotulo)); }
    if (vistos.length > 9) chips.append(el('span', 'chip more', `+${vistos.length - 9}`));
    if (!vistos.length) chips.append(el('span', 'lane-foot', 'briefing recebido, começando…'));
    lane.append(chips);
    if (l.estado !== 'rodando') {
      const res = el('div', 'lane-result');
      res.append(el('span', 'k', 'CAUSA RAIZ'), document.createTextNode(causaRaiz(l.relatorio)));
      lane.append(res, el('div', 'lane-foot', `${l.chamadas.length} consultas${l.uso ? ` · ${milhares(l.uso.saida)} tokens de saída` : ''}`));
    } else lane.append(el('div', 'lane-foot', 'no próprio contexto, com as mesmas ferramentas'));
    grade.append(lane);
  }
  alvo.append(grade);
  if (!rodando) {
    const d = el('details', 'relatorios');
    d.append(el('summary', null, 'relatórios completos dos investigadores'));
    for (const l of linhas) { d.append(el('h4', null, l.pagina)); desenharMarkdown(d, l.relatorio || '_sem relatório_'); }
    alvo.append(d);
  }
  // Tabela de threads: comandante e investigadores, modelo, situação, tempo e tokens.
  const t = el('table', 'tabela threads');
  const cab = el('tr');
  for (const c of ['thread', 'agente', 'modelo', 'situação', 'tempo', 'tokens de saída']) cab.append(el('th', null, c));
  t.append(cab);
  for (const l of linhas) {
    const tr = el('tr');
    for (const c of [l.id.slice(-6), 'investigador', MODELOS[l.modelo]?.nome ?? l.modelo ?? '', l.estado, formatarDecorrido((l.fim ?? Date.now()) - l.inicio), l.uso ? milhares(l.uso.saida) : '—']) tr.append(el('td', null, c));
    t.append(tr);
  }
  const d2 = el('details', 'relatorios');
  d2.append(el('summary', null, `threads · ${linhas.length + 1} · agente, modelo, tempo, tokens`));
  const tr0 = el('tr');
  const s = estado.sessao;
  for (const c of ['principal', 'comandante', MODELOS[s.modeloComandante]?.nome ?? '', estado.rodando ? 'rodando' : 'ociosa', '—', s.uso[s.modeloComandante] ? milhares(s.uso[s.modeloComandante].saida) : '—']) tr0.append(el('td', null, c));
  cab.after(tr0);
  d2.append(t);
  alvo.append(d2);
}

function desenharUso() {
  const s = estado.sessao;
  const alvo = $('uso');
  if (!s || !Object.keys(s.uso).length) { alvo.textContent = ''; return; }
  let total = 0;
  const partes = Object.entries(s.uso).map(([modelo, u]) => {
    total += custo(modelo, u);
    return `${MODELOS[modelo]?.nome ?? modelo}: ${milhares(u.entrada + u.cacheLeitura + u.cacheEscrita)} entrada (${milhares(u.cacheLeitura)} do cache), ${milhares(u.saida)} saída`;
  });
  alvo.textContent = `${partes.join(' · ')} · ≈ ${dolares(total)}`;
}

function atualizarBotao() {
  const b = $('enviar');
  b.textContent = estado.rodando ? 'Parar' : 'Enviar';
  b.classList.toggle('parar', Boolean(estado.rodando));
  $('texto').disabled = Boolean(estado.rodando);
}

let gravacaoPendente = null;
function gravarSessaoLogo(s) {
  clearTimeout(gravacaoPendente);
  gravacaoPendente = setTimeout(() => banco.salvar(s), 800);
}

async function perguntar(texto) {
  if (estado.rodando || !texto.trim()) return;
  const chave = guardado(CHAVES.chave);
  if (!chaveValida(chave) || !estado.doc) return;
  if (!estado.sessao) {
    estado.sessao = novaSessao();
    estado.sessoes.unshift(estado.sessao);
    guardar(CHAVES.sessao, estado.sessao.id);
  }
  const s = estado.sessao;
  s.titulo ||= texto.trim().slice(0, 60);
  s.estado = 'rodando';
  s.historico.push({ papel: 'usuario', texto: texto.trim() });
  const resposta = { papel: 'agente', partes: [], rodando: true };
  s.historico.push(resposta);
  acrescentarUsuario(s.mensagens, [{ type: 'text', text: texto.trim() }]);
  const controle = new AbortController();
  const apagamentos = estado.apagamentos;
  estado.rodando = { controle, sessao: s.id };
  desenharAgente();

  const ctx = contextoDasFerramentas(s);
  const parteAtual = (tipo) => { const ult = resposta.partes.at(-1); if (ult?.tipo === tipo) return ult; const nova = { tipo, texto: '' }; resposta.partes.push(nova); return nova; };
  const somar = (modelo, uso) => { if (uso) s.uso[modelo] = somarUso(s.uso[modelo], uso); desenharUso(); };

  const eventoDaThread = (ev) => {
    const linha = (id) => s.linhas.find((l) => l.id === id);
    if (ev.tipo === 'thread-inicio') s.linhas.push({ id: ev.id, pagina: ev.pagina, briefing: ev.briefing, inicio: ev.inicio, fim: null, estado: 'rodando', chamadas: [], relatorio: '', uso: null, modelo: s.modeloInvestigador });
    else if (ev.tipo === 'thread-fim') Object.assign(linha(ev.id) ?? {}, { estado: ev.estado, relatorio: ev.relatorio, fim: ev.fim, uso: ev.uso ?? null, modelo: ev.modelo ?? s.modeloInvestigador });
    else if (ev.tipo === 'ferramenta-fim' && ev.thread) linha(ev.thread)?.chamadas.push({ tipo: TIPO_CHIP[ev.nome] ?? 'outro', rotulo: (ROTULOS_CHIP[ev.nome] ?? (() => ev.nome))(ev.entrada ?? {}) });
    else if (ev.tipo === 'uso' && ev.thread) { somar(ev.modelo, ev.uso); return; }
    else return; // texto e progresso dos investigadores não aparecem na conversa
    desenharLinhas();
    gravarSessaoLogo(s);
  };

  try {
    const r = await conduzirSre({
      chave, comandante: { modelo: s.modeloComandante, conselheiro: s.conselheiro ?? null }, investigador: s.modeloInvestigador, ctx, mensagens: s.mensagens, sinal: controle.signal,
      aoEventoThread: eventoDaThread,
      antesDeDelegar: () => { s.linhas = []; },
      aoEvento: (ev) => {
        if (ev.tipo === 'texto-novo') resposta.partes.push({ tipo: 'texto', texto: '' });
        else if (ev.tipo === 'texto') parteAtual('texto').texto += ev.texto;
        else if (ev.tipo === 'progresso') parteAtual('progresso').texto += ev.texto;
        else if (ev.tipo === 'ferramenta-inicio') resposta.partes.push({ tipo: 'ferramenta', id: ev.id, nome: ev.nome, estado: 'rodando' });
        else if (ev.tipo === 'ferramenta-fim') Object.assign(resposta.partes.find((p) => p.id === ev.id) ?? {}, { entrada: ev.entrada, resultado: ev.resultado, estado: ev.erro ? 'erro' : 'ok' });
        else if (ev.tipo === 'uso') somar(ev.modelo, ev.uso);
        else if (ev.tipo === 'recusa') resposta.partes.push({ tipo: 'aviso', texto: `O modelo recusou esta resposta${ev.detalhes?.category ? ` (${ev.detalhes.category})` : ''}. Reformule a pergunta.` });
        else if (ev.tipo === 'aviso') resposta.partes.push({ tipo: 'aviso', texto: ev.texto });
        else if (ev.tipo === 'conselheiro') resposta.partes.push({ tipo: 'conselheiro', texto: `consultou o conselheiro (${MODELOS[ev.modelo]?.nome ?? 'conselheiro'})` });
        if (ev.tipo !== 'uso' && ev.tipo !== 'pedido') redesenharUltima();
      },
    });
    s.estado = r.fim === 'recusa' ? 'recusou' : 'ociosa';
  } catch (e) {
    const cancelado = e instanceof ErroClaude && e.codigo === 'cancelado';
    resposta.partes.push({ tipo: 'aviso', texto: cancelado ? 'Interrompido.' : e instanceof ErroClaude ? e.message : `Falhou: ${e?.message ?? 'erro desconhecido'}` });
    for (const p of resposta.partes) if (p.tipo === 'ferramenta' && p.estado === 'rodando') p.estado = 'erro';
    for (const l of s.linhas) if (l.estado === 'rodando') Object.assign(l, { estado: 'falhou', fim: Date.now(), relatorio: l.relatorio || 'Interrompido.' });
    s.estado = cancelado ? 'interrompida' : 'erro';
  } finally {
    resposta.rodando = false;
    s.atualizadaEm = Date.now();
    estado.rodando = null;
    clearTimeout(gravacaoPendente);
    desenharAgente(); // o botão volta a "Enviar" mesmo se a gravação falhar
    // Apagadas as sessões no meio da resposta: esta não volta para o aparelho.
    if (apagamentos === estado.apagamentos) await banco.salvar(s).catch(() => { /* sem armazenamento */ });
  }
}

// ---------- Configurações ----------

function abrirConfig() {
  const d = $('config');
  $('campo-chave').value = guardado(CHAVES.chave) ?? '';
  const modos = limpar($('campo-modo'));
  for (const [id, modo] of Object.entries(MODOS_COMANDANTE)) { const o = el('option', null, modo.nome); o.value = id; modos.append(o); }
  modos.value = modoComandante();
  const investigadores = limpar($('campo-investigador'));
  for (const [m, info] of Object.entries(MODELOS)) { const o = el('option', null, `${info.nome} · US$ ${info.entrada}/${info.saida} por mi`); o.value = m; investigadores.append(o); }
  investigadores.value = modeloInvestigador();
  $('campo-token').value = guardado(CHAVES.token) ?? '';
  $('campo-dono').value = dono();
  $('campo-repos').value = guardado(CHAVES.repos) ?? '';
  $('erro-config').textContent = '';
  d.showModal();
}

function salvarConfig(evento) {
  evento.preventDefault();
  const chave = $('campo-chave').value.trim();
  const token = $('campo-token').value.trim();
  if (chave && !chaveValida(chave)) { $('erro-config').textContent = 'A chave da Anthropic começa com sk-ant-.'; return; }
  if (token && !token.startsWith('github_pat_')) { $('erro-config').textContent = 'Use um token fine-grained do GitHub (começa com github_pat_), só leitura.'; return; }
  const dadosMudaram = token !== (guardado(CHAVES.token) ?? '') || $('campo-dono').value.trim() !== dono() || $('campo-repos').value.trim() !== (guardado(CHAVES.repos) ?? '');
  if (chave) guardar(CHAVES.chave, chave); else esquecer(CHAVES.chave);
  guardar(CHAVES.modo, $('campo-modo').value);
  guardar(CHAVES.investigador, $('campo-investigador').value);
  if (token) guardar(CHAVES.token, token); else esquecer(CHAVES.token);
  if ($('campo-dono').value.trim()) guardar(CHAVES.dono, $('campo-dono').value.trim());
  guardar(CHAVES.repos, $('campo-repos').value.trim());
  $('config').close();
  if (dadosMudaram) { cacheGuardado.apagar(); novaFonte(); carregar({ completo: true }); }
  desenharAgente();
}

async function apagarChaves() {
  // Para o agente antes de apagar: ele não segue gastando com a chave nem regrava a sessão apagada.
  estado.apagamentos += 1;
  estado.rodando?.controle.abort();
  clearTimeout(gravacaoPendente);
  esquecer(CHAVES.chave);
  esquecer(CHAVES.caderno);
  esquecer(CHAVES.sessao);
  await banco.apagarTudo();
  estado.sessoes = [];
  estado.sessao = null;
  $('config').close();
  desenharAgente();
  desenharVista(true);
}

// ---------- Início ----------

function ligar() {
  for (const a of document.querySelectorAll('[data-aba]')) a.addEventListener('click', () => { /* o hash troca a vista */ });
  window.addEventListener('hashchange', trocarVista);
  $('abrir-config').addEventListener('click', abrirConfig);
  $('ligar-agente').addEventListener('click', abrirConfig);
  $('form-config').addEventListener('submit', salvarConfig);
  $('cancelar-config').addEventListener('click', () => $('config').close());
  $('apagar-chaves').addEventListener('click', apagarChaves);
  $('atualizar').addEventListener('click', () => { estado.merges = null; carregar({ completo: true }); lerVivo(); });
  $('pergunta').addEventListener('submit', (e) => {
    e.preventDefault();
    if (estado.rodando) { estado.rodando.controle.abort(); return; }
    const t = $('texto').value;
    $('texto').value = '';
    perguntar(t);
  });
  $('texto').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('pergunta').requestSubmit(); } });
  $('nova-sessao').addEventListener('click', async () => {
    const s = novaSessao();
    await banco.salvar(s);
    estado.sessoes.unshift(s);
    estado.sessao = s;
    guardar(CHAVES.sessao, s.id);
    desenharAgente();
    $('texto').focus();
  });
  $('apagar-sessao').addEventListener('click', async () => {
    if (!estado.sessao) return;
    await banco.apagar(estado.sessao.id);
    estado.sessoes = estado.sessoes.filter((s) => s.id !== estado.sessao.id);
    estado.sessao = estado.sessoes[0] ?? null;
    if (estado.sessao) guardar(CHAVES.sessao, estado.sessao.id); else esquecer(CHAVES.sessao);
    desenharAgente();
  });
  $('sessao').addEventListener('change', () => {
    estado.sessao = estado.sessoes.find((s) => s.id === $('sessao').value) ?? null;
    if (estado.sessao) guardar(CHAVES.sessao, estado.sessao.id);
    desenharAgente();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) { clearTimeout(temporizador); clearTimeout(temporizadorVivo); temporizadorVivo = null; guardarCache({ agora: true }); return; }
    carregar();
    lerVivo();
  });
  // Cronômetros: andam a cada segundo no aparelho, sem pedir nada à rede.
  setInterval(() => {
    for (const no of document.querySelectorAll('[data-desde]')) {
      const t = Date.parse(no.dataset.desde);
      if (Number.isFinite(t)) no.textContent = formatarDecorrido(Date.now() - t);
    }
  }, 1000);
}

function registrarServiceWorker() {
  if (!('serviceWorker' in navigator)) return;
  let endereco = 'sw.js';
  try {
    const politica = window.trustedTypes?.createPolicy('sre', { createScriptURL: (u) => { if (u !== 'sw.js') throw new TypeError('script não permitido'); return u; } });
    if (politica) endereco = politica.createScriptURL('sw.js');
  } catch { /* sem Trusted Types */ }
  navigator.serviceWorker.register(endereco, { scope: './' }).catch(() => { /* sw.js ainda não publicado */ });
}

ligar();
trocarVista();
novaFonte();
carregar();
carregarSessoes();
registrarServiceWorker();
