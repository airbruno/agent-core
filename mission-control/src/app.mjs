// Tela do Mission Control: lê o GitHub ao vivo (ou o exemplo, sem token), calcula
// no aparelho e desenha o escopo escolhido. Só leitura. A lógica de dados está em
// dados.mjs (visão), vivo.mjs (fonte ao vivo), coletar.mjs, calcular.mjs e github.mjs.
// Regras de segurança: dado do GitHub só entra por textContent; link só para
// https://github.com/; o token nunca vai para URL, console ou DOM.

import { validar, listarEscopos, montarEscopo, lerExemplo, formatarData } from './dados.mjs';
import { criarFonte, listaDeRepos } from './vivo.mjs';

const CHAVES = { token: 'mc.token', dono: 'mc.dono', repos: 'mc.repos', intervalo: 'mc.intervalo', ultimo: 'mc.ultimo', escopo: 'mc.escopo', definicoes: 'mc.definicoes' };
const CHAVES_ANTIGAS = ['mc.repo', 'mc.caminho']; // do tempo do repositório de dados
const PADRAO = { dono: 'airbruno', repos: '', intervalo: 30 };
const INTERVALOS = [15, 30, 60]; // segundos entre leituras
const EXEMPLO = 'exemplo/metricas.json';
const PREFIXO_LINK = 'https://github.com/';
const ESPERA_MAXIMA_MS = 300_000;   // teto do recuo quando a rede falha
const LIMITE_BAIXO = 300;           // chamadas restantes abaixo disso: espaça as leituras

// ---------- Armazenamento (pode falhar em aba privada) ----------

function guardado(chave) {
  try { return localStorage.getItem(chave); } catch { return null; }
}
function guardar(chave, valor) {
  try { localStorage.setItem(chave, valor); return true; } catch { return false; }
}
function apagarTudo() {
  try {
    const chaves = [];
    for (let i = 0; i < localStorage.length; i += 1) {
      const k = localStorage.key(i);
      if (k && k.startsWith('mc.')) chaves.push(k);
    }
    chaves.forEach((k) => localStorage.removeItem(k));
  } catch { /* sem armazenamento, nada a apagar */ }
}
function lerUltimo() {
  try {
    const u = JSON.parse(guardado(CHAVES.ultimo) ?? 'null');
    if (!u || typeof u !== 'object' || typeof u.lidoEm !== 'string' || u.fonte !== 'vivo') return null;
    if (validar(u.doc).length) return null;
    return u;
  } catch { return null; }
}

// ---------- DOM ----------

const $ = (id) => document.getElementById(id);

// "há 7 h" e "2 dias" não se partem entre o número e a unidade.
const semQuebra = (texto) => String(texto)
  .replace(/(\d) (h|min|dias?)(?![\p{L}\d])/gu, '$1\u00A0$2')
  .replace(/(^|[^\p{L}])(há) (?=\d)/giu, '$1$2\u00A0');

function el(tag, classe, texto) {
  const no = document.createElement(tag);
  if (classe) no.className = classe;
  if (texto !== undefined && texto !== null) no.textContent = semQuebra(texto);
  return no;
}

function limpar(no) {
  no.replaceChildren();
  return no;
}

// Devolve um <a> só para o GitHub; qualquer outro endereço vira texto simples.
function textoOuLink(texto, href, classe) {
  if (typeof href === 'string' && href.startsWith(PREFIXO_LINK)) {
    const a = el('a', classe, texto);
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    return a;
  }
  return el('span', null, texto);
}

const classeTom = (tom) => (tom === 'erro' ? 'tom-erro' : tom === 'atencao' ? 'tom-atencao' : 'tom-ok');

const NS_SVG = 'http://www.w3.org/2000/svg';

function svg(tag, atributos = {}) {
  const no = document.createElementNS(NS_SVG, tag);
  for (const [k, v] of Object.entries(atributos)) no.setAttribute(k, String(v));
  return no;
}

// Ícones de traço, desenhados aqui (sem imagem externa). Sempre decorativos: o texto ao lado diz o estado.
const ICONES = {
  ok: ['M20 6 9 17l-5-5'],
  atencao: ['M10 4v16', 'M14 4v16'],            // pausa: esperando você
  erro: ['M12 3 2 20h20L12 3z', 'M12 10v4', 'M12 17h.01'],
  sobe: ['M12 19V5', 'M5 12l7-7 7 7'],
  desce: ['M12 5v14', 'M19 12l-7 7-7-7'],
  igual: ['M5 12h14'],
};
function icone(nome, tamanho = 16) {
  const no = svg('svg', { viewBox: '0 0 24 24', width: tamanho, height: tamanho, fill: 'none', stroke: 'currentColor',
    'stroke-width': 2.2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true', class: 'icone' });
  for (const d of ICONES[nome] ?? []) no.append(svg('path', { d }));
  return no;
}

// ---------- Estado ----------

const estado = {
  doc: null,       // documento em tela
  lidoEm: null,    // quando o painel atualizou esse documento (ISO)
  aviso: null,     // { tipo: 'erro' | 'info', mensagem, extra, acao: 'config' | 'repetir' | null }
  carregando: false,
  situacao: 'exemplo', // exemplo | ao-vivo | pausado | reconectando | limite | parado
  ate: null,       // limite: instante em que a API volta
  escopo: escopoInicial(),
};
let geracao = 0;          // descarta respostas de leituras antigas
let chaveDoc = '';        // o documento sem a hora, para só redesenhar quando algo mudou
let fonte = null;         // fonte ao vivo (guarda os ETags entre as leituras)
let temporizador = null;
let falhas = 0;           // leituras seguidas com falha de rede
let ultimoUso = null;

function escopoDoHash() {
  try { return decodeURIComponent(location.hash.replace(/^#/, '')); } catch { return ''; }
}
function escopoInicial() {
  return escopoDoHash() || guardado(CHAVES.escopo) || 'geral';
}

// ---------- Configuração ----------

const dono = () => guardado(CHAVES.dono) || PADRAO.dono;
const repos = () => guardado(CHAVES.repos) ?? PADRAO.repos;
function intervaloMs() {
  const n = Number(guardado(CHAVES.intervalo));
  return (INTERVALOS.includes(n) ? n : PADRAO.intervalo) * 1000;
}

function novaFonte() {
  const token = guardado(CHAVES.token);
  fonte = token ? criarFonte({ token, dono: dono(), repos: listaDeRepos(repos()) }) : null;
  ultimoUso = null;
  falhas = 0;
}

const semHora = (doc) => JSON.stringify({ ...doc, geradoEm: null });

// ---------- Leitura ao vivo ----------

async function atualizar({ avisoSeDerCerto = null } = {}) {
  if (estado.carregando) return;
  const minha = ++geracao;
  estado.carregando = true;
  desenharCabecalho();

  const r = fonte ? await fonte.ler() : await lerExemplo(EXEMPLO);
  if (minha !== geracao) return; // as configurações mudaram no meio da leitura

  estado.carregando = false;
  if (r.ok) {
    falhas = 0;
    const mudou = !estado.doc || chaveDoc !== semHora(r.doc);
    estado.lidoEm = new Date().toISOString();
    estado.situacao = fonte ? 'ao-vivo' : 'exemplo';
    estado.ate = null;
    ultimoUso = r.uso ?? null;
    const avisos = r.avisos ?? [];
    estado.aviso = avisoSeDerCerto ?? (avisos.length
      ? { tipo: 'info', mensagem: `${avisos.length} ${avisos.length === 1 ? 'aviso' : 'avisos'} nos dados`, extra: avisos.slice(0, 2).join(' '), acao: null }
      : null);
    if (mudou) {
      estado.doc = r.doc;
      chaveDoc = semHora(r.doc);
      if (fonte) guardar(CHAVES.ultimo, JSON.stringify({ doc: r.doc, lidoEm: estado.lidoEm, fonte: 'vivo' }));
      desenhar();
    } else {
      desenharCabecalho();
      desenharAviso();
    }
    return;
  }

  // O último documento bom continua na tela: o que já está aberto, senão o guardado.
  const ultimo = estado.doc ? { doc: estado.doc, lidoEm: estado.lidoEm } : (fonte ? lerUltimo() : null);
  estado.doc = ultimo ? ultimo.doc : null;
  estado.lidoEm = ultimo ? ultimo.lidoEm : null;
  if (estado.doc) chaveDoc = semHora(estado.doc);
  const precisaConfig = fonte && (r.erro === 'token' || r.erro === 'caminho');
  estado.situacao = !fonte ? 'exemplo' : precisaConfig ? 'parado' : r.erro === 'limite' ? 'limite' : 'reconectando';
  estado.ate = r.erro === 'limite' ? r.ate ?? null : null;
  if (r.erro === 'rede' || r.erro === 'formato' || r.erro === 'esquema') falhas += 1;
  estado.aviso = {
    tipo: 'erro',
    mensagem: r.mensagem,
    extra: ultimo && ultimo.lidoEm ? `Mostrando a última leitura de ${formatarData(ultimo.lidoEm)}.` : '',
    acao: precisaConfig ? 'config' : 'repetir',
  };
  desenhar();
}

// Espera até a próxima leitura; null = não ler sozinho (sem token ou configuração a corrigir).
function proximaEspera() {
  if (!fonte || estado.situacao === 'parado') return null;
  const base = intervaloMs();
  if (estado.situacao === 'limite') {
    const ate = estado.ate ? estado.ate - Date.now() + 1000 : 0;
    return Math.min(Math.max(ate, 60_000), 3_600_000);
  }
  if (falhas > 0) return Math.min(base * 2 ** falhas, ESPERA_MAXIMA_MS);
  if (ultimoUso && ultimoUso.restante !== null && ultimoUso.restante < LIMITE_BAIXO) return Math.max(base, 120_000);
  return base;
}

function agendar() {
  clearTimeout(temporizador);
  temporizador = null;
  if (document.visibilityState !== 'visible') return; // volta ao vivo ao reabrir a aba
  const espera = proximaEspera();
  if (espera !== null) temporizador = setTimeout(ciclo, espera);
}

async function ciclo() {
  clearTimeout(temporizador);
  temporizador = null;
  await atualizar();
  agendar();
}

function aoMudarVisibilidade() {
  if (document.visibilityState === 'visible') {
    if (fonte) ciclo(); // reabriu: atualiza já, depois segue no ritmo
  } else {
    clearTimeout(temporizador);
    temporizador = null;
    if (fonte && estado.situacao === 'ao-vivo') { estado.situacao = 'pausado'; desenharCabecalho(); }
  }
}

// ---------- Desenho ----------

function desenhar() {
  desenharCabecalho();
  desenharAviso();
  const conteudo = $('conteudo');
  const vazio = $('vazio');
  if (!estado.doc) {
    conteudo.hidden = true;
    vazio.hidden = false;
    $('vazio-texto').textContent = estado.carregando ? 'Lendo os dados…'
      : 'Sem dados para mostrar. Nenhuma leitura anterior está guardada neste aparelho.';
    return;
  }
  const v = montarEscopo(estado.doc, estado.escopo);
  vazio.hidden = true;
  conteudo.hidden = false;
  $('escopo-nome').textContent = v.nome;
  desenharQuebrou(v.quebrou);
  desenharResumo(v);
  desenharDependencia(v);
  desenharMetricas(v.grupos);
  desenharFeatures(v.features);
  desenharAgentes(v.agentes);
  desenharPrs(v.prs);
  desenharIssues(v.issues);
}

function contar(id, n) {
  const no = $(id);
  no.hidden = !(n > 0);
  no.textContent = String(n);
}

function desenharCabecalho() {
  const botao = $('btn-atualizar');
  botao.setAttribute('aria-disabled', String(estado.carregando));
  $('btn-atualizar-texto').textContent = estado.carregando ? 'Atualizando…' : 'Atualizar';

  const doc = estado.doc;
  $('selo-exemplo').hidden = !(doc && doc.exemplo === true);
  desenharSeloVivo();
  $('leitura').hidden = !doc;
  const nav = $('escopos');
  if (!doc) { limpar(nav); return; }

  const v = montarEscopo(doc, estado.escopo);
  $('gerado-em').textContent = v.geradoEm;
  $('bloco-gerado').hidden = !v.exemplo; // ao vivo, "gerado em" é a própria atualização
  $('ultima-leitura').textContent = v.exemplo ? formatarData(estado.lidoEm) : horaDe(estado.lidoEm);
  $('periodo').textContent = v.periodo;

  const focado = document.activeElement?.dataset?.escopo;
  limpar(nav);
  for (const e of listarEscopos(doc)) {
    const b = el('button', 'escopo', e.nome);
    b.type = 'button';
    b.dataset.escopo = e.id;
    b.setAttribute('aria-pressed', String(e.id === v.id));
    b.addEventListener('click', () => escolherEscopo(e.id));
    nav.append(b);
    if (focado === e.id) b.focus();
  }
}

const horaDe = (iso) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
};

const SELOS = {
  'ao-vivo': ['Ao vivo', 'ok'],
  'pausado': ['Pausado: aba em segundo plano', 'atencao'],
  'reconectando': ['Reconectando…', 'atencao'],
  'limite': ['Limite da API do GitHub', 'atencao'],
  'parado': ['Parado: confira as configurações', 'erro'],
};

function desenharSeloVivo() {
  const selo = $('selo-vivo');
  const def = fonte ? SELOS[estado.situacao] : null;
  selo.hidden = !def;
  if (!def) return;
  let texto = def[0];
  if (estado.situacao === 'limite' && estado.ate) texto += ` até ${horaDe(new Date(estado.ate).toISOString()).slice(0, 5)}`;
  selo.textContent = texto;
  selo.dataset.tom = def[1];
  selo.title = ultimoUso
    ? `Leituras: ${ultimoUso.requisicoes}, das quais ${ultimoUso.reaproveitadas} sem custo (nada mudou). Limite restante da API: ${ultimoUso.restante ?? 'desconhecido'}.`
    : '';
}

function desenharAviso() {
  const caixa = $('aviso');
  const a = estado.aviso;
  if (!a) { caixa.hidden = true; return; }
  caixa.hidden = false;
  caixa.classList.toggle('aviso-erro', a.tipo === 'erro');
  $('aviso-mensagem').textContent = a.mensagem;
  $('aviso-extra').textContent = a.extra ?? '';
  $('aviso-extra').hidden = !a.extra;
  const botao = $('aviso-acao');
  botao.hidden = !a.acao;
  botao.textContent = a.acao === 'config' ? 'Abrir configurações' : 'Tentar de novo';
  botao.dataset.acao = a.acao ?? '';
}

function semItens(no, texto, tom) {
  const p = el('p', tom ? `sem-itens sem-itens-${tom}` : 'sem-itens');
  if (tom === 'ok') p.append(icone('ok'));
  p.append(el('span', null, texto));
  no.append(p);
}

// ---------- 1. O que quebrou ----------

function desenharQuebrou(itens) {
  const no = limpar($('quebrou'));
  $('s-quebrou').classList.toggle('faixa-quebrou-ok', !itens.length);
  contar('quebrou-conta', itens.length);
  if (!itens.length) { semItens(no, 'Nada quebrado neste escopo.', 'ok'); return; }
  const lista = el('ul', 'alertas');
  for (const q of itens) {
    const li = el('li', 'alerta');
    const corpo = el('div', 'alerta-corpo');
    const titulo = el('div', 'item-titulo');
    titulo.append(textoOuLink(q.titulo, q.link));
    corpo.append(titulo, el('div', 'item-detalhe', `${q.projeto} · ${q.detalhe}`));
    li.append(icone('erro', 18), corpo);
    lista.append(li);
  }
  no.append(lista);
}

// ---------- Peças das métricas ----------

// Série diária (7 pontos) em linha fina com o último ponto marcado. Só o formato:
// o número, a variação e a faixa (mínimo e máximo) estão sempre em texto.
function sparkline(serie) {
  const pontos = serie.map((v, i) => [i, v]).filter(([, v]) => typeof v === 'number' && Number.isFinite(v));
  if (pontos.length < 3) return null;
  const valores = pontos.map(([, v]) => v);
  const min = Math.min(...valores);
  const faixa = Math.max(...valores) - min || 1;
  const L = 100; const A = 28; const margem = 4;
  const x = (i) => Number((margem + (i / Math.max(1, serie.length - 1)) * (L - 2 * margem)).toFixed(1));
  const y = (v) => Number((A - margem - ((v - min) / faixa) * (A - 2 * margem)).toFixed(1));
  const xy = pontos.map(([i, v]) => [x(i), y(v)]);
  const no = svg('svg', { viewBox: `0 0 ${L} ${A}`, preserveAspectRatio: 'none', class: 'spark', 'aria-hidden': 'true', focusable: 'false' });
  const caminho = xy.map(([px, py]) => `${px},${py}`).join(' ');
  const [x0] = xy[0]; const [xn, yn] = xy[xy.length - 1];
  no.append(
    svg('polygon', { class: 'spark-area', points: `${x0},${A} ${caminho} ${xn},${A}` }),
    svg('polyline', { class: 'spark-linha', points: caminho }),
    // Ponto final: traço de comprimento zero com ponta redonda, para não deformar com a largura.
    svg('line', { class: 'spark-ponto', x1: xn, y1: yn, x2: xn, y2: yn }),
  );
  return no;
}

// Barra de proporção (0 a 1). `segmentos`: [{ fracao, classe }]; o resto é a trilha.
function barraProporcao(segmentos) {
  const no = svg('svg', { viewBox: '0 0 100 6', preserveAspectRatio: 'none', class: 'medidor', 'aria-hidden': 'true', focusable: 'false' });
  no.append(svg('rect', { class: 'medidor-trilha', x: 0, y: 0, width: 100, height: 6 }));
  let inicio = 0;
  for (const s of segmentos) {
    const largura = Math.max(0, Math.min(100 - inicio, (Number(s.fracao) || 0) * 100));
    if (largura > 0) no.append(svg('rect', { class: s.classe, x: Number(inicio.toFixed(2)), y: 0, width: Number(largura.toFixed(2)), height: 6 }));
    inicio += largura;
  }
  return no;
}

// "2,6 dias" vira número grande e unidade pequena; "62%" fica inteiro.
function valorEmPartes(texto, classe) {
  const no = el('div', classe);
  for (const parte of String(texto).split(' ')) {
    const ehNumero = /^[\d.,]+%?$/.test(parte);
    if (no.childNodes.length) no.append(' ');
    no.append(ehNumero ? el('span', 'num', parte) : el('span', 'unidade', parte));
  }
  return no;
}

// Variação contra a semana anterior: seta, percentual e o valor de antes. A cor segue
// a direção que é melhor para a métrica; a seta e o texto dizem o mesmo sem cor.
function variacao(c) {
  if (!c.tendencia) return null;
  const t = c.tendencia;
  const sobe = t.curto.startsWith('▲');
  const desce = t.curto.startsWith('▼');
  const no = el('div', `variacao variacao-${t.tom}`);
  const selo = el('span', 'variacao-selo');
  selo.append(icone(sobe ? 'sobe' : desce ? 'desce' : 'igual', 12), el('span', null, t.curto.replace(/^[▲▼] /, '')));
  no.append(selo);
  const leitor = sobe ? 'subiu ' : desce ? 'caiu ' : '';
  selo.prepend(el('span', 'so-leitor', leitor));
  no.append(el('span', 'variacao-antes', c.anterior ? `antes ${c.anterior}` : 'vs semana anterior'));
  no.title = t.texto;
  return no;
}

function listaDetalhe(detalhe) {
  const dl = el('dl', 'detalhe');
  for (const d of detalhe) {
    const linha = el('div');
    linha.append(el('dt', null, d.rotulo), el('dd', null, d.valor));
    dl.append(linha);
  }
  return dl;
}

// Célula de métrica dos grupos: rótulo, valor, p90, variação, sparkline e detalhe.
function celula(c, { medidor = false } = {}) {
  const li = el('li', 'celula');
  li.dataset.metrica = c.id;
  li.append(el('div', 'celula-rotulo', c.rotulo));
  if (c.semDados) {
    li.classList.add('celula-sem-dados');
    li.append(el('div', 'celula-vazio', 'sem dados'));
  } else {
    const linha = el('div', 'celula-linha');
    linha.append(valorEmPartes(c.valor, 'celula-valor'));
    const spark = sparkline(c.serie);
    if (spark) {
      const caixa = el('div', 'celula-spark');
      if (c.faixa) caixa.title = c.faixa;
      caixa.append(spark);
      linha.append(caixa);
    }
    li.append(linha);
    if (medidor && c.fracao && c.numero !== null) li.append(barraProporcao([{ fracao: c.numero, classe: 'medidor-valor' }]));
    const v = variacao(c);
    if (c.p90 || v) {
      const meta = el('div', 'celula-meta');
      if (c.p90) meta.append(el('div', 'p90', c.p90));
      if (v) meta.append(v);
      li.append(meta);
    }
  }
  // A definição só aparece quando diz algo além do rótulo.
  if (c.nota && c.nota.toLowerCase() !== c.rotulo.toLowerCase()) li.append(el('div', 'nota', c.nota));
  if (c.detalhe.length) {
    li.classList.add('celula-com-detalhe');
    li.append(listaDetalhe(c.detalhe));
  }
  return li;
}

// ---------- 2. Resumo ----------

function estadoFluxo(no, d) {
  limpar(no);
  no.dataset.tom = d.tom;
  no.append(icone(d.tom, 18), el('strong', 'estado-fluxo-titulo', d.titulo));
  if (d.texto) no.append(el('span', 'estado-fluxo-texto', d.texto));
}

function desenharResumo(v) {
  $('resumo-periodo').textContent = `Últimos 7 dias, ${v.periodo}, contra a semana anterior`;
  estadoFluxo($('resumo-estado'), v.dependencia);
  const lista = limpar($('resumo'));
  for (const c of v.resumo) {
    const li = el('li', 'kpi');
    li.dataset.metrica = c.id;
    li.append(el('div', 'kpi-rotulo', c.rotulo));
    if (c.semDados) {
      li.classList.add('kpi-sem-dados');
      li.append(el('div', 'celula-vazio', 'sem dados'));
    } else {
      const linha = el('div', 'kpi-linha');
      linha.append(valorEmPartes(c.valor, 'kpi-valor'));
      if (c.p90) linha.append(el('div', 'p90', c.p90));
      li.append(linha);
      const variou = variacao(c);
      if (variou) li.append(variou);
      else li.append(el('div', 'variacao variacao-neutro', 'estado de agora'));
      const spark = sparkline(c.serie);
      const pe = el('div', 'kpi-pe');
      if (spark) { if (c.faixa) pe.title = c.faixa; pe.append(spark); }
      else if (c.fracao && c.numero !== null) pe.append(barraProporcao([{ fracao: c.numero, classe: 'medidor-valor' }]));
      li.append(pe);
    }
    if (c.nota) li.append(el('div', 'nota', c.nota));
    lista.append(li);
  }
}

// ---------- 3. Dependência de você ----------

const MEDIDORES = ['autonomia', 'parcela-espera-dono'];                 // frações com barra
const NA_FILA = ['fila-sua-vez', 'item-mais-antigo'];                  // já aparecem no bloco de estado

function desenharDependencia(v) {
  const d = v.dependencia;
  const no = limpar($('dependencia-estado'));
  no.dataset.tom = d.tom;

  const estadoNo = el('p', 'estado-fluxo estado-fluxo-grande');
  estadoFluxo(estadoNo, { ...d, texto: d.explicacao });
  no.append(estadoNo);

  const numeros = el('dl', 'dep-numeros');
  const bloco = (rotulo, valor, unidade) => {
    const caixa = el('div');
    const dd = el('dd');
    dd.append(el('span', 'num', valor));
    if (unidade) dd.append(' ', el('span', 'unidade', unidade));
    caixa.append(el('dt', null, rotulo), dd);
    return caixa;
  };
  const [idadeNum, ...idadeUn] = d.maisAntigo ? d.maisAntigo.split(' ') : ['–'];
  numeros.append(
    bloco('Na fila', String(d.fila), d.fila === 1 ? 'item' : 'itens'),
    bloco('Mais antigo espera há', idadeNum, idadeUn.join(' ')),
  );
  no.append(numeros);

  if (d.features.total > 0) {
    const f = d.features;
    const caixa = el('div', 'dep-features');
    const texto = el('p', 'dep-features-texto');
    texto.append('Features em andamento que dependem de um passo seu: ', el('strong', 'num', `${f.esperando} de ${f.total}`));
    caixa.append(texto, barraProporcao([{ fracao: f.esperando / f.total, classe: 'medidor-espera' }]));
    const legenda = el('p', 'legenda');
    legenda.append(el('span', 'legenda-item legenda-espera', `esperando você: ${f.esperando}`), el('span', 'legenda-item legenda-resto', `com os agentes: ${f.total - f.esperando}`));
    caixa.append(legenda);
    no.append(caixa);
  }

  if (d.porAcao.length) {
    const caixa = el('div', 'dep-acoes');
    caixa.append(el('h3', 'mini-titulo', 'Fila por ação'), listaDetalhe(d.porAcao));
    no.append(caixa);
  }

  desenharSuaVez(v.suaVez);

  const lista = limpar($('dependencia-indicadores'));
  const grupo = v.grupos.find((g) => g.id === 'dependencia');
  for (const c of grupo ? grupo.cartoes : []) {
    if (NA_FILA.includes(c.id)) continue;
    lista.append(celula(c, { medidor: MEDIDORES.includes(c.id) }));
  }
}

function desenharSuaVez(itens) {
  const no = limpar($('sua-vez'));
  contar('vez-conta', itens.length);
  $('vez-ordem').hidden = itens.length < 2;
  if (!itens.length) { semItens(no, 'Nada pendente de você.', 'ok'); return; }
  const lista = el('ol', 'fila');
  for (const v of itens) {
    const li = el('li', 'vez');
    const corpo = el('div', 'vez-corpo');
    const titulo = el('div', 'item-titulo');
    titulo.append(textoOuLink(v.titulo, v.link));
    corpo.append(titulo, el('div', 'item-detalhe', `${v.projeto} · ${v.detalhe}`));
    li.append(corpo);
    if (v.idade) li.append(el('div', 'vez-idade', v.idade));
    lista.append(li);
  }
  no.append(lista);
}

// ---------- 4. Métricas por grupo ----------

// Ordem de atenção: o que custa retrabalho e o que falha vêm antes da vazão.
// "Dependência de você" tem seção própria, acima.
const ORDEM_GRUPOS = ['retrabalho', 'confiabilidade', 'vazao', 'saude', 'conhecimento'];

function desenharMetricas(grupos) {
  const no = limpar($('metricas'));
  for (const id of ORDEM_GRUPOS) {
    const g = grupos.find((x) => x.id === id);
    if (!g) continue;
    const secao = el('section', `painel grupo grupo-${g.id}`);
    const idTitulo = `grupo-${g.id}`;
    const topo = el('div', 'painel-topo');
    const titulo = el('h3', 'grupo-titulo', g.rotulo);
    titulo.id = idTitulo;
    topo.append(titulo);
    secao.setAttribute('aria-labelledby', idTitulo);
    const lista = el('ul', 'celulas');
    for (const c of g.cartoes) lista.append(celula(c));
    const moldura = el('div', 'celulas-moldura');
    moldura.append(lista);
    secao.append(topo, moldura);
    no.append(secao);
  }
}

// ---------- 5. Features, agentes, PRs e issues ----------

function desenharFeatures(itens) {
  const no = limpar($('features'));
  contar('features-conta', itens.length);
  if (!itens.length) { semItens(no, 'Nenhuma feature em andamento neste escopo.'); return; }
  const lista = el('ul', 'lista');
  for (const f of itens) {
    const li = el('li', `feature ${classeTom(f.tom)}`);
    const topo = el('div', 'feature-topo');
    const nome = el('div', 'feature-nome', f.nome);
    topo.append(nome, el('div', 'feature-conta', `${f.feitas} de ${f.total} tarefas`));

    const pct = Math.max(0, Math.min(100, Number(f.pct) || 0));
    const barra = barraProporcao([{ fracao: pct / 100, classe: 'medidor-tom' }]); // "N de M tarefas" já diz o progresso

    const pe = el('div', 'feature-pe');
    const origem = el('span', 'apoio', `${f.projeto} · `);
    origem.append(textoOuLink(`issue ${f.issue}`, f.link, 'linha-link'));
    pe.append(el('div', 'estado', f.estado), origem);
    li.append(topo, barra, pe);
    lista.append(li);
  }
  no.append(lista);
}

function desenharAgentes(itens) {
  const no = limpar($('agentes'));
  contar('agentes-conta', itens.length);
  if (!itens.length) { semItens(no, 'Nenhum agente ativo neste escopo.'); return; }
  const lista = el('ul', 'lista-linhas');
  for (const a of itens) {
    const li = el('li', `agente ${classeTom(a.tom)}`);
    const quem = el('div', 'agente-quem');
    quem.append(el('div', 'agente-nome', a.nome), el('div', 'apoio', `${a.projeto} · ${a.alvo}`));
    li.append(quem, el('div', 'estado', a.estado));
    lista.append(li);
  }
  no.append(lista);
}

// Tabela com papéis ARIA explícitos: no iPhone o CSS empilha as linhas (display),
// e os papéis garantem que o leitor de tela continue vendo uma tabela.
function celulaTabela(tag, classe, texto, papel) {
  const no = el(tag, classe, texto);
  no.setAttribute('role', papel);
  return no;
}
function linhaTabela() {
  const tr = el('tr');
  tr.setAttribute('role', 'row');
  return tr;
}
function tabela(rotulo, classe, colunas) {
  const caixa = el('div', 'rolagem');
  caixa.tabIndex = 0;
  caixa.setAttribute('role', 'region');
  caixa.setAttribute('aria-label', rotulo);
  const t = el('table', classe);
  t.setAttribute('role', 'table');
  const tr = linhaTabela();
  for (const c of colunas) {
    const th = celulaTabela('th', null, c, 'columnheader');
    th.scope = 'col';
    tr.append(th);
  }
  const thead = el('thead');
  thead.setAttribute('role', 'rowgroup');
  thead.append(tr);
  const tbody = el('tbody');
  tbody.setAttribute('role', 'rowgroup');
  t.append(thead, tbody);
  caixa.append(t);
  return { caixa, tbody };
}

function desenharPrs(itens) {
  const no = limpar($('prs'));
  contar('prs-conta', itens.length);
  if (!itens.length) { semItens(no, 'Nenhum PR aberto neste escopo.'); return; }
  const { caixa, tbody } = tabela('PRs abertos', 'tabela-prs', ['PR', 'Projeto', 'Tipo', 'Estado', 'Prova']);
  for (const p of itens) {
    const tr = linhaTabela();
    const pr = celulaTabela('td', 'celula-pr', null, 'cell');
    const texto = el('span');
    texto.append(el('span', 'pr-numero', p.numero), ` ${p.titulo}`);
    if (typeof p.link === 'string' && p.link.startsWith(PREFIXO_LINK)) {
      const a = textoOuLink('', p.link, 'linha-link');
      a.append(texto);
      pr.append(a);
    } else {
      pr.append(texto);
    }
    const estadoPr = celulaTabela('td', `celula-estado ${classeTom(p.tom)}`, null, 'cell');
    estadoPr.append(el('span', 'estado', p.estado));
    tr.append(pr, celulaTabela('td', 'celula-projeto', p.projeto, 'cell'), celulaTabela('td', 'celula-tipo', p.tipo, 'cell'),
      estadoPr, celulaTabela('td', 'celula-apoio', p.prova, 'cell'));
    tbody.append(tr);
  }
  no.append(caixa);
}

const COLUNAS_ISSUES = [['pronto', 'Pronta'], ['emAndamento', 'Andamento'], ['revisao', 'Revisão'], ['aguardandoMerge', 'Merge'], ['bloqueada', 'Bloqueada']];

function desenharIssues(itens) {
  const no = limpar($('issues'));
  if (!itens.length) { semItens(no, 'Nenhuma issue aberta neste escopo.'); return; }
  const { caixa, tbody } = tabela('Issues abertas por estado', 'tabela-issues', ['Projeto', ...COLUNAS_ISSUES.map(([, r]) => r)]);
  for (const i of itens) {
    const tr = linhaTabela();
    const projeto = celulaTabela('th', null, i.projeto, 'rowheader');
    projeto.scope = 'row';
    tr.append(projeto);
    for (const [campo, rotulo] of COLUNAS_ISSUES) {
      const n = i[campo];
      const classe = !(n > 0) ? 'celula-numero celula-zero' : campo === 'bloqueada' ? 'celula-numero celula-bloqueada' : 'celula-numero';
      const td = celulaTabela('td', classe, n, 'cell');
      td.dataset.rotulo = rotulo; // rótulo fixo, mostrado pelo CSS quando a tabela empilha
      tr.append(td);
    }
    tbody.append(tr);
  }
  no.append(caixa);
}

// ---------- Definições ----------

// A linha que explica cada métrica fica guardada até o dono pedir: o painel é denso por padrão.
function mostrarDefinicoes(ligado, lembrar) {
  document.body.classList.toggle('com-definicoes', ligado);
  $('btn-definicoes').setAttribute('aria-pressed', String(ligado));
  if (lembrar) guardar(CHAVES.definicoes, ligado ? '1' : '0');
}

// ---------- Escopo ----------

function escolherEscopo(id, { doHash = false } = {}) {
  estado.escopo = id || 'geral';
  guardar(CHAVES.escopo, estado.escopo);
  if (!doHash) {
    try { history.replaceState(null, '', `#${encodeURIComponent(estado.escopo)}`); } catch { /* sem histórico */ }
  }
  desenhar();
}

// ---------- Configurações ----------

function abrirConfig() {
  const temToken = Boolean(guardado(CHAVES.token));
  const campoToken = $('campo-token');
  campoToken.value = '';
  campoToken.placeholder = temToken ? 'token salvo' : '';
  $('campo-dono').value = dono();
  $('campo-repos').value = repos();
  $('campo-intervalo').value = String(intervaloMs() / 1000);
  $('config-estado').textContent = temToken
    ? 'Há um token salvo neste aparelho. Deixe o campo vazio para manter o mesmo.'
    : 'Nenhum token salvo: o painel mostra dados de exemplo.';
  const d = $('config');
  if (!d.open) d.showModal();
}

function fecharConfig() {
  $('campo-token').value = '';
  const d = $('config');
  if (d.open) d.close();
}

function salvarConfig(evento) {
  evento.preventDefault(); // nada é enviado: os valores só vão para o localStorage
  const token = $('campo-token').value.trim();
  const novoDono = $('campo-dono').value.trim() || PADRAO.dono;
  const novosRepos = listaDeRepos($('campo-repos').value).join(', ');
  const intervalo = INTERVALOS.includes(Number($('campo-intervalo').value)) ? $('campo-intervalo').value : String(PADRAO.intervalo);
  // Fonte nova (token, dono ou repositórios): a última leitura guardada não vale mais.
  const mudouFonte = Boolean(token) || novoDono !== dono() || novosRepos !== repos();
  if (mudouFonte) { try { localStorage.removeItem(CHAVES.ultimo); } catch { /* sem armazenamento */ } }
  let salvou = guardar(CHAVES.dono, novoDono) && guardar(CHAVES.repos, novosRepos) && guardar(CHAVES.intervalo, intervalo);
  if (token) salvou = guardar(CHAVES.token, token) && salvou;
  fecharConfig();
  if (!salvou) {
    estado.aviso = { tipo: 'erro', mensagem: 'Este navegador não deixou guardar as configurações neste aparelho.', extra: '', acao: 'config' };
    desenhar();
    return;
  }
  recomecar();
}

function apagarConfig() {
  apagarTudo();
  mostrarDefinicoes(false, false);
  fecharConfig();
  estado.escopo = 'geral';
  try { history.replaceState(null, '', location.pathname + location.search); } catch { /* sem histórico */ }
  recomecar({ tipo: 'info', mensagem: 'Token e dados apagados deste aparelho. Mostrando dados de exemplo.', extra: '', acao: null });
}

// Depois de mudar as configurações: larga a leitura em curso e o que está em tela.
function recomecar(avisoSeDerCerto = null) {
  geracao += 1;
  clearTimeout(temporizador);
  estado.carregando = false;
  novaFonte();
  const ultimo = fonte ? lerUltimo() : null;
  estado.doc = ultimo ? ultimo.doc : null;
  estado.lidoEm = ultimo ? ultimo.lidoEm : null;
  chaveDoc = ultimo ? semHora(ultimo.doc) : '';
  estado.situacao = fonte ? 'reconectando' : 'exemplo';
  estado.aviso = null;
  desenhar();
  ciclo().then(() => { if (avisoSeDerCerto && estado.situacao === 'exemplo') { estado.aviso = avisoSeDerCerto; desenharAviso(); } });
}

// ---------- Início ----------

function iniciar() {
  CHAVES_ANTIGAS.forEach((k) => { try { localStorage.removeItem(k); } catch { /* sem armazenamento */ } });
  $('btn-atualizar').addEventListener('click', () => ciclo());
  $('btn-config').addEventListener('click', abrirConfig);
  $('aviso-acao').addEventListener('click', (e) => {
    if (e.currentTarget.dataset.acao === 'config') abrirConfig(); else ciclo();
  });
  $('config-form').addEventListener('submit', salvarConfig);
  $('config-fechar').addEventListener('click', fecharConfig);
  $('config-apagar').addEventListener('click', apagarConfig);
  $('config').addEventListener('close', () => { $('campo-token').value = ''; });
  $('btn-definicoes').addEventListener('click', () => mostrarDefinicoes(!document.body.classList.contains('com-definicoes'), true));
  mostrarDefinicoes(guardado(CHAVES.definicoes) === '1', false);
  // O "#" da página guarda o projeto escolhido: o atalho leva o foco sem mexer nele.
  $('pular').addEventListener('click', (e) => { e.preventDefault(); $('conteudo').focus(); });

  window.addEventListener('hashchange', () => {
    const id = escopoDoHash();
    if (id && id !== estado.escopo) escolherEscopo(id, { doHash: true });
  });
  document.addEventListener('visibilitychange', aoMudarVisibilidade);
  window.addEventListener('online', () => { if (fonte && document.visibilityState === 'visible') ciclo(); });
  window.addEventListener('offline', () => {
    if (!fonte) return;
    clearTimeout(temporizador);
    estado.situacao = 'reconectando';
    desenharCabecalho();
  });

  novaFonte();
  // Com token, mostra logo a última leitura guardada enquanto busca a nova.
  const ultimo = fonte ? lerUltimo() : null;
  if (ultimo) { estado.doc = ultimo.doc; estado.lidoEm = ultimo.lidoEm; chaveDoc = semHora(ultimo.doc); }
  estado.situacao = fonte ? 'reconectando' : 'exemplo';
  desenhar();
  ciclo();

  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => { /* sw.js ainda não publicado */ });
}

iniciar();
