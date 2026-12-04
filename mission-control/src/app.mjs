// Tela do Mission Control: lê o metricas.json (exemplo ou repositório privado) e
// desenha o escopo escolhido. Só leitura. Toda a lógica de dados está em dados.mjs.
// Regras de segurança: dado do JSON só entra por textContent; link só para
// https://github.com/; o token nunca vai para URL, console ou DOM.

import { validar, listarEscopos, montarEscopo, lerExemplo, lerRemoto, formatarData } from './dados.mjs';

const CHAVES = { token: 'mc.token', repo: 'mc.repo', caminho: 'mc.caminho', ultimo: 'mc.ultimo', escopo: 'mc.escopo' };
const PADRAO = { repo: 'airbruno/mission-control-dados', caminho: 'metricas.json' };
const EXEMPLO = 'exemplo/metricas.json';
const PREFIXO_LINK = 'https://github.com/';
const INTERVALO_MINIMO_MS = 30_000; // entre leituras automáticas ao voltar para o app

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
    if (!u || typeof u !== 'object' || typeof u.lidoEm !== 'string') return null;
    if (validar(u.doc).length) return null;
    return u;
  } catch { return null; }
}

// ---------- DOM ----------

const $ = (id) => document.getElementById(id);

function el(tag, classe, texto) {
  const no = document.createElement(tag);
  if (classe) no.className = classe;
  if (texto !== undefined && texto !== null) no.textContent = String(texto);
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

// ---------- Estado ----------

const estado = {
  doc: null,       // documento em tela
  lidoEm: null,    // quando o painel leu esse documento (ISO)
  aviso: null,     // { tipo: 'erro' | 'info', mensagem, extra, acao: 'config' | 'repetir' | null }
  carregando: false,
  escopo: escopoInicial(),
};
let geracao = 0;          // descarta respostas de leituras antigas
let ultimaTentativa = 0;

function escopoDoHash() {
  try { return decodeURIComponent(location.hash.replace(/^#/, '')); } catch { return ''; }
}
function escopoInicial() {
  return escopoDoHash() || guardado(CHAVES.escopo) || 'geral';
}

// ---------- Leitura ----------

async function atualizar({ avisoSeDerCerto = null } = {}) {
  if (estado.carregando) return;
  const minha = ++geracao;
  estado.carregando = true;
  ultimaTentativa = Date.now();
  desenharCabecalho();

  const token = guardado(CHAVES.token);
  const r = token
    ? await lerRemoto({ token, repo: guardado(CHAVES.repo) || PADRAO.repo, caminho: guardado(CHAVES.caminho) || PADRAO.caminho })
    : await lerExemplo(EXEMPLO);
  if (minha !== geracao) return; // as configurações mudaram no meio da leitura

  estado.carregando = false;
  if (r.ok) {
    estado.doc = r.doc;
    estado.lidoEm = new Date().toISOString();
    estado.aviso = avisoSeDerCerto;
    if (token) guardar(CHAVES.ultimo, JSON.stringify({ doc: r.doc, lidoEm: estado.lidoEm }));
  } else {
    // O último documento bom continua na tela: o que já está aberto, senão o guardado.
    const ultimo = estado.doc ? { doc: estado.doc, lidoEm: estado.lidoEm } : (token ? lerUltimo() : null);
    estado.doc = ultimo ? ultimo.doc : null;
    estado.lidoEm = ultimo ? ultimo.lidoEm : null;
    estado.aviso = {
      tipo: 'erro',
      mensagem: r.mensagem,
      extra: ultimo && ultimo.lidoEm ? `Mostrando a última leitura de ${formatarData(ultimo.lidoEm)}.` : '',
      acao: token && (r.erro === 'token' || r.erro === 'caminho') ? 'config' : 'repetir',
    };
  }
  desenhar();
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
  desenharMetricas(v.grupos);
  desenharFeatures(v.features);
  desenharSuaVez(v.suaVez);
  desenharAgentes(v.agentes);
  desenharPrs(v.prs);
  desenharIssues(v.issues);
}

function desenharCabecalho() {
  const botao = $('btn-atualizar');
  botao.setAttribute('aria-disabled', String(estado.carregando));
  $('btn-atualizar-texto').textContent = estado.carregando ? 'Atualizando…' : 'Atualizar';

  const doc = estado.doc;
  $('selo-exemplo').hidden = !(doc && doc.exemplo === true);
  $('leitura').hidden = !doc;
  const nav = $('escopos');
  if (!doc) { limpar(nav); return; }

  const v = montarEscopo(doc, estado.escopo);
  $('gerado-em').textContent = v.geradoEm;
  $('ultima-leitura').textContent = formatarData(estado.lidoEm);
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

function semItens(no, texto) {
  no.append(el('p', 'sem-itens', texto));
}

function desenharQuebrou(itens) {
  const no = limpar($('quebrou'));
  if (!itens.length) { semItens(no, 'Nada quebrado neste escopo.'); return; }
  const lista = el('ul', 'alertas');
  for (const q of itens) {
    const li = el('li', 'alerta');
    const titulo = el('div', 'item-titulo');
    titulo.append(textoOuLink(q.titulo, q.link));
    li.append(el('div', 'alerta-projeto', q.projeto), titulo, el('div', 'item-detalhe', q.detalhe));
    lista.append(li);
  }
  no.append(lista);
}

function desenharMetricas(grupos) {
  const no = limpar($('metricas'));
  for (const g of grupos) {
    const secao = el('section', 'grupo');
    const idTitulo = `grupo-${g.id}`;
    const titulo = el('h3', 'grupo-titulo', g.rotulo);
    titulo.id = idTitulo;
    secao.setAttribute('aria-labelledby', idTitulo);
    const lista = el('ul', 'cartoes');
    for (const c of g.cartoes) {
      const li = el('li', 'cartao');
      if (c.semDados) li.classList.add('cartao-sem-dados');
      li.append(el('div', 'cartao-rotulo', c.rotulo), el('div', 'cartao-valor', c.valor));
      if (c.nota) li.append(el('div', 'cartao-nota', c.nota));
      if (c.detalhe.length) {
        li.classList.add('cartao-com-detalhe');
        const dl = el('dl', 'cartao-detalhe');
        for (const d of c.detalhe) {
          const linha = el('div');
          linha.append(el('dt', null, d.rotulo), el('dd', null, d.valor));
          dl.append(linha);
        }
        li.append(dl);
      }
      lista.append(li);
    }
    secao.append(titulo, lista);
    no.append(secao);
  }
}

function desenharFeatures(itens) {
  const no = limpar($('features'));
  if (!itens.length) { semItens(no, 'Nenhuma feature em andamento neste escopo.'); return; }
  const lista = el('ul', 'lista');
  for (const f of itens) {
    const li = el('li', `feature ${classeTom(f.tom)}`);
    const topo = el('div', 'feature-topo');
    const nome = el('div', 'feature-nome', `${f.nome} `);
    const origem = el('span', 'apoio', `${f.projeto} · `);
    origem.append(textoOuLink(`issue ${f.issue}`, f.link, 'linha-link'));
    nome.append(origem);
    topo.append(nome, el('div', 'feature-conta', `${f.feitas} de ${f.total} tarefas`));

    const barra = el('div', 'barra');
    barra.setAttribute('aria-hidden', 'true'); // o texto "N de M tarefas" já diz o progresso
    const cheio = el('span');
    const pct = Math.max(0, Math.min(100, Number(f.pct) || 0));
    cheio.style.setProperty('--pct', `${pct}%`);
    barra.append(cheio);

    li.append(topo, barra, el('div', 'estado', f.estado));
    lista.append(li);
  }
  no.append(lista);
}

function desenharSuaVez(itens) {
  const no = limpar($('sua-vez'));
  if (!itens.length) { semItens(no, 'Nada pendente de você.'); return; }
  const lista = el('ul', 'lista-curta');
  for (const v of itens) {
    const li = el('li', 'vez');
    const titulo = el('div', 'item-titulo');
    titulo.append(textoOuLink(v.titulo, v.link));
    li.append(titulo, el('div', 'item-detalhe', `${v.projeto} · ${v.detalhe}`));
    lista.append(li);
  }
  no.append(lista);
}

function desenharAgentes(itens) {
  const no = limpar($('agentes'));
  if (!itens.length) { semItens(no, 'Nenhum agente ativo neste escopo.'); return; }
  const lista = el('ul', 'lista-curta');
  for (const a of itens) {
    const li = el('li', `agente ${classeTom(a.tom)}`);
    const quem = el('div', 'agente-quem');
    quem.append(el('div', 'agente-nome', a.nome), el('div', 'apoio', `${a.projeto} · ${a.alvo}`));
    li.append(quem, el('div', 'estado', a.estado));
    lista.append(li);
  }
  no.append(lista);
}

function tabela(rotulo, classe, colunas) {
  const caixa = el('div', 'rolagem');
  caixa.tabIndex = 0;
  caixa.setAttribute('role', 'region');
  caixa.setAttribute('aria-label', `${rotulo}: role para os lados para ver todas as colunas`);
  const t = el('table', classe);
  const tr = el('tr');
  for (const c of colunas) {
    const th = el('th', null, c);
    th.scope = 'col';
    tr.append(th);
  }
  const thead = el('thead');
  thead.append(tr);
  const tbody = el('tbody');
  t.append(thead, tbody);
  caixa.append(t);
  return { caixa, tbody };
}

function desenharPrs(itens) {
  const no = limpar($('prs'));
  if (!itens.length) { semItens(no, 'Nenhum PR aberto neste escopo.'); return; }
  const { caixa, tbody } = tabela('PRs abertos', 'tabela-prs', ['PR', 'Projeto', 'Tipo', 'Estado', 'Prova']);
  for (const p of itens) {
    const tr = el('tr');
    const pr = el('td');
    const texto = el('span');
    texto.append(el('span', 'pr-numero', p.numero), ` ${p.titulo}`);
    if (typeof p.link === 'string' && p.link.startsWith(PREFIXO_LINK)) {
      const a = textoOuLink('', p.link, 'linha-link');
      a.append(texto);
      pr.append(a);
    } else {
      pr.append(texto);
    }
    tr.append(pr, el('td', null, p.projeto), el('td', null, p.tipo),
      el('td', `celula-estado ${classeTom(p.tom)}`, p.estado), el('td', 'celula-apoio', p.prova));
    tbody.append(tr);
  }
  no.append(caixa);
}

function desenharIssues(itens) {
  const no = limpar($('issues'));
  if (!itens.length) { semItens(no, 'Nenhuma issue aberta neste escopo.'); return; }
  const { caixa, tbody } = tabela('Issues abertas por estado', 'tabela-issues',
    ['Projeto', 'Pronta', 'Andamento', 'Revisão', 'Merge', 'Bloqueada']);
  for (const i of itens) {
    const tr = el('tr');
    const projeto = el('th', null, i.projeto);
    projeto.scope = 'row';
    tr.append(projeto);
    for (const campo of ['pronto', 'emAndamento', 'revisao', 'aguardandoMerge']) {
      tr.append(el('td', 'celula-numero', i[campo]));
    }
    tr.append(el('td', i.bloqueada > 0 ? 'celula-numero celula-bloqueada' : 'celula-numero', i.bloqueada));
    tbody.append(tr);
  }
  no.append(caixa);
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
  $('campo-repo').value = guardado(CHAVES.repo) || PADRAO.repo;
  $('campo-caminho').value = guardado(CHAVES.caminho) || PADRAO.caminho;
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
  const repo = $('campo-repo').value.trim() || PADRAO.repo;
  const caminho = $('campo-caminho').value.trim() || PADRAO.caminho;
  // Fonte nova (token, repositório ou caminho): a última leitura guardada não vale mais.
  const mudouFonte = Boolean(token) || repo !== (guardado(CHAVES.repo) || PADRAO.repo) || caminho !== (guardado(CHAVES.caminho) || PADRAO.caminho);
  if (mudouFonte) { try { localStorage.removeItem(CHAVES.ultimo); } catch { /* sem armazenamento */ } }
  let salvou = guardar(CHAVES.repo, repo) && guardar(CHAVES.caminho, caminho);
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
  fecharConfig();
  estado.escopo = 'geral';
  try { history.replaceState(null, '', location.pathname + location.search); } catch { /* sem histórico */ }
  recomecar({ tipo: 'info', mensagem: 'Token e dados apagados deste aparelho. Mostrando dados de exemplo.', extra: '', acao: null });
}

// Depois de mudar as configurações: larga a leitura em curso e o que está em tela.
function recomecar(avisoSeDerCerto = null) {
  geracao += 1;
  estado.carregando = false;
  const ultimo = guardado(CHAVES.token) ? lerUltimo() : null;
  estado.doc = ultimo ? ultimo.doc : null;
  estado.lidoEm = ultimo ? ultimo.lidoEm : null;
  estado.aviso = null;
  atualizar({ avisoSeDerCerto });
  desenhar();
}

// ---------- Início ----------

function iniciar() {
  $('btn-atualizar').addEventListener('click', () => atualizar());
  $('btn-config').addEventListener('click', abrirConfig);
  $('aviso-acao').addEventListener('click', (e) => {
    if (e.currentTarget.dataset.acao === 'config') abrirConfig(); else atualizar();
  });
  $('config-form').addEventListener('submit', salvarConfig);
  $('config-fechar').addEventListener('click', fecharConfig);
  $('config-apagar').addEventListener('click', apagarConfig);
  $('config').addEventListener('close', () => { $('campo-token').value = ''; });

  window.addEventListener('hashchange', () => {
    const id = escopoDoHash();
    if (id && id !== estado.escopo) escolherEscopo(id, { doHash: true });
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && Date.now() - ultimaTentativa > INTERVALO_MINIMO_MS) atualizar();
  });

  // Com token, mostra logo a última leitura guardada enquanto busca a nova.
  const ultimo = guardado(CHAVES.token) ? lerUltimo() : null;
  if (ultimo) { estado.doc = ultimo.doc; estado.lidoEm = ultimo.lidoEm; }
  atualizar();
  desenhar();

  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => { /* sw.js ainda não publicado */ });
}

iniciar();
