// Tela do Mission Control: lê o GitHub ao vivo (ou o exemplo, sem token), calcula
// no aparelho e desenha o escopo escolhido. Só leitura. A lógica de dados está em
// dados.mjs (visão), vivo.mjs (fonte ao vivo), coletar.mjs, calcular.mjs e github.mjs.
// Regras de segurança: dado do GitHub só entra por textContent; link só para
// https://github.com/; o token nunca vai para URL, console ou DOM; a página não
// abre dentro de outra (frame) e só registra o próprio service worker.

import { validar, listarEscopos, montarEscopo, lerExemplo, formatarData, formatarPeriodo, lerMetas, metasEmTexto, exportarMarkdown,
  resumoDoDia, juntarHistorico, serieDoHistorico, METAS, nomeDoAgente } from './dados.mjs';
import { criarFonte, listaDeRepos, PERIODOS } from './vivo.mjs';
import { criarCacheGuardado, identidadeDoCache } from './cache.mjs';
import { exemploAoVivo, contarSessoes, formatarDecorrido, faixasDaSessao, posicaoDaBarra } from './aovivo.mjs';

// A CSP por <meta> não aceita frame-ancestors: a página se recusa a rodar emoldurada.
if (window.top !== window.self) {
  document.documentElement.hidden = true;
  throw new Error('O Mission Control não abre dentro de outra página.');
}

const CHAVES = { token: 'mc.token', dono: 'mc.dono', repos: 'mc.repos', intervalo: 'mc.intervalo', ultimo: 'mc.ultimo', escopo: 'mc.escopo', definicoes: 'mc.definicoes',
  expira: 'mc.expira', vault: 'mc.vault', ciExterno: 'mc.ciexterno', bots: 'mc.bots', metas: 'mc.metas', notificar: 'mc.notificar', dias: 'mc.dias',
  plantao: 'mc.plantao', grupos: 'mc.grupos', historico: 'mc.historico', graphql: 'mc.graphql' };
const CHAVES_ANTIGAS = ['mc.repo', 'mc.caminho']; // do tempo do repositório de dados
const PADRAO = { dono: 'airbruno', repos: '', intervalo: 30 };
const INTERVALOS = [15, 30, 60]; // segundos entre leituras
const EXEMPLO = 'exemplo/metricas.json';
const PREFIXO_LINK = 'https://github.com/';
const PREFIXO_TOKEN = 'github_pat_';  // só token fine-grained; o clássico (ghp_) tem escopo amplo demais
const ESPERA_MAXIMA_MS = 300_000;     // teto do recuo quando a rede falha
const LIMITE_BAIXO = 300;             // chamadas restantes abaixo disso: espaça as leituras
const ULTIMO_VALE_MS = 7 * 86_400_000; // a última leitura guardada some depois disso
const GUARDAR_MS = 60_000;            // no máximo uma gravação da última leitura por minuto
const GUARDAR_CACHE_MS = 60_000;      // e do cache de respostas do GitHub (IndexedDB)
const HISTORICO_MS = 30 * 60_000;     // o resumo do dia é regravado no máximo a cada meia hora
const AVISO_TOKEN_DIAS = 3;
const ESTREITO = '(max-width: 700px)';

// ---------- Armazenamento (pode falhar em aba privada) ----------

function guardado(chave) {
  try { return localStorage.getItem(chave); } catch { return null; }
}
function guardar(chave, valor) {
  try { localStorage.setItem(chave, valor); return true; } catch { return false; }
}
function esquecer(chave) {
  try { localStorage.removeItem(chave); } catch { /* sem armazenamento */ }
}
function apagarTudo() {
  cacheGuardado.apagar();
  try {
    const chaves = [];
    for (let i = 0; i < localStorage.length; i += 1) {
      const k = localStorage.key(i);
      if (k && k.startsWith('mc.')) chaves.push(k);
    }
    chaves.forEach((k) => localStorage.removeItem(k));
  } catch { /* sem armazenamento, nada a apagar */ }
}
function lerJson(chave, padrao) {
  try { return JSON.parse(guardado(chave) ?? 'null') ?? padrao; } catch { return padrao; }
}
function lerUltimo() {
  const u = lerJson(CHAVES.ultimo, null);
  if (!u || typeof u !== 'object' || typeof u.lidoEm !== 'string' || u.fonte !== 'vivo') return null;
  const idade = Date.now() - Date.parse(u.lidoEm);
  if (!(idade < ULTIMO_VALE_MS) || validar(u.doc).length || (u.doc.periodo.dias ?? 7) !== dias()) { esquecer(CHAVES.ultimo); return null; }
  return u;
}

// Cache das respostas do GitHub no aparelho (cache.mjs): ao abrir o app, a primeira leitura vale 304.
const cacheGuardado = criarCacheGuardado();
let cacheTentado = false;     // a fonte atual já tentou importar o guardado
let cacheVersaoGuardada = -1;
let cacheGuardadoEm = 0;
const identidadeAtual = () => identidadeDoCache({ dono: dono(), repos: repos() });
async function importarCacheGuardado() {
  if (!fonte || cacheTentado) return;
  cacheTentado = true;
  const f = fonte;
  const entradas = await cacheGuardado.ler(identidadeAtual());
  if (entradas && f === fonte) f.importarCache(entradas);
}
function guardarCache({ agora = false } = {}) {
  if (!fonte || !cacheTentado || fonte.versaoCache === cacheVersaoGuardada) return;
  if (!agora && Date.now() - cacheGuardadoEm < GUARDAR_CACHE_MS) return;
  cacheVersaoGuardada = fonte.versaoCache;
  cacheGuardadoEm = Date.now();
  cacheGuardado.gravar(identidadeAtual(), fonte.exportarCache());
}

// ---------- DOM ----------

const $ = (id) => document.getElementById(id);

// "há 7 h" e "2 dias" não se partem entre o número e a unidade.
const semQuebra = (texto) => String(texto)
  .replace(/(\d) (h|min|dias?)(?![\p{L}\d])/gu, '$1 $2')
  .replace(/(^|[^\p{L}])(há) (?=\d)/giu, '$1$2 ');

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
    a.dataset.foco = href;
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
  olho: ['M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z', 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z'],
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
  aviso: null,     // { tipo: 'erro' | 'info', mensagem, extra, lista, acao: 'config' | 'repetir' | null }
  carregando: false,
  situacao: 'exemplo', // exemplo | ao-vivo | pausado | reconectando | limite | parado
  velho: false,    // a tela mostra uma leitura anterior porque a atual falhou
  novaVersao: false,
  ate: null,       // limite: instante em que a API volta
  escopo: escopoInicial(),
};
let geracao = 0;          // descarta respostas de leituras antigas
let fonte = null;         // fonte ao vivo (guarda os ETags entre as leituras)
let temporizador = null;
let falhas = 0;           // leituras seguidas com falha de rede
let ultimoUso = null;
let guardadoEm = 0;       // última gravação de mc.ultimo
let historicoEm = 0;      // última gravação do resumo do dia
let quebradosVistos = null; // links de "o que quebrou" já vistos nesta sessão (para avisar só o que é novo)
let gruposAbertos = lerJson(CHAVES.grupos, {});
const desenhado = new Map(); // seção -> chave do que está em tela (só redesenha o que mudou)

function escopoDoHash() {
  try { return decodeURIComponent(location.hash.replace(/^#/, '')); } catch { return ''; }
}
function escopoInicial() {
  return escopoDoHash() || guardado(CHAVES.escopo) || 'geral';
}

// ---------- Configuração ----------

const dono = () => guardado(CHAVES.dono) || PADRAO.dono;
const repos = () => guardado(CHAVES.repos) ?? PADRAO.repos;
const dias = () => { const n = Number(guardado(CHAVES.dias)); return PERIODOS.includes(n) ? n : 7; };
const metas = () => lerMetas(guardado(CHAVES.metas) ?? '').metas;
const opcoesDaVisao = () => ({ metas: metas() });
function intervaloMs() {
  const n = Number(guardado(CHAVES.intervalo));
  return (INTERVALOS.includes(n) ? n : PADRAO.intervalo) * 1000;
}
function vaultCompleto() {
  const v = (guardado(CHAVES.vault) ?? '').trim();
  return !v ? null : v.includes('/') ? v : `${dono()}/${v}`;
}

function novaFonte() {
  const token = guardado(CHAVES.token);
  fonte?.abortar();
  fonte = token ? criarFonte({ token, dono: dono(), repos: listaDeRepos(repos()), dias: dias(),
    bots: listaDeRepos(guardado(CHAVES.bots) ?? ''), ciExterno: listaDeRepos(guardado(CHAVES.ciExterno) ?? ''), vault: vaultCompleto(),
    graphql: guardado(CHAVES.graphql) === '1' }) : null;
  ultimoUso = null;
  falhas = 0;
  quebradosVistos = null;
  cacheTentado = false;
  cacheVersaoGuardada = -1;
  cacheGuardadoEm = 0;
  clearTimeout(temporizadorAoVivo);
  temporizadorAoVivo = null;
  aoVivo = { sessoes: [], lidoEm: null, canais: null, erro: null, exemplo: false };
  esperandoVistas = null;
}

// Validade do token: a que o dono informou, ou a que o GitHub devolveu (quando o navegador deixa ler).
function validadeDoToken() {
  const informada = Date.parse(`${guardado(CHAVES.expira) ?? ''}T23:59:59`);
  const lida = fonte?.estado.expira ?? null;
  return Number.isFinite(lida) && lida ? lida : Number.isFinite(informada) ? informada : null;
}
function avisoDoToken() {
  const ate = validadeDoToken();
  if (!fonte || ate === null) return null;
  const faltam = Math.ceil((ate - Date.now()) / 86_400_000);
  if (faltam > AVISO_TOKEN_DIAS) return null;
  return faltam <= 0 ? 'O token venceu ou vence hoje. Gere outro e troque nas configurações.'
    : `O token vence em ${faltam} ${faltam === 1 ? 'dia' : 'dias'}. Gere outro e troque nas configurações.`;
}

// ---------- Leitura ao vivo ----------

async function atualizar({ avisoSeDerCerto = null, completo = false } = {}) {
  if (estado.carregando) return;
  const minha = ++geracao;
  estado.carregando = true;
  desenharCabecalho();

  await importarCacheGuardado();
  if (minha !== geracao) return;
  const r = fonte ? await fonte.ler({ completo }) : await lerExemplo(EXEMPLO);
  if (minha !== geracao) return; // as configurações mudaram ou a aba saiu de vista no meio da leitura

  estado.carregando = false;
  if (r.ok) {
    falhas = 0;
    estado.lidoEm = new Date().toISOString();
    estado.situacao = fonte ? 'ao-vivo' : 'exemplo';
    estado.velho = false;
    estado.ate = null;
    ultimoUso = r.uso ?? null;
    const avisos = [...(r.avisos ?? [])];
    const doToken = avisoDoToken();
    if (doToken) avisos.unshift(doToken);
    estado.aviso = avisoSeDerCerto ?? (avisos.length
      ? { tipo: 'info', mensagem: avisos.length === 1 ? avisos[0] : `${avisos.length} avisos nos dados`, extra: '', lista: avisos.length > 1 ? avisos : [], acao: doToken ? 'config' : null }
      : null);
    estado.doc = r.doc;
    guardarCache();
    if (fonte && !r.igual) depoisDeLer(r.doc);
    desenhar();
    return;
  }

  // O GitHub recusou o token: a última leitura guardada não fica no aparelho.
  if (r.recusado) { esquecer(CHAVES.ultimo); cacheGuardado.apagar(); cacheVersaoGuardada = -1; estado.doc = null; }
  // O último documento bom continua na tela: o que já está aberto, senão o guardado.
  const ultimo = estado.doc ? { doc: estado.doc, lidoEm: estado.lidoEm } : (fonte && !r.recusado ? lerUltimo() : null);
  estado.doc = ultimo ? ultimo.doc : null;
  estado.lidoEm = ultimo ? ultimo.lidoEm : null;
  estado.velho = Boolean(ultimo);
  const precisaConfig = fonte && (r.erro === 'token' || r.erro === 'caminho');
  estado.situacao = !fonte ? 'exemplo' : precisaConfig ? 'parado' : r.erro === 'limite' ? 'limite' : 'reconectando';
  estado.ate = r.erro === 'limite' ? r.ate ?? null : null;
  if (r.erro === 'rede' || r.erro === 'formato' || r.erro === 'esquema') falhas += 1;
  estado.aviso = {
    tipo: 'erro',
    mensagem: r.mensagem,
    extra: ultimo && ultimo.lidoEm ? `Mostrando a última leitura de ${formatarData(ultimo.lidoEm)}.` : '',
    lista: [],
    acao: precisaConfig ? 'config' : 'repetir',
  };
  desenhar();
}

// Com um documento novo do GitHub: guarda a última leitura e o resumo do dia, e sinaliza o que mudou.
function depoisDeLer(doc) {
  const agora = Date.now();
  if (agora - guardadoEm >= GUARDAR_MS) {
    guardadoEm = agora;
    guardar(CHAVES.ultimo, JSON.stringify({ doc, lidoEm: estado.lidoEm, fonte: 'vivo' }));
  }
  if (agora - historicoEm >= HISTORICO_MS) {
    historicoEm = agora;
    guardar(CHAVES.historico, JSON.stringify(juntarHistorico(lerJson(CHAVES.historico, []), resumoDoDia(doc))));
    desenhado.delete('historico');
  }
  sinalizar(doc);
}

// Selo no ícone do app instalado (fila + o que quebrou) e aviso local do que quebrou de novo.
function sinalizar(doc) {
  const g = doc.escopos.geral;
  seloBase = g.suaVez.length + g.quebrou.length;
  aplicarSelo();
  const links = new Set(g.quebrou.map((q) => q.link));
  if (quebradosVistos && guardado(CHAVES.notificar) === '1' && globalThis.Notification?.permission === 'granted') {
    for (const q of g.quebrou.filter((x) => !quebradosVistos.has(x.link))) {
      navigator.serviceWorker?.ready
        .then((reg) => reg.showNotification('Mission Control: algo quebrou', { body: `${q.titulo} (${q.projeto})`, tag: q.link, icon: 'icones/icone-192.png' }))
        .catch(() => { /* sem aviso neste navegador */ });
    }
  }
  quebradosVistos = links;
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

async function ciclo(opcoes) {
  clearTimeout(temporizador);
  temporizador = null;
  // Um erro ao desenhar não pode parar a leitura periódica.
  try {
    await atualizar(opcoes);
  } finally {
    agendar();
    if (!temporizadorAoVivo && !aoVivoLendo) cicloAoVivo();
  }
}

// ---------- Agentes agora (canal ao vivo) ----------
// Laço próprio, mais rápido que a leitura completa: só a issue do canal de cada projeto, com ETag
// (304 não gasta limite). 10 s com alguma sessão ativa, 30 s sem nenhuma. Os tempos andam no aparelho.

const AO_VIVO_RAPIDO_MS = 10_000;
const AO_VIVO_CALMO_MS = 30_000;
let aoVivo = { sessoes: [], lidoEm: null, canais: null, erro: null, exemplo: false };
let temporizadorAoVivo = null;
let aoVivoLendo = false;
let relogio = null;
let esperandoVistas = null;
let seloBase = 0;

async function lerAoVivo() {
  if (!fonte) {
    aoVivo = { sessoes: exemploAoVivo(Date.now()), lidoEm: Date.now(), canais: 1, erro: null, exemplo: true };
    desenharAoVivo();
    return;
  }
  const minha = geracao;
  aoVivoLendo = true;
  const r = await fonte.lerAoVivo().finally(() => { aoVivoLendo = false; });
  if (minha !== geracao || r.pendente) return;
  if (r.ok) {
    aoVivo = { sessoes: r.sessoes, lidoEm: r.lidoEm, canais: r.canais, erro: null, exemplo: false };
    avisarEsperando(r.sessoes);
  } else {
    aoVivo = { ...aoVivo, erro: r.mensagem };
  }
  desenharAoVivo();
}

function agendarAoVivo() {
  clearTimeout(temporizadorAoVivo);
  temporizadorAoVivo = null;
  if (document.visibilityState !== 'visible' || !fonte || ['parado', 'limite'].includes(estado.situacao)) return;
  const ativo = aoVivo.sessoes.some((s) => s.situacao === 'rodando' || s.situacao === 'esperando-voce');
  temporizadorAoVivo = setTimeout(cicloAoVivo, ativo ? AO_VIVO_RAPIDO_MS : AO_VIVO_CALMO_MS);
}

async function cicloAoVivo() {
  clearTimeout(temporizadorAoVivo);
  temporizadorAoVivo = null;
  if (aoVivoLendo) return;
  // Aba oculta, configuração a corrigir ou limite da API: o canal espera a leitura principal voltar.
  if (fonte && (document.visibilityState !== 'visible' || ['parado', 'limite'].includes(estado.situacao))) return;
  try {
    await lerAoVivo();
  } finally {
    agendarAoVivo();
    ligarRelogio();
  }
}

// Relógio de 1 s: cronômetros, "há N s" e barras que ainda crescem. Não pede nada ao GitHub.
function ligarRelogio() {
  if (relogio || document.visibilityState !== 'visible') return;
  relogio = setInterval(tique, 1000);
}
function desligarRelogio() {
  clearInterval(relogio);
  relogio = null;
}
function tique() {
  const agora = Date.now();
  const no = $('s-ao-vivo');
  for (const x of no.querySelectorAll('[data-desde]')) x.textContent = `${x.dataset.prefixo ?? ''}${formatarDecorrido(agora - Number(x.dataset.desde))}`;
  for (const linha of no.querySelectorAll('.linha-tempo')) posicionarLinha(linha, agora);
  $('ao-vivo-lido').textContent = aoVivo.lidoEm && !aoVivo.exemplo ? `lido há ${formatarDecorrido(agora - aoVivo.lidoEm)}` : aoVivo.exemplo ? 'exemplo' : '';
}

// Uma sessão que passou a esperar você: aviso local (se ligado) e o selo do ícone conta junto.
function avisarEsperando(sessoes) {
  const esperando = sessoes.filter((s) => s.situacao === 'esperando-voce');
  const chaves = new Set(esperando.map((s) => `${s.projeto}/${s.sessao}@${s.atualizado}`));
  if (esperandoVistas && guardado(CHAVES.notificar) === '1' && globalThis.Notification?.permission === 'granted') {
    for (const s of esperando.filter((x) => !esperandoVistas.has(`${x.projeto}/${x.sessao}@${x.atualizado}`))) {
      navigator.serviceWorker?.ready
        .then((reg) => reg.showNotification('Mission Control: um agente espera você', { body: `${s.motivo ?? 'Sessão parada esperando você'} (${s.projeto})`, tag: `ao-vivo-${s.sessao}`, icon: 'icones/icone-192.png' }))
        .catch(() => { /* sem aviso neste navegador */ });
    }
  }
  esperandoVistas = chaves;
  aplicarSelo(esperando.length);
}
function aplicarSelo(esperando = aoVivo.sessoes.filter((s) => s.situacao === 'esperando-voce').length) {
  const n = seloBase + esperando;
  try {
    if (n > 0) navigator.setAppBadge?.(n)?.catch?.(() => {});
    else navigator.clearAppBadge?.()?.catch?.(() => {});
  } catch { /* sem selo neste navegador */ }
}

function aoMudarVisibilidade() {
  if (document.visibilityState === 'visible') {
    if (fonte) ciclo(); // reabriu: atualiza já, depois segue no ritmo
    else { ligarRelogio(); tique(); } // exemplo: os cronômetros voltam a andar
  } else {
    clearTimeout(temporizador);
    temporizador = null;
    clearTimeout(temporizadorAoVivo);
    temporizadorAoVivo = null;
    desligarRelogio();
    guardarCache({ agora: true }); // o sistema pode fechar o app depois daqui
    // Larga a leitura em curso: ao voltar, começa outra em vez de esperar um pedido que o sistema suspendeu.
    if (estado.carregando) { geracao += 1; estado.carregando = false; fonte?.abortar(); }
    if (fonte && estado.situacao === 'ao-vivo') estado.situacao = 'pausado';
    desenharCabecalho();
  }
}

// ---------- Desenho ----------

// Redesenha uma seção só quando o que ela mostra mudou; mantém os detalhes abertos e o foco do teclado.
function secao(id, dados, pintar) {
  const chave = JSON.stringify(dados);
  if (desenhado.get(id) === chave) return;
  desenhado.set(id, chave);
  const no = $(id);
  const abertos = new Set([...no.querySelectorAll('details[open][data-chave]')].map((d) => d.dataset.chave));
  const focado = no.contains(document.activeElement) ? document.activeElement.dataset.foco : null;
  limpar(no);
  pintar(no);
  for (const d of no.querySelectorAll('details[data-chave]')) if (abertos.has(d.dataset.chave)) d.open = true;
  if (focado) [...no.querySelectorAll('[data-foco]')].find((x) => x.dataset.foco === focado)?.focus({ preventScroll: true });
}

function desenhar() {
  desenharCabecalho();
  desenharAviso();
  const conteudo = $('conteudo');
  const vazio = $('vazio');
  document.body.classList.toggle('desatualizado', estado.velho);
  if (!estado.doc) {
    conteudo.hidden = true;
    vazio.hidden = false;
    $('vazio-texto').textContent = estado.carregando ? 'Lendo os dados…'
      : 'Sem dados para mostrar. Nenhuma leitura anterior está guardada neste aparelho.';
    return;
  }
  const v = montarEscopo(estado.doc, estado.escopo, opcoesDaVisao());
  vazio.hidden = true;
  conteudo.hidden = false;
  $('escopo-nome').textContent = v.nome;
  desenharQuebrou(v);
  escopoVisivel = v.id;
  desenharAoVivo();
  desenharResumo(v);
  desenharDependencia(v);
  desenharFunil(v.funil);
  desenharMetricas(v.grupos);
  desenharFeatures(v.features);
  desenharAgentes(v);
  desenharPrs(v.prs);
  desenharIssues(v.issues);
  desenharIncidentes(v.incidentes);
  desenharComparacao(v.comparacao);
  desenharHistorico(v.id);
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
  const exemplo = Boolean(doc && doc.exemplo === true);
  $('selo-exemplo').hidden = !exemplo;
  desenharSeloVivo();
  $('leitura').hidden = !doc;
  $('periodos').hidden = !fonte;
  for (const b of $('periodos').querySelectorAll('button')) b.setAttribute('aria-pressed', String(Number(b.dataset.dias) === dias()));
  const nav = $('escopos');
  if (!doc) { limpar(nav); desenhado.delete('escopos'); return; }

  $('gerado-em').textContent = formatarData(doc.geradoEm);
  $('bloco-gerado').hidden = !exemplo; // ao vivo, "gerado em" é a própria atualização
  $('rotulo-leitura').textContent = estado.velho ? 'Dados de' : 'Atualizado';
  $('ultima-leitura').textContent = exemplo || estado.velho ? formatarData(estado.lidoEm) : horaDe(estado.lidoEm);
  $('periodo').textContent = formatarPeriodo(doc);

  const escopos = listarEscopos(doc);
  const atual = escopos.some((e) => e.id === estado.escopo) ? estado.escopo : 'geral';
  secao('escopos', { escopos, atual }, () => {
    for (const e of escopos) {
      const b = el('button', 'escopo', e.nome);
      b.type = 'button';
      b.dataset.escopo = e.id;
      b.dataset.foco = `escopo-${e.id}`;
      b.setAttribute('aria-pressed', String(e.id === atual));
      b.addEventListener('click', () => escolherEscopo(e.id));
      nav.append(b);
    }
  });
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
}

function desenharAviso() {
  const caixa = $('aviso');
  const a = estado.aviso ?? (estado.novaVersao ? { tipo: 'info', mensagem: 'Há uma versão nova do painel.', extra: 'Recarregue para usar.', lista: [], acao: 'recarregar' } : null);
  if (!a) { caixa.hidden = true; return; }
  caixa.hidden = false;
  caixa.classList.toggle('aviso-erro', a.tipo === 'erro');
  $('aviso-mensagem').textContent = a.mensagem;
  $('aviso-extra').textContent = a.extra ?? '';
  $('aviso-extra').hidden = !a.extra;
  const lista = a.lista ?? [];
  $('aviso-todos').hidden = !lista.length;
  $('aviso-todos-titulo').textContent = `Ver todos (${lista.length})`;
  secao('aviso-lista', lista, (no) => { for (const t of lista) no.append(el('li', null, t)); });
  const botao = $('aviso-acao');
  botao.hidden = !a.acao;
  botao.textContent = a.acao === 'config' ? 'Abrir configurações' : a.acao === 'recarregar' ? 'Recarregar' : 'Tentar de novo';
  botao.dataset.acao = a.acao ?? '';
}

function semItens(no, texto, tom) {
  const p = el('p', tom ? `sem-itens sem-itens-${tom}` : 'sem-itens');
  if (tom === 'ok') p.append(icone('ok'));
  p.append(el('span', null, texto));
  no.append(p);
}

// Linha de item com título (link), detalhe e, à direita, a idade ou a duração.
function linhaItem(classe, { titulo, link, detalhe, lado, iconeNome }) {
  const li = el('li', classe);
  const corpo = el('div', 'alerta-corpo');
  const t = el('div', 'item-titulo');
  t.append(textoOuLink(titulo, link));
  corpo.append(t, el('div', 'item-detalhe', detalhe));
  if (iconeNome) li.append(icone(iconeNome, 18));
  li.append(corpo);
  if (lado) li.append(el('div', 'item-lado', lado));
  return li;
}

// ---------- 1. O que quebrou e sinais de travamento ----------

function desenharQuebrou(v) {
  const itens = v.quebrou;
  $('s-quebrou').classList.toggle('faixa-quebrou-ok', !itens.length);
  contar('quebrou-conta', itens.length);
  secao('quebrou', itens, (no) => {
    if (!itens.length) { semItens(no, 'Nada quebrado neste escopo.', 'ok'); return; }
    const lista = el('ul', 'alertas');
    for (const q of itens) lista.append(linhaItem('alerta', { titulo: q.titulo, link: q.link, detalhe: `${q.projeto} · ${q.detalhe}`, lado: q.idade, iconeNome: 'erro' }));
    no.append(lista);
  });
  secao('atencao', v.atencao, (no) => {
    if (!v.atencao.length) return;
    no.append(el('h3', 'mini-titulo atencao-titulo', `Sinais de travamento (${v.atencao.length})`));
    const lista = el('ul', 'alertas');
    for (const q of v.atencao) lista.append(linhaItem('alerta alerta-atencao', { titulo: q.titulo, link: q.link, detalhe: `${q.projeto} · ${q.rotuloTipo} · ${q.detalhe}`, lado: q.idade, iconeNome: 'olho' }));
    no.append(lista);
  });
}

// ---------- Peças das métricas ----------

// Série em linha fina com o último ponto marcado. Só o formato: os valores estão em texto nos detalhes.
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
function barraProporcao(segmentos, classe = 'medidor') {
  const no = svg('svg', { viewBox: '0 0 100 6', preserveAspectRatio: 'none', class: classe, 'aria-hidden': 'true', focusable: 'false' });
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

// Variação contra o período anterior: seta, percentual e o valor de antes. A cor segue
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
  no.append(el('span', 'variacao-antes', c.anterior ? `antes ${c.anterior}` : 'vs período anterior'));
  return no;
}

// Meta (SLO) da métrica: dentro, perto ou fora, em texto e com ícone; a cor só reforça.
const PALAVRA_META = { ok: 'dentro', atencao: 'perto do limite', erro: 'fora' };
function linhaMeta(c) {
  if (!c.meta && !c.amostra) return null;
  const no = el('div', 'meta-linha');
  if (c.meta) {
    const selo = el('span', `meta meta-${c.meta.tom}`);
    selo.append(icone(c.meta.tom, 12), el('span', null, `${c.meta.texto}: ${PALAVRA_META[c.meta.tom]}`));
    no.append(selo);
  }
  if (c.amostra) no.append(el('span', 'amostra', c.amostraPequena ? `${c.amostra} · amostra pequena` : c.amostra));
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

// O que há por trás do número, aberto com um toque: orçamento de erro, variação por extenso,
// os valores da série e os itens que compõem a métrica, com link.
function detalhesDoCartao(c) {
  const linhas = [];
  if (c.meta?.orcamento) linhas.push(c.meta.orcamento);
  if (c.tendencia) linhas.push(c.tendencia.texto.replace(/^[▲▼] /, (s) => (s.startsWith('▲') ? 'Subiu ' : 'Caiu ')));
  if (c.pontos.some((p) => p !== '–')) linhas.push(`Série: ${c.pontos.join(' · ')}`);
  if (c.faixa) linhas.push(c.faixa);
  if (!linhas.length && !c.itens.length) return null;
  const d = el('details', 'mais');
  d.dataset.chave = `mais-${c.id}`;
  const resumo = el('summary', null, c.itens.length ? `ver ${c.itens.length} ${c.itens.length === 1 ? 'item' : 'itens'}` : 'detalhes');
  resumo.dataset.foco = `mais-${c.id}`;
  d.append(resumo);
  for (const t of linhas) d.append(el('p', 'mais-linha', t));
  if (c.itens.length) {
    const ul = el('ul', 'mais-itens');
    for (const i of c.itens) { const li = el('li'); li.append(textoOuLink(i.rotulo, i.link)); ul.append(li); }
    d.append(ul);
  }
  return d;
}

// Célula de métrica dos grupos: rótulo, valor, p90, variação, meta, sparkline e detalhe.
function celula(c, { medidor = false } = {}) {
  const li = el('li', 'celula');
  li.dataset.metrica = c.id;
  li.tabIndex = -1;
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
      caixa.append(spark);
      linha.append(caixa);
    }
    li.append(linha);
    if (medidor && c.fracao && c.numero !== null) li.append(barraProporcao([{ fracao: c.numero, classe: 'medidor-valor' }]));
    const v = variacao(c);
    const meta = linhaMeta(c);
    if (c.p90 || v || meta) {
      const bloco = el('div', 'celula-meta');
      if (c.p90) bloco.append(el('div', 'p90', c.p90));
      if (v) bloco.append(v);
      if (meta) bloco.append(meta);
      li.append(bloco);
    }
  }
  // A definição só aparece quando diz algo além do rótulo.
  if (c.nota && c.nota.toLowerCase() !== c.rotulo.toLowerCase()) li.append(el('div', 'nota', c.nota));
  if (c.detalhe.length) {
    li.classList.add('celula-com-detalhe');
    li.append(listaDetalhe(c.detalhe));
  }
  const mais = c.semDados ? null : detalhesDoCartao(c);
  if (mais) li.append(mais);
  return li;
}

// ---------- 2. Resumo ----------

function estadoFluxo(no, d) {
  limpar(no);
  no.dataset.tom = d.tom;
  no.append(icone(d.tom, 18), el('strong', 'estado-fluxo-titulo', d.titulo));
  if (d.texto) no.append(el('span', 'estado-fluxo-texto', d.texto));
}

// Os indicadores do resumo que também estão num grupo viram atalho para a célula do grupo.
const SEM_ATALHO = ['autonomia', 'espera-pelo-dono']; // os de dependência ficam só aqui em cima

function desenharResumo(v) {
  $('resumo-periodo').textContent = `Últimos ${v.dias} dias, ${v.periodo}, contra ${v.rotuloAnterior}`;
  secao('resumo', v.resumo, (lista) => {
    for (const c of v.resumo) {
      const li = el('li', 'kpi');
      li.dataset.metrica = c.id;
      if (SEM_ATALHO.includes(c.id)) li.append(el('div', 'kpi-rotulo', c.rotulo));
      else {
        const b = el('button', 'kpi-rotulo kpi-atalho', c.rotulo);
        b.type = 'button';
        b.dataset.foco = `kpi-${c.id}`;
        b.setAttribute('aria-label', `${c.rotulo}: ver no grupo`);
        b.addEventListener('click', () => irParaMetrica(c.id));
        li.append(b);
      }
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
        const meta = linhaMeta(c);
        if (meta) li.append(meta);
        const spark = sparkline(c.serie);
        const pe = el('div', 'kpi-pe');
        if (spark) pe.append(spark);
        else if (c.fracao && c.numero !== null) pe.append(barraProporcao([{ fracao: c.numero, classe: 'medidor-valor' }]));
        li.append(pe);
      }
      if (c.nota) li.append(el('div', 'nota', c.nota));
      const mais = c.semDados ? null : detalhesDoCartao(c);
      if (mais) li.append(mais);
      lista.append(li);
    }
  });
}

// ---------- 3. Dependência de você ----------

const MEDIDORES = ['parcela-espera-dono', 'merge-automatico'];           // frações com barra
const FORA_DOS_INDICADORES = ['fila-sua-vez', 'item-mais-antigo', ...SEM_ATALHO]; // já aparecem no estado ou no resumo

function desenharDependencia(v) {
  const d = v.dependencia;
  secao('dependencia-estado', { titulo: d.titulo, tom: d.tom, texto: d.texto }, (no) => {
    no.dataset.tom = d.tom;
    const estadoNo = el('p', 'estado-fluxo estado-fluxo-grande');
    estadoFluxo(estadoNo, d);
    no.append(estadoNo);
  });

  secao('dependencia-numeros', { fila: d.fila, maisAntigo: d.maisAntigo, features: d.features, porAcao: d.porAcao }, (no) => {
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
  });

  desenharSuaVez(v.suaVez);

  const grupo = v.grupos.find((g) => g.id === 'dependencia');
  const cartoes = (grupo ? grupo.cartoes : []).filter((c) => !FORA_DOS_INDICADORES.includes(c.id));
  secao('dependencia-indicadores', cartoes, (lista) => {
    for (const c of cartoes) lista.append(celula(c, { medidor: MEDIDORES.includes(c.id) }));
  });
}

function desenharSuaVez(itens) {
  contar('vez-conta', itens.length);
  $('vez-ordem').hidden = itens.length < 2;
  secao('sua-vez', itens, (no) => {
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
  });
}

// ---------- 4. Funil ----------

function desenharFunil(funil) {
  secao('funil', funil, (no) => {
    if (!funil) { semItens(no, 'Sem entregas no período para medir as etapas.'); return; }
    no.append(barraProporcao(funil.etapas.map((e, i) => ({ fracao: e.fracao, classe: `funil-${i + 1}${e.gargalo ? ' funil-gargalo' : ''}` })), 'medidor medidor-funil'));
    const lista = el('ol', 'funil-etapas');
    funil.etapas.forEach((e, i) => {
      const li = el('li', `funil-etapa${e.gargalo ? ' funil-etapa-gargalo' : ''}`);
      const rotulo = el('div', 'funil-rotulo');
      rotulo.append(el('span', `funil-marca funil-${i + 1}${e.gargalo ? ' funil-gargalo' : ''}`), el('span', null, `${i + 1}. ${e.rotulo}`));
      if (e.gargalo) rotulo.append(el('span', 'etiqueta etiqueta-gargalo', 'gargalo'));
      li.append(rotulo, valorEmPartes(e.valor, 'funil-valor'), el('div', 'apoio', `${Math.round(e.fracao * 100)}% do tempo`));
      lista.append(li);
    });
    no.append(lista, el('p', 'apoio funil-total', `Soma das medianas: ${funil.total}. As etapas se sobrepõem quando as tarefas andam em paralelo.`));
  });
}

// ---------- 5. Métricas por grupo ----------

// Ordem de atenção: o que custa retrabalho e o que falha vêm antes da vazão.
// "Dependência de você" e o funil têm seção própria, acima.
const ORDEM_GRUPOS = ['retrabalho', 'confiabilidade', 'vazao', 'saude', 'conhecimento'];

const grupoAberto = (id) => (typeof gruposAbertos[id] === 'boolean' ? gruposAbertos[id] : !matchMedia(ESTREITO).matches);

function alternarGrupo(id, aberto) {
  gruposAbertos = { ...gruposAbertos, [id]: aberto };
  guardar(CHAVES.grupos, JSON.stringify(gruposAbertos));
  const secaoNo = document.querySelector(`.grupo-${CSS.escape(id)}`);
  if (!secaoNo) return;
  secaoNo.classList.toggle('grupo-fechado', !aberto);
  secaoNo.querySelector('.grupo-botao').setAttribute('aria-expanded', String(aberto));
  secaoNo.querySelector('.celulas-moldura').hidden = !aberto;
}

function desenharMetricas(grupos) {
  const visiveis = ORDEM_GRUPOS.map((id) => grupos.find((x) => x.id === id)).filter(Boolean);
  secao('metricas', visiveis, (no) => {
    for (const g of visiveis) {
      const aberto = grupoAberto(g.id);
      const secaoNo = el('section', `painel grupo grupo-${g.id}${aberto ? '' : ' grupo-fechado'}`);
      const idTitulo = `grupo-${g.id}`;
      const topo = el('div', 'painel-topo');
      const titulo = el('h3', 'grupo-titulo');
      titulo.id = idTitulo;
      const botao = el('button', 'grupo-botao', g.rotulo);
      botao.type = 'button';
      botao.dataset.foco = idTitulo;
      botao.setAttribute('aria-expanded', String(aberto));
      botao.addEventListener('click', () => alternarGrupo(g.id, botao.getAttribute('aria-expanded') !== 'true'));
      titulo.append(botao);
      const fora = g.cartoes.filter((c) => c.meta && !c.meta.dentro).length;
      topo.append(titulo);
      if (fora) topo.append(el('span', 'etiqueta etiqueta-fora', `${fora} fora da meta`));
      secaoNo.setAttribute('aria-labelledby', idTitulo);
      const lista = el('ul', 'celulas');
      for (const c of g.cartoes) lista.append(celula(c));
      const moldura = el('div', 'celulas-moldura');
      moldura.hidden = !aberto;
      moldura.append(lista);
      secaoNo.append(topo, moldura);
      no.append(secaoNo);
    }
  });
}

// Leva à célula da métrica no grupo: sai do plantão, abre o grupo e põe o foco nela.
function irParaMetrica(id) {
  modoPlantao(false, true);
  const alvo = document.querySelector(`#metricas [data-metrica="${CSS.escape(id)}"], #dependencia-indicadores [data-metrica="${CSS.escape(id)}"]`);
  if (!alvo) return;
  const grupo = alvo.closest('.grupo');
  const idGrupo = grupo ? [...grupo.classList].find((c) => c.startsWith('grupo-') && c !== 'grupo-fechado')?.slice(6) : null;
  if (idGrupo) alternarGrupo(idGrupo, true);
  alvo.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  alvo.focus({ preventScroll: true });
}

// ---------- 6. Features, agentes, PRs e issues ----------

function desenharFeatures(itens) {
  contar('features-conta', itens.length);
  secao('features', itens, (no) => {
    if (!itens.length) { semItens(no, 'Nenhuma feature em andamento neste escopo.'); return; }
    const lista = el('ul', 'lista');
    for (const f of itens) {
      const li = el('li', `feature ${classeTom(f.tom)}`);
      const topo = el('div', 'feature-topo');
      const nome = el('div', 'feature-nome');
      nome.append(textoOuLink(f.nome, f.link, 'linha-link'));
      topo.append(nome, el('div', 'feature-conta', `${f.feitas} de ${f.total} tarefas`));

      const pct = Math.max(0, Math.min(100, Number(f.pct) || 0));
      const barra = barraProporcao([{ fracao: pct / 100, classe: 'medidor-tom' }]); // "N de M tarefas" já diz o progresso

      const pe = el('div', 'feature-pe');
      pe.append(el('div', 'estado', f.estado), el('span', 'apoio', `${f.projeto} · issue ${f.issue}`));
      li.append(topo, barra, pe);
      const tempo = [f.atividade, f.previsao].filter(Boolean).join(' · ');
      if (tempo) li.append(el('div', 'apoio feature-tempo', tempo));
      lista.append(li);
    }
    no.append(lista);
  });
}

function desenharAgentes(v) {
  const itens = v.agentes;
  contar('agentes-conta', itens.length);
  secao('agentes', itens, (no) => {
    if (!itens.length) { semItens(no, 'Nenhum agente ativo neste escopo.'); return; }
    const lista = el('ul', 'lista-linhas');
    for (const a of itens) {
      const li = el('li', `agente ${classeTom(a.tom)}`);
      const quem = el('div', 'agente-quem');
      quem.append(el('div', 'agente-nome', a.nome), el('div', 'apoio', [a.projeto, a.alvo, a.atividade].filter(Boolean).join(' · ')));
      li.append(quem, el('div', 'estado', a.estado));
      lista.append(li);
    }
    no.append(lista);
  });
  secao('batimentos', v.batimentos, (no) => {
    if (!v.batimentos.length) return;
    no.append(el('h3', 'mini-titulo batimentos-titulo', 'Última execução por agente'),
      listaDetalhe(v.batimentos.map((b) => ({ rotulo: b.nome, valor: [b.ultima || 'sem horário', b.onde && `em ${b.onde}`, `${b.execucoes} ${b.execucoes === 1 ? 'execução' : 'execuções'}`].filter(Boolean).join(' · ') }))),
      ...(v.batimentos.some((b) => b.aproximada) ? [el('p', 'apoio', '≈: a linha está no corpo da issue mãe, que não guarda horário; vale a última edição dela.')] : []));
  });
}

const SITUACOES = {
  rodando: ['Rodando', 'ok'], 'esperando-voce': ['Esperando você', 'atencao'], 'sem-sinal': ['Sem sinal', 'erro'],
  ocioso: ['Ocioso', 'neutro'], encerrada: ['Encerrada', 'neutro'],
};
const ESTADOS_EXECUCAO = { rodando: 'rodando', concluido: 'concluído', falhou: 'falhou', interrompido: 'interrompido' };
const numeroCurto = (n) => (n >= 1_000_000 ? `${(n / 1_000_000).toFixed(1).replace('.', ',')} mi` : n >= 1000 ? `${Math.round(n / 1000)} mil` : String(n));

// Texto que anda sozinho no relógio de 1 s.
function decorrido(prefixo, desdeIso, classe = 'decorrido') {
  const ms = Date.parse(desdeIso);
  const no = el('span', classe, `${prefixo}${formatarDecorrido(Date.now() - ms)}`);
  no.dataset.desde = String(ms);
  no.dataset.prefixo = prefixo;
  return no;
}

function posicionarLinha(linha, agora) {
  const de = Number(linha.dataset.de);
  const ate = linha.dataset.ate === 'agora' ? agora : Number(linha.dataset.ate);
  for (const b of linha.querySelectorAll('.barra')) {
    const { esquerda, largura } = posicaoDaBarra(Number(b.dataset.ini), b.dataset.fim ? Number(b.dataset.fim) : null, de, ate);
    b.style.left = `${esquerda}%`;
    b.style.width = `${largura}%`;
  }
}

function linhaDoTempo(s) {
  const ativa = s.situacao === 'rodando' || s.situacao === 'esperando-voce';
  const de = Math.min(Date.parse(s.inicio), ...s.agentes.map((a) => Date.parse(a.inicio)));
  const linha = el('div', 'linha-tempo');
  linha.dataset.de = String(de);
  linha.dataset.ate = ativa ? 'agora' : String(Date.parse(s.atualizado));
  linha.setAttribute('role', 'img');
  linha.setAttribute('aria-label', `Linha do tempo da sessão: ${s.agentes.length} execuções de agente`);
  for (const f of faixasDaSessao(s.agentes)) {
    const faixa = el('div', 'faixa');
    const trilho = el('div', 'faixa-trilho');
    for (const a of f.execucoes) {
      const b = el('span', `barra barra-${a.estado}`);
      b.dataset.ini = String(Date.parse(a.inicio));
      if (a.fim) b.dataset.fim = String(Date.parse(a.fim));
      else if (a.estado !== 'rodando') b.dataset.fim = String(Date.parse(s.atualizado));
      b.title = [nomeDoAgente(a.agente), a.alvo, ESTADOS_EXECUCAO[a.estado]].filter(Boolean).join(' · ');
      trilho.append(b);
    }
    faixa.append(el('span', 'faixa-nome', nomeDoAgente(f.agente)), trilho);
    linha.append(faixa);
  }
  posicionarLinha(linha, Date.now());
  return linha;
}

function cartaoDaSessao(s, geral) {
  const [rotulo, tom] = SITUACOES[s.situacao];
  const li = el('li', `sessao sessao-${s.situacao}`);
  const topo = el('div', 'sessao-topo');
  const selo = el('span', 'selo-vivo', rotulo);
  selo.dataset.tom = tom;
  topo.append(selo, el('strong', 'sessao-papel', s.papel === 'orquestrador' ? 'Orquestrador' : 'Sessão'));
  if (geral) topo.append(el('span', 'apoio', s.projeto));
  if (s.feature) topo.append(textoOuLink(`feature #${s.feature}`, s.linkFeature, 'sessao-feature'));
  topo.append(el('span', 'apoio', s.maquina === 'nuvem' ? 'na nuvem' : 'local'));
  const id = textoOuLink(`sessão ${s.sessao}`, s.link, 'sessao-id');
  id.classList.add('apoio');
  topo.append(id);
  li.append(topo);

  const linhaInfo = el('p', 'apoio sessao-info');
  linhaInfo.append(decorrido('começou há ', s.inicio), document.createTextNode(' · '), decorrido('última atividade há ', s.ultima?.quando ?? s.atualizado));
  if (s.ultima && (s.situacao === 'rodando' || s.situacao === 'esperando-voce')) {
    linhaInfo.append(document.createTextNode(` · ${s.ultima.ferramenta}${s.ultima.agente ? ` (${nomeDoAgente(s.ultima.agente)})` : ''}`));
  }
  li.append(linhaInfo);
  if (s.situacao === 'esperando-voce') li.append(el('p', 'sessao-motivo', s.motivo ?? 'A sessão está parada esperando você.'));
  if (s.situacao === 'sem-sinal') li.append(el('p', 'sessao-motivo', 'Sem publicar há mais de 10 minutos: a sessão pode ter caído ou perdido a rede.'));

  // Sessão caída, ociosa ou encerrada: o último "rodando" que ela publicou não está mais rodando.
  const viva = s.situacao === 'rodando' || s.situacao === 'esperando-voce';
  const rodando = viva ? s.agentes.filter((a) => a.estado === 'rodando') : [];
  if (rodando.length) {
    const lista = el('ul', 'execucoes-agora');
    for (const a of rodando) {
      const item = el('li', 'execucao-agora');
      const nome = el('span', 'execucao-nome', nomeDoAgente(a.agente));
      const detalhe = el('span', 'apoio', [a.alvo, a.descricao && a.descricao !== a.alvo ? a.descricao : null].filter(Boolean).join(' · '));
      const extra = el('span', 'apoio', [a.ultimaFerramenta, a.ferramentas ? `${a.ferramentas} ferramentas` : null].filter(Boolean).join(' · '));
      item.append(nome, detalhe, decorrido('', a.inicio, 'cronometro'), extra);
      lista.append(item);
    }
    li.append(lista);
  } else if (s.situacao === 'rodando') {
    li.append(el('p', 'apoio', 'Sessão principal trabalhando, sem subagente no momento.'));
  }
  if (s.agentes.length) li.append(linhaDoTempo(s));

  const total = s.ferramentas.reduce((t, [, n]) => t + n, 0);
  const det = el('details', 'sessao-detalhe');
  det.dataset.chave = `ao-vivo-${s.projeto}-${s.sessao}`;
  const resumo = [`${s.agentes.length} ${s.agentes.length === 1 ? 'execução' : 'execuções'}`, `${total} ferramentas`];
  if (s.falhas) resumo.push(`${s.falhas} ${s.falhas === 1 ? 'falha' : 'falhas'}`);
  if (s.tokens) resumo.push(`${numeroCurto(s.tokens.entrada + s.tokens.saida)} tokens`);
  det.append(el('summary', null, `Detalhes: ${resumo.join(' · ')}`));
  if (s.ferramentas.length) {
    const chips = el('ul', 'chips');
    for (const [nome, n] of s.ferramentas) chips.append(el('li', 'chip', `${nome} ${n}`));
    det.append(el('h3', 'mini-titulo', 'Ferramentas'), chips);
  }
  if (s.tokens) {
    det.append(el('h3', 'mini-titulo', 'Tokens da sessão principal'), listaDetalhe([
      { rotulo: 'Entrada', valor: numeroCurto(s.tokens.entrada) }, { rotulo: 'Saída', valor: numeroCurto(s.tokens.saida) },
      { rotulo: 'Cache', valor: numeroCurto(s.tokens.cache) }]));
  }
  if (s.agentes.length) {
    det.append(el('h3', 'mini-titulo', 'Execuções'));
    const lista = el('ul', 'lista-linhas execucoes');
    for (const a of [...s.agentes].reverse()) {
      const fim = a.fim ? Date.parse(a.fim) : null;
      const duracao = fim ? formatarDecorrido(fim - Date.parse(a.inicio)) : null;
      const item = el('li', `execucao execucao-${a.estado}`);
      item.append(el('span', 'execucao-nome', nomeDoAgente(a.agente)),
        el('span', 'apoio', [a.alvo, ESTADOS_EXECUCAO[a.estado], duracao, a.ferramentas ? `${a.ferramentas} ferramentas` : null, a.tokens ? `${numeroCurto(a.tokens)} tokens` : null].filter(Boolean).join(' · ')));
      if (!fim && a.estado === 'rodando') item.append(decorrido('', a.inicio, 'cronometro'));
      lista.append(item);
    }
    det.append(lista);
  }
  li.append(det);
  return li;
}

let escopoVisivel = 'geral';
function desenharAoVivo() {
  if (!estado.doc) return;
  const id = escopoVisivel;
  const geral = id === 'geral';
  const sessoes = aoVivo.sessoes.filter((s) => geral || s.projeto === id);
  const n = contarSessoes(sessoes);
  const conta = $('ao-vivo-conta');
  conta.hidden = !(n.agentes || n['esperando-voce']);
  conta.textContent = String(n.agentes + n['esperando-voce']);
  conta.setAttribute('aria-label', `${n.agentes} agentes rodando, ${n['esperando-voce']} sessões esperando você`);
  // A chave não leva os tempos: o relógio cuida deles sem redesenhar.
  secao('ao-vivo', { id, sessoes, canais: aoVivo.canais, erro: aoVivo.erro, exemplo: aoVivo.exemplo, lido: Boolean(aoVivo.lidoEm) }, (no) => {
    if (aoVivo.exemplo) no.append(el('p', 'apoio', 'Exemplo: sessões inventadas. Com token e o canal ao vivo ligado, aparecem as suas.'));
    if (aoVivo.erro) no.append(el('p', 'apoio sessao-motivo', `Canal ao vivo: ${aoVivo.erro}`));
    if (!aoVivo.lidoEm) { semItens(no, 'Lendo o canal ao vivo…'); return; }
    if (aoVivo.canais === 0) {
      semItens(no, 'Nenhum projeto com o canal ao vivo ligado. Ponha "ao-vivo: sim" no config.md do projeto (agent-core v7 ou mais novo).');
      return;
    }
    if (!sessoes.length) { semItens(no, 'Nenhuma sessão de agentes nas últimas 24 horas.', 'ok'); return; }
    const lista = el('ul', 'sessoes');
    for (const s of sessoes) lista.append(cartaoDaSessao(s, geral));
    no.append(lista);
  });
  tique();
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
  contar('prs-conta', itens.length);
  secao('prs', itens, (no) => {
    if (!itens.length) { semItens(no, 'Nenhum PR aberto neste escopo.'); return; }
    const { caixa, tbody } = tabela('PRs abertos', 'tabela-prs', ['PR', 'Projeto', 'Tipo', 'Estado', 'Aberto', 'Prova']);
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
      const idade = celulaTabela('td', 'celula-idade', p.idade.replace(/^aberto /, ''), 'cell');
      idade.dataset.rotulo = 'aberto ';
      tr.append(pr, celulaTabela('td', 'celula-projeto', p.projeto, 'cell'), celulaTabela('td', 'celula-tipo', p.tipo, 'cell'),
        estadoPr, idade, celulaTabela('td', 'celula-apoio', p.prova, 'cell'));
      tbody.append(tr);
    }
    no.append(caixa);
  });
}

const COLUNAS_ISSUES = [['pronto', 'Pronta'], ['emAndamento', 'Andamento'], ['revisao', 'Revisão'], ['aguardandoMerge', 'Merge'], ['bloqueada', 'Bloqueada']];

function desenharIssues(itens) {
  secao('issues', itens, (no) => {
    if (!itens.length) { semItens(no, 'Nenhuma issue aberta neste escopo.'); return; }
    const { caixa, tbody } = tabela('Issues abertas por estado', 'tabela-issues', ['Projeto', ...COLUNAS_ISSUES.map(([, r]) => r)]);
    let temIdade = false;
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
        if (n > 0 && i.paradaHa[campo]) { td.append(el('span', 'celula-parada', i.paradaHa[campo])); temIdade = true; }
        tr.append(td);
      }
      tbody.append(tr);
    }
    no.append(caixa);
    if (temIdade) no.append(el('p', 'apoio tabela-nota', 'Abaixo de cada número: há quanto tempo a issue mais parada daquele estado não é atualizada.'));
  });
}

// ---------- 7. Incidentes, comparação e histórico ----------

function desenharIncidentes(itens) {
  contar('incidentes-conta', itens.length);
  secao('incidentes', itens, (no) => {
    if (!itens.length) { semItens(no, 'Nenhum incidente resolvido no período.'); return; }
    const lista = el('ul', 'lista-linhas');
    for (const q of itens) lista.append(linhaItem('incidente', { titulo: q.titulo, link: q.link, detalhe: `${q.projeto} · ${q.detalhe} · resolvido em ${q.quando}`, lado: `durou ${q.duracao}` }));
    no.append(lista);
  });
}

function desenharComparacao(comparacao) {
  $('s-comparacao').hidden = !comparacao;
  $('s-incidentes').classList.toggle('c-12', !comparacao);
  $('s-incidentes').classList.toggle('c-5', Boolean(comparacao));
  secao('comparacao', comparacao, (no) => {
    if (!comparacao) return;
    const { caixa, tbody } = tabela('Projetos lado a lado', 'tabela-comparacao', ['Projeto', 'Versão', ...comparacao.colunas]);
    for (const l of comparacao.linhas) {
      const tr = linhaTabela();
      const projeto = celulaTabela('th', null, l.projeto, 'rowheader');
      projeto.scope = 'row';
      const versao = celulaTabela('td', 'celula-versao', l.versao || '–', 'cell');
      versao.dataset.rotulo = 'Versão';
      tr.append(projeto, versao);
      l.valores.forEach((c, k) => {
        const td = celulaTabela('td', `celula-numero${c.tom ? ` meta-${c.tom}` : ''}`, c.texto, 'cell');
        td.dataset.rotulo = comparacao.colunas[k];
        if (c.tom && c.tom !== 'ok') td.append(el('span', 'so-leitor', ` (${PALAVRA_META[c.tom]} da meta)`));
        tr.append(td);
      });
      tbody.append(tr);
    }
    no.append(caixa);
  });
}

// Áreas empilhadas das issues abertas por estado, dia a dia (fluxo acumulado do trabalho em curso).
const ESTADOS_FLUXO = [['pronto', 'Pronta'], ['emAndamento', 'Andamento'], ['revisao', 'Revisão'], ['aguardandoMerge', 'Merge'], ['bloqueada', 'Bloqueada']];
function areasEmpilhadas(series) {
  const n = series[0].valores.length;
  const L = 300; const A = 80;
  const totais = Array.from({ length: n }, (_, k) => series.reduce((a, s) => a + s.valores[k], 0));
  const teto = Math.max(1, ...totais);
  const x = (k) => Number(((k / Math.max(1, n - 1)) * L).toFixed(1));
  const y = (v) => Number((A - (v / teto) * A).toFixed(1));
  const no = svg('svg', { viewBox: `0 0 ${L} ${A}`, preserveAspectRatio: 'none', class: 'fluxo', 'aria-hidden': 'true', focusable: 'false' });
  const base = new Array(n).fill(0);
  series.forEach((s, i) => {
    const topo = base.map((b, k) => b + s.valores[k]);
    const ida = topo.map((v, k) => `${x(k)},${y(v)}`);
    const volta = base.map((v, k) => `${x(k)},${y(v)}`).reverse();
    no.append(svg('polygon', { class: `fluxo-${i + 1}`, points: [...ida, ...volta].join(' ') }));
    topo.forEach((v, k) => { base[k] = v; });
  });
  return no;
}

function desenharHistorico(id) {
  const historico = fonte ? lerJson(CHAVES.historico, []) : [];
  const h = serieDoHistorico(historico, id);
  $('historico-apoio').textContent = h.dias.length ? `${h.dias.length} ${h.dias.length === 1 ? 'dia guardado' : 'dias guardados'} neste aparelho (até 90)` : '';
  secao('historico', { h, vivo: Boolean(fonte) }, (no) => {
    if (!fonte) { semItens(no, 'O histórico é guardado neste aparelho a partir das leituras ao vivo. Com dados de exemplo, não há histórico.'); return; }
    if (h.dias.length < 2) { semItens(no, 'O histórico começa hoje: um ponto por dia em que o painel for aberto. Com dois dias, os gráficos aparecem aqui.'); return; }
    const fluxo = el('div', 'historico-fluxo');
    fluxo.append(el('h3', 'mini-titulo', `Issues abertas por estado, de ${h.dias[0]} a ${h.dias[h.dias.length - 1]}`), areasEmpilhadas(h.issues));
    const legenda = el('p', 'legenda');
    h.issues.forEach((s, i) => {
      const item = el('span', `legenda-item legenda-fluxo-${i + 1}`, `${ESTADOS_FLUXO[i][1]}: ${s.valores[s.valores.length - 1]}`);
      legenda.append(item);
    });
    fluxo.append(legenda);
    no.append(fluxo);

    const grade = el('ul', 'historico-metricas');
    for (const m of h.metricas) {
      const li = el('li', 'historico-metrica');
      li.append(el('div', 'celula-rotulo', m.rotulo), valorEmPartes(m.atual || '–', 'celula-valor'));
      const spark = sparkline(m.valores);
      li.append(spark ?? el('div', 'apoio', 'poucos pontos'));
      grade.append(li);
    }
    no.append(grade);
    const trocas = h.trocas.map((t, k) => (t ? `${h.dias[k]}: ${t}` : '')).filter(Boolean);
    if (trocas.length) no.append(el('p', 'apoio', `Mudança de versão do agent-core: ${trocas.join('; ')}.`));
    no.append(el('p', 'apoio', 'Os indicadores do histórico são os da janela de 7 dias, um ponto por dia.'));
  });
}

// ---------- Preferências de exibição ----------

// A linha que explica cada métrica fica guardada até o dono pedir: o painel é denso por padrão.
function mostrarDefinicoes(ligado, lembrar) {
  document.body.classList.toggle('com-definicoes', ligado);
  $('btn-definicoes').setAttribute('aria-pressed', String(ligado));
  if (lembrar) guardar(CHAVES.definicoes, ligado ? '1' : '0');
}

// Plantão: só o que pede ação (o que quebrou, o estado, "Sua vez" e os indicadores do resumo).
function modoPlantao(ligado, lembrar) {
  document.body.classList.toggle('modo-plantao', ligado);
  $('btn-plantao').setAttribute('aria-pressed', String(ligado));
  if (lembrar) guardar(CHAVES.plantao, ligado ? '1' : '0');
}

function irParaSecao(id) {
  const alvo = $(id);
  if (!alvo || alvo.hidden) return;
  alvo.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  alvo.focus({ preventScroll: true });
}

// ---------- Escopo e janela ----------

function escolherEscopo(id, { doHash = false } = {}) {
  estado.escopo = id || 'geral';
  guardar(CHAVES.escopo, estado.escopo);
  if (!doHash) {
    try { history.replaceState(null, '', `#${encodeURIComponent(estado.escopo)}`); } catch { /* sem histórico */ }
  }
  desenhar();
}

function escolherDias(n) {
  if (!PERIODOS.includes(n) || n === dias()) return;
  guardar(CHAVES.dias, String(n));
  esquecer(CHAVES.ultimo); // a última leitura guardada é de outra janela
  recomecar();
}

// ---------- Exportação ----------

function nomeDoArquivo(extensao) {
  return `mission-control-${estado.escopo}-${(estado.doc?.geradoEm ?? '').slice(0, 10)}.${extensao}`;
}
function baixar(nome, tipo, texto) {
  const url = URL.createObjectURL(new Blob([texto], { type: tipo }));
  const a = el('a');
  a.href = url;
  a.download = nome;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
function exportar(formato) {
  if (!estado.doc) return;
  if (formato === 'json') { baixar(nomeDoArquivo('json'), 'application/json', JSON.stringify(estado.doc, null, 2)); return; }
  const texto = exportarMarkdown(estado.doc, estado.escopo, opcoesDaVisao());
  if (formato === 'md') { baixar(nomeDoArquivo('md'), 'text/markdown', texto); return; }
  const avisar = (mensagem) => { estado.aviso = { tipo: 'info', mensagem, extra: '', lista: [], acao: null }; desenharAviso(); };
  (navigator.clipboard?.writeText(texto) ?? Promise.reject(new Error('sem área de transferência')))
    .then(() => avisar('Resumo copiado em Markdown.'), () => avisar('Este navegador não deixou copiar. Use "Baixar Markdown".'));
}

// ---------- Configurações ----------

function abrirConfig() {
  const temToken = Boolean(guardado(CHAVES.token));
  const campoToken = $('campo-token');
  campoToken.value = '';
  campoToken.placeholder = temToken ? 'token salvo' : PREFIXO_TOKEN;
  $('campo-dono').value = dono();
  $('campo-repos').value = repos();
  $('campo-intervalo').value = String(intervaloMs() / 1000);
  $('campo-expira').value = guardado(CHAVES.expira) ?? '';
  $('campo-vault').value = guardado(CHAVES.vault) ?? '';
  $('campo-ciexterno').value = guardado(CHAVES.ciExterno) ?? '';
  $('campo-bots').value = guardado(CHAVES.bots) ?? '';
  $('campo-metas').value = guardado(CHAVES.metas) ?? '';
  $('campo-metas').placeholder = metasEmTexto(METAS);
  $('campo-notificar').checked = guardado(CHAVES.notificar) === '1';
  $('campo-graphql').checked = guardado(CHAVES.graphql) === '1';
  for (const id of ['erro-token', 'erro-metas']) $(id).hidden = true;
  $('config-estado').textContent = temToken
    ? 'Há um token salvo neste aparelho. Deixe o campo vazio para manter o mesmo.'
    : 'Nenhum token salvo: o painel mostra dados de exemplo.';
  // Em github.io, o armazenamento é da conta inteira, não só deste painel.
  const compartilhada = location.hostname.endsWith('.github.io');
  $('config-origem').hidden = !compartilhada;
  $('config-host').textContent = location.hostname;
  desenharSaude();
  const d = $('config');
  if (!d.open) d.showModal();
}

function desenharSaude() {
  const linhas = [];
  const c = ultimoUso?.ciclo;
  if (c) {
    linhas.push({ rotulo: 'Última leitura', valor: `${(c.ms / 1000).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} s` },
      { rotulo: 'Pedidos ao GitHub na leitura', valor: `${c.requisicoes} (${c.semCusto} sem custo)` },
      { rotulo: 'Projetos lidos por inteiro / sem mudança', valor: `${c.lidos} / ${c.pulados}` });
  }
  if (ultimoUso) linhas.push({ rotulo: 'Limite restante da API', valor: ultimoUso.restante ?? 'desconhecido' });
  const ate = validadeDoToken();
  if (fonte) linhas.push({ rotulo: 'Validade do token', valor: ate === null ? 'não informada' : formatarData(new Date(ate).toISOString()).slice(0, 10) });
  linhas.push({ rotulo: 'Histórico guardado', valor: `${lerJson(CHAVES.historico, []).length} dias` });
  if (!fonte) linhas.unshift({ rotulo: 'Fonte', valor: 'dados de exemplo' });
  const dl = limpar($('config-saude'));
  for (const l of linhas) {
    const linha = el('div');
    linha.append(el('dt', null, l.rotulo), el('dd', null, l.valor));
    dl.append(linha);
  }
}

function fecharConfig() {
  $('campo-token').value = '';
  const d = $('config');
  if (d.open) d.close();
}

function erroDoCampo(id, mensagem) {
  const no = $(id);
  no.textContent = mensagem;
  no.hidden = !mensagem;
}

function salvarConfig(evento) {
  evento.preventDefault(); // nada é enviado: os valores só vão para o localStorage
  const token = $('campo-token').value.trim();
  erroDoCampo('erro-token', token && !token.startsWith(PREFIXO_TOKEN)
    ? `Use um token fine-grained, que começa com ${PREFIXO_TOKEN}. O token clássico dá acesso amplo demais.` : '');
  const metasLidas = lerMetas($('campo-metas').value);
  erroDoCampo('erro-metas', metasLidas.erros.length ? `Não entendi: ${metasLidas.erros.slice(0, 3).join('; ')}. Use "id = valor", com o id de uma métrica que tem direção.` : '');
  if (!$('erro-token').hidden) { $('campo-token').focus(); return; }
  if (!$('erro-metas').hidden) { $('campo-metas').closest('details').open = true; $('campo-metas').focus(); return; }

  const novoDono = $('campo-dono').value.trim() || PADRAO.dono;
  const novosRepos = listaDeRepos($('campo-repos').value).join(', ');
  const intervalo = INTERVALOS.includes(Number($('campo-intervalo').value)) ? $('campo-intervalo').value : String(PADRAO.intervalo);
  const outros = [[CHAVES.expira, $('campo-expira').value], [CHAVES.vault, $('campo-vault').value.trim()],
    [CHAVES.ciExterno, listaDeRepos($('campo-ciexterno').value).join(', ')], [CHAVES.bots, listaDeRepos($('campo-bots').value).join(', ')],
    [CHAVES.metas, $('campo-metas').value.trim()], [CHAVES.notificar, $('campo-notificar').checked ? '1' : '0'],
    [CHAVES.graphql, $('campo-graphql').checked ? '1' : '0']];
  // Fonte nova (token, dono, repositórios ou o que muda a leitura): a última leitura guardada não vale mais.
  const mudouFonte = Boolean(token) || novoDono !== dono() || novosRepos !== repos()
    || outros.slice(1, 4).some(([k, v]) => v !== (guardado(k) ?? ''));
  if (mudouFonte) { esquecer(CHAVES.ultimo); cacheGuardado.apagar(); }
  let salvou = guardar(CHAVES.dono, novoDono) && guardar(CHAVES.repos, novosRepos) && guardar(CHAVES.intervalo, intervalo);
  for (const [k, v] of outros) salvou = guardar(k, v) && salvou;
  if (token) salvou = guardar(CHAVES.token, token) && salvou;
  // A permissão de aviso só pode ser pedida num gesto do dono: este envio do formulário.
  if ($('campo-notificar').checked && globalThis.Notification?.permission === 'default') {
    try { Notification.requestPermission()?.catch?.(() => {}); } catch { /* sem avisos neste navegador */ }
  }
  fecharConfig();
  if (!salvou) {
    estado.aviso = { tipo: 'erro', mensagem: 'Este navegador não deixou guardar as configurações neste aparelho.', extra: '', lista: [], acao: 'config' };
    desenhar();
    return;
  }
  desenhado.clear(); // as metas mudam o que cada cartão mostra
  recomecar();
}

function apagarConfig() {
  apagarTudo();
  gruposAbertos = {};
  mostrarDefinicoes(false, false);
  modoPlantao(matchMedia(ESTREITO).matches, false);
  fecharConfig();
  estado.escopo = 'geral';
  try { navigator.clearAppBadge?.()?.catch?.(() => {}); } catch { /* sem selo */ }
  try { history.replaceState(null, '', location.pathname + location.search); } catch { /* sem histórico */ }
  recomecar({ tipo: 'info', mensagem: 'Token e dados apagados deste aparelho. Mostrando dados de exemplo.', extra: '', lista: [], acao: null });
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
  estado.velho = false;
  estado.situacao = fonte ? 'reconectando' : 'exemplo';
  estado.aviso = null;
  desenhar();
  ciclo().then(() => { if (avisoSeDerCerto && estado.situacao === 'exemplo') { estado.aviso = avisoSeDerCerto; desenharAviso(); } });
}

// ---------- Service worker ----------

// Com Trusted Types exigido pela CSP, a única URL de script que a página aceita é o próprio sw.js.
function registrarServiceWorker() {
  if (!('serviceWorker' in navigator)) return;
  let endereco = 'sw.js';
  try {
    const politica = window.trustedTypes?.createPolicy('mc', { createScriptURL: (u) => { if (u !== 'sw.js') throw new TypeError('script não permitido'); return u; } });
    if (politica) endereco = politica.createScriptURL('sw.js');
  } catch { /* política já criada ou navegador sem Trusted Types */ }
  // Um service worker novo assumiu a página aberta: o código em uso ainda é o antigo.
  if (navigator.serviceWorker.controller) {
    navigator.serviceWorker.addEventListener('controllerchange', () => { estado.novaVersao = true; desenharAviso(); });
  }
  navigator.serviceWorker.register(endereco).catch(() => { /* sw.js ainda não publicado */ });
}

// ---------- Início ----------

function iniciar() {
  CHAVES_ANTIGAS.forEach(esquecer);
  $('btn-atualizar').addEventListener('click', () => ciclo({ completo: true }));
  $('btn-config').addEventListener('click', abrirConfig);
  $('aviso-acao').addEventListener('click', (e) => {
    const acao = e.currentTarget.dataset.acao;
    if (acao === 'config') abrirConfig(); else if (acao === 'recarregar') location.reload(); else ciclo({ completo: true });
  });
  $('config-form').addEventListener('submit', salvarConfig);
  $('config-fechar').addEventListener('click', fecharConfig);
  $('config-apagar').addEventListener('click', apagarConfig);
  $('config').addEventListener('close', () => { $('campo-token').value = ''; });
  $('btn-definicoes').addEventListener('click', () => mostrarDefinicoes(!document.body.classList.contains('com-definicoes'), true));
  $('btn-plantao').addEventListener('click', () => modoPlantao(!document.body.classList.contains('modo-plantao'), true));
  for (const b of $('periodos').querySelectorAll('button')) b.addEventListener('click', () => escolherDias(Number(b.dataset.dias)));
  for (const b of $('atalhos').querySelectorAll('button')) b.addEventListener('click', () => irParaSecao(b.dataset.alvo));
  $('btn-copiar').addEventListener('click', () => exportar('copiar'));
  $('btn-exportar-md').addEventListener('click', () => exportar('md'));
  $('btn-exportar-json').addEventListener('click', () => exportar('json'));
  mostrarDefinicoes(guardado(CHAVES.definicoes) === '1', false);
  // No celular, o plantão é o padrão até o dono escolher.
  const plantao = guardado(CHAVES.plantao);
  modoPlantao(plantao === null ? matchMedia(ESTREITO).matches : plantao === '1', false);
  // O "#" da página guarda o projeto escolhido: o atalho leva o foco sem mexer nele.
  $('pular').addEventListener('click', (e) => { e.preventDefault(); $('conteudo').focus(); });

  window.addEventListener('hashchange', () => {
    const id = escopoDoHash();
    if (id && id !== estado.escopo) escolherEscopo(id, { doHash: true });
  });
  document.addEventListener('visibilitychange', aoMudarVisibilidade);
  window.addEventListener('online', () => { if (fonte && document.visibilityState === 'visible') ciclo(); });
  // Sem conexão: só marca o estado. O laço continua agendado (com a espera crescente das falhas),
  // porque o evento "online" nem sempre chega, como no app instalado do iPhone.
  window.addEventListener('offline', () => {
    if (!fonte || !['ao-vivo', 'pausado'].includes(estado.situacao)) return;
    estado.situacao = 'reconectando';
    desenharCabecalho();
  });

  novaFonte();
  // Com token, mostra logo a última leitura guardada enquanto busca a nova.
  const ultimo = fonte ? lerUltimo() : null;
  if (ultimo) { estado.doc = ultimo.doc; estado.lidoEm = ultimo.lidoEm; }
  estado.situacao = fonte ? 'reconectando' : 'exemplo';
  desenhar();
  ciclo();
  registrarServiceWorker();
}

iniciar();
