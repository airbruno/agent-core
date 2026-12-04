// Lógica pura do Mission Control: valida o metricas.json, monta a visão de um
// escopo e lê o arquivo (exemplo local ou repositório privado pela API do GitHub).
// Sem DOM e sem armazenamento: roda no navegador e no `node --test`.
// Fonte das regras: docs/CONTRATO.md e mission-control/ESQUEMA.md.

export const ESQUEMA = 1;

// Tabelas sem protótipo: "constructor" ou "toString" não passam por chave válida.
const tabela = (o) => Object.freeze(Object.assign(Object.create(null), o));
const temChave = (o, k) => o !== null && typeof o === 'object' && Object.hasOwn(o, k);

export const GRUPOS = [
  { id: 'vazao', rotulo: 'Vazão', metricas: [
    { id: 'prs-tarefa-por-dia', rotulo: 'PRs de tarefa mesclados por dia', unidade: 'decimal' },
    { id: 'features-por-semana', rotulo: 'Features concluídas por semana', unidade: 'inteiro' },
    { id: 'ciclo-tarefa', rotulo: 'Tempo de ciclo da tarefa', unidade: 'horas' },
    { id: 'ciclo-feature', rotulo: 'Tempo de ciclo da feature', unidade: 'dias' },
  ] },
  { id: 'qualidade', rotulo: 'Qualidade', metricas: [
    { id: 'rodadas-por-pr', rotulo: 'Rodadas de revisão por PR', unidade: 'decimal' },
    { id: 'aprovados-de-primeira', rotulo: 'Aprovados de primeira', unidade: 'fracao' },
    { id: 'tarefas-bloqueadas', rotulo: 'Tarefas bloqueadas', unidade: 'fracao', detalhe: 'motivo' },
    { id: 'falhas-prova-feature', rotulo: 'Falhas da prova da feature', unidade: 'inteiro' },
    { id: 'tentativas-correcao', rotulo: 'Tentativas de correção', unidade: 'inteiro' },
    { id: 'nao-verificados-por-pr', rotulo: 'Itens não verificados por PR', unidade: 'decimal' },
  ] },
  { id: 'planejamento', rotulo: 'Planejamento', metricas: [
    { id: 'conflitos-por-feature', rotulo: 'Conflitos de merge por feature', unidade: 'decimal' },
    { id: 'correcoes-depois-do-plano', rotulo: 'Tarefas de correção depois do plano', unidade: 'inteiro' },
    { id: 'ajustes-revisor-de-plano', rotulo: 'Ajustes pedidos pelo revisor de plano', unidade: 'inteiro' },
  ] },
  { id: 'atencao', rotulo: 'Sua atenção', metricas: [
    { id: 'espera-pelo-dono', rotulo: 'Espera por você', unidade: 'horas' },
    { id: 'chamadas-por-feature', rotulo: 'Chamadas por feature', unidade: 'decimal' },
  ] },
  { id: 'saude', rotulo: 'Saúde', metricas: [
    { id: 'features-paradas', rotulo: 'Features paradas', unidade: 'inteiro' },
    { id: 'ci-externo-por-feature', rotulo: 'Execuções do CI externo por feature', unidade: 'decimal' },
    { id: 'execucoes-por-feature', rotulo: 'Execuções de agente por feature', unidade: 'decimal' },
    { id: 'execucoes-por-projeto', rotulo: 'Execuções de agente por projeto', unidade: 'inteiro', detalhe: 'projeto' },
  ] },
  { id: 'conhecimento', rotulo: 'Conhecimento', metricas: [
    { id: 'notas-criadas', rotulo: 'Notas criadas', unidade: 'inteiro' },
    { id: 'skills-criadas', rotulo: 'Skills criadas', unidade: 'inteiro' },
    { id: 'skills-promovidas', rotulo: 'Skills promovidas', unidade: 'inteiro' },
  ] },
];

// Lista fechada do contrato.
export const MOTIVOS = tabela({
  1: 'Teste ou lint falhando sem solução',
  2: 'Tarefa maior do que o previsto',
  3: 'Requisito ambíguo',
  4: 'Conflito que afeta outra tarefa',
  5: 'Limite de rodadas do revisor',
  6: 'Limite de tentativas de correção',
});

export const AGENTES = tabela({
  'orquestrador': 'Orquestrador',
  'revisor-de-plano': 'Revisor de plano',
  'implementador': 'Implementador',
  'revisor': 'Revisor',
  'juridico': 'Jurídico',
  'seguranca': 'Segurança',
  'bibliotecario-de-consulta': 'Bibliotecário de consulta',
  'bibliotecario-de-registro': 'Bibliotecário de registro',
  'mantenedor-diario': 'Mantenedor diário',
});

// tom: ok | atencao | erro (a tela escolhe a cor).
const ESTADOS_AGENTE = tabela({
  'ativo': ['Ativo', 'ok'],
  'esperando-voce': ['Esperando você', 'atencao'],
  'esperando-ci': ['Esperando o CI', 'atencao'],
  'parado': ['Parado', 'erro'],
});
const ESTADOS_FEATURE = tabela({
  'em-andamento': ['Em andamento', 'ok'],
  'aguardando-plano': ['Plano aguardando a sua aprovação', 'atencao'],
  'aguardando-merge': ['Aguardando o seu merge', 'atencao'],
  'bloqueada': ['Bloqueada', 'erro'],
  'prova-falhou': ['Prova da feature falhou', 'erro'],
});
const ESTADOS_PR = tabela({
  'em-revisao': ['Em revisão', 'ok'],
  'aprovado': ['Aprovado', 'ok'],
  'aguardando-merge': ['Aguardando o seu merge', 'atencao'],
  'prova-pendente': ['Prova da feature em andamento', 'atencao'],
  'prova-falhou': ['Prova da feature falhou', 'erro'],
});
const TIPOS_QUEBRA = ['prova-falhou', 'tarefa-bloqueada', 'feature-parada'];
const ACOES = ['fazer-merge', 'aprovar-plano', 'destravar-tarefa', 'retomar-feature'];
const CAMPOS_ISSUES = ['pronto', 'emAndamento', 'revisao', 'aguardandoMerge', 'bloqueada'];

const ehTexto = (v) => typeof v === 'string';
const ehNumero = (v) => typeof v === 'number' && Number.isFinite(v);
const ehObjeto = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

// Devolve a lista de erros; vazia quando o arquivo segue o ESQUEMA.md.
export function validar(doc) {
  const erros = [];
  const erro = (msg) => { erros.push(msg); };
  if (!ehObjeto(doc)) return ['O arquivo não é um objeto JSON.'];
  if (doc.esquema !== ESQUEMA) return [`Versão do esquema não suportada: ${JSON.stringify(doc.esquema)} (esperado ${ESQUEMA}).`];
  if (!ehTexto(doc.geradoEm) || Number.isNaN(Date.parse(doc.geradoEm))) erro('geradoEm ausente ou inválido.');
  if (!ehObjeto(doc.periodo) || !ehTexto(doc.periodo.inicio) || !ehTexto(doc.periodo.fim)) erro('periodo ausente ou inválido.');
  if (!Array.isArray(doc.projetos)) erro('projetos deve ser uma lista.');
  if (!ehObjeto(doc.escopos)) { erro('escopos ausente.'); return erros; }
  const ids = ['geral'];
  for (const [i, p] of (Array.isArray(doc.projetos) ? doc.projetos : []).entries()) {
    if (!ehObjeto(p) || !ehTexto(p.id) || !ehTexto(p.nome)) { erro(`projetos[${i}] inválido.`); continue; }
    if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(p.id)) { erro(`projetos[${i}]: id fora do formato kebab-case (${p.id}).`); continue; }
    if (p.id === 'geral' || ids.includes(p.id)) { erro(`projetos[${i}]: id repetido ou reservado (${p.id}).`); continue; }
    ids.push(p.id);
  }
  for (const id of ids) {
    if (!temChave(doc.escopos, id) || !ehObjeto(doc.escopos[id])) { erro(`escopos.${id} ausente.`); continue; }
    validarEscopo(doc.escopos[id], `escopos.${id}`, erro);
  }
  return erros;
}

function validarLista(escopo, campo, onde, erro, checar) {
  const lista = escopo[campo];
  if (!Array.isArray(lista)) { erro(`${onde}.${campo} deve ser uma lista.`); return; }
  lista.forEach((item, i) => {
    const prefixo = `${onde}.${campo}[${i}]`;
    if (!ehObjeto(item)) { erro(`${prefixo} inválido.`); return; }
    checar(item, (msg) => erro(`${prefixo}: ${msg}`));
  });
}

function exigirTextos(item, campos, falha) {
  for (const c of campos) if (!ehTexto(item[c])) falha(`${c} ausente.`);
}

function validarEscopo(e, onde, erro) {
  validarLista(e, 'quebrou', onde, erro, (q, falha) => {
    exigirTextos(q, ['projeto', 'titulo', 'detalhe', 'link'], falha);
    if (!TIPOS_QUEBRA.includes(q.tipo)) falha(`tipo desconhecido (${q.tipo}).`);
    if (q.tipo === 'tarefa-bloqueada' && !MOTIVOS[q.motivo]) falha('motivo fora da lista fechada.');
    if (q.tipo === 'prova-falhou' && !ehNumero(q.tentativa)) falha('tentativa ausente.');
  });
  if (!ehObjeto(e.metricas)) erro(`${onde}.metricas ausente.`);
  else for (const g of GRUPOS) {
    if (!temChave(e.metricas, g.id)) continue;
    const lista = e.metricas[g.id]; // grupo ausente = sem dados
    if (!Array.isArray(lista)) { erro(`${onde}.metricas.${g.id} deve ser uma lista.`); continue; }
    lista.forEach((m, i) => {
      if (!ehObjeto(m) || !ehTexto(m.id)) { erro(`${onde}.metricas.${g.id}[${i}] inválida.`); return; }
      if (m.valor !== null && !ehNumero(m.valor)) erro(`${onde}.metricas.${g.id}[${i}]: valor deve ser número ou null.`);
      if (m.detalhe !== undefined && !(Array.isArray(m.detalhe) && m.detalhe.every((d) => ehObjeto(d) && ehTexto(d.rotulo) && ehNumero(d.valor)))) {
        erro(`${onde}.metricas.${g.id}[${i}]: detalhe inválido.`);
      }
    });
  }
  validarLista(e, 'features', onde, erro, (f, falha) => {
    exigirTextos(f, ['projeto', 'nome', 'link'], falha);
    if (!ehNumero(f.issue) || !ehNumero(f.feitas) || !ehNumero(f.total)) falha('issue, feitas e total devem ser números.');
    if (!ESTADOS_FEATURE[f.estado]) falha(`estado desconhecido (${f.estado}).`);
  });
  validarLista(e, 'suaVez', onde, erro, (v, falha) => {
    exigirTextos(v, ['projeto', 'titulo', 'detalhe', 'link'], falha);
    if (!ACOES.includes(v.acao)) falha(`acao desconhecida (${v.acao}).`);
  });
  validarLista(e, 'agentes', onde, erro, (a, falha) => {
    exigirTextos(a, ['projeto', 'alvo'], falha);
    if (!AGENTES[a.agente]) falha(`agente desconhecido (${a.agente}).`);
    if (!ESTADOS_AGENTE[a.estado]) falha(`estado desconhecido (${a.estado}).`);
  });
  validarLista(e, 'prs', onde, erro, (p, falha) => {
    exigirTextos(p, ['projeto', 'titulo', 'link', 'prova'], falha);
    if (!ehNumero(p.numero)) falha('numero ausente.');
    if (p.tipo !== 'tarefa' && p.tipo !== 'final') falha(`tipo desconhecido (${p.tipo}).`);
    if (!ESTADOS_PR[p.estado]) falha(`estado desconhecido (${p.estado}).`);
  });
  validarLista(e, 'issues', onde, erro, (l, falha) => {
    exigirTextos(l, ['projeto'], falha);
    for (const c of CAMPOS_ISSUES) if (!ehNumero(l[c])) falha(`${c} deve ser número.`);
  });
}

// ---------- Formatação (pt-BR) ----------

const decimal = (v, casas = 1) => v.toLocaleString('pt-BR', { minimumFractionDigits: 0, maximumFractionDigits: casas });

export function formatarValor(unidade, v) {
  if (v === null || v === undefined) return 'sem dados';
  switch (unidade) {
    case 'inteiro': return String(Math.round(v));
    case 'decimal': return decimal(v);
    case 'fracao': return `${Math.round(v * 100)}%`;
    case 'horas': {
      const total = Math.round(v * 60);
      const h = Math.floor(total / 60);
      const min = total % 60;
      return h === 0 ? `${min} min` : `${h} h ${String(min).padStart(2, '0')}`;
    }
    case 'dias': {
      const d = v / 24;
      return `${decimal(d)} ${d >= 2 ? 'dias' : 'dia'}`;
    }
    default: return String(v);
  }
}

export function formatarData(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

// ---------- Visão ----------

export function listarEscopos(doc) {
  return [{ id: 'geral', nome: 'Geral' }, ...doc.projetos.map((p) => ({ id: p.id, nome: p.nome }))];
}

// Monta tudo o que a tela mostra para um escopo, já formatado. Não calcula métricas.
export function montarEscopo(doc, id) {
  const existe = id !== 'geral' && doc.projetos.some((p) => p.id === id) && temChave(doc.escopos, id);
  const e = existe ? doc.escopos[id] : doc.escopos.geral;
  const nomes = tabela(Object.fromEntries(doc.projetos.map((p) => [p.id, p.nome])));
  const nomeProjeto = (p) => (p === 'todos' ? 'Todos os projetos' : nomes[p] ?? p);
  const metricas = e.metricas ?? {};

  return {
    id: existe ? id : 'geral',
    nome: existe ? nomeProjeto(id) : 'Todos os projetos',
    exemplo: doc.exemplo === true,
    geradoEm: formatarData(doc.geradoEm),
    periodo: `${formatarDia(doc.periodo.inicio)} a ${formatarDia(doc.periodo.fim)}`,
    quebrou: e.quebrou.map((q) => ({
      tipo: q.tipo,
      projeto: nomeProjeto(q.projeto),
      titulo: q.titulo,
      detalhe: q.tipo === 'tarefa-bloqueada' ? `Motivo: ${MOTIVOS[q.motivo].toLowerCase()} · ${q.detalhe}`
        : q.tipo === 'prova-falhou' ? `${q.detalhe} · Tentativa ${q.tentativa} de 2` : q.detalhe,
      link: q.link,
    })),
    grupos: GRUPOS.map((g) => {
      const vindas = temChave(metricas, g.id) && Array.isArray(metricas[g.id]) ? metricas[g.id] : [];
      return {
        id: g.id,
        rotulo: g.rotulo,
        cartoes: g.metricas.map((def) => {
          const m = vindas.find((x) => x.id === def.id);
          const valor = m ? m.valor : null;
          return {
            id: def.id,
            rotulo: def.rotulo,
            valor: formatarValor(def.unidade, valor),
            semDados: valor === null,
            nota: m?.nota ?? '',
            detalhe: (m?.detalhe ?? []).map((d) => ({
              rotulo: def.detalhe === 'motivo' ? (MOTIVOS[d.rotulo] ?? d.rotulo) : nomeProjeto(d.rotulo),
              valor: formatarValor(def.detalhe === 'motivo' ? 'inteiro' : def.unidade, d.valor),
            })),
          };
        }),
      };
    }),
    features: e.features.map((f) => {
      const [estado, tom] = ESTADOS_FEATURE[f.estado];
      const pct = f.total > 0 ? Math.round((100 * f.feitas) / f.total) : 0;
      return { nome: f.nome, projeto: nomeProjeto(f.projeto), issue: `#${f.issue}`, link: f.link, feitas: f.feitas, total: f.total,
        pct, estado: f.detalhe ? `${estado}: ${f.detalhe}` : estado, tom };
    }),
    suaVez: e.suaVez.map((v) => ({ acao: v.acao, titulo: v.titulo, projeto: nomeProjeto(v.projeto), detalhe: v.detalhe, link: v.link })),
    agentes: e.agentes.map((a) => {
      const [estado, tom] = ESTADOS_AGENTE[a.estado];
      return { nome: AGENTES[a.agente], projeto: nomeProjeto(a.projeto), alvo: a.alvo, estado, tom };
    }),
    prs: e.prs.map((p) => {
      const [estado, tom] = ESTADOS_PR[p.estado];
      return { numero: `#${p.numero}`, titulo: p.titulo, link: p.link, projeto: nomeProjeto(p.projeto),
        tipo: p.tipo === 'final' ? 'Final' : 'Tarefa',
        estado: p.rodada ? `${estado} · Rodada ${p.rodada} de 3` : estado, tom, prova: p.prova };
    }),
    issues: e.issues.map((l) => ({ projeto: nomeProjeto(l.projeto), pronto: l.pronto, emAndamento: l.emAndamento,
      revisao: l.revisao, aguardandoMerge: l.aguardandoMerge, bloqueada: l.bloqueada })),
  };
}

function formatarDia(aaaammdd) {
  const [a, m, d] = String(aaaammdd).split('-');
  return d && m && a ? `${d}/${m}/${a}` : String(aaaammdd);
}

// ---------- Leitura ----------

// Resultado: { ok: true, doc } ou { ok: false, erro, mensagem }.
// erro: rede | token | caminho | limite | formato | esquema
async function interpretar(resposta) {
  let doc;
  try { doc = await resposta.json(); } catch { return { ok: false, erro: 'formato', mensagem: 'O arquivo não é um JSON válido.' }; }
  const erros = validar(doc);
  if (erros.length) return { ok: false, erro: 'esquema', mensagem: `O arquivo não segue o esquema: ${erros.slice(0, 3).join(' ')}` };
  return { ok: true, doc };
}

export async function lerExemplo(url, fetchFn = fetch) {
  let r;
  try { r = await fetchFn(url, { cache: 'no-cache' }); } catch { return { ok: false, erro: 'rede', mensagem: 'Sem conexão para ler o exemplo.' }; }
  if (!r.ok) return { ok: false, erro: 'caminho', mensagem: `Exemplo não encontrado (HTTP ${r.status}).` };
  return interpretar(r);
}

// repo no formato "dono/nome"; caminho dentro do repositório. Só GET, nunca escreve.
export async function lerRemoto({ token, repo, caminho }, fetchFn = fetch) {
  const segmentos = String(repo ?? '').split('/');
  if (!/^[\w.-]+\/[\w.-]+$/.test(repo ?? '') || segmentos.some((x) => x === '.' || x === '..')) return { ok: false, erro: 'caminho', mensagem: 'Repositório inválido: use dono/nome.' };
  const partes = String(caminho ?? '').split('/').filter(Boolean);
  if (!partes.length || partes.some((x) => x === '.' || x === '..')) return { ok: false, erro: 'caminho', mensagem: 'Caminho do arquivo inválido.' };
  const url = `https://api.github.com/repos/${repo}/contents/${partes.map(encodeURIComponent).join('/')}`;
  let r;
  try {
    r = await fetchFn(url, {
      method: 'GET',
      cache: 'no-store',
      headers: { Authorization: `Bearer ${token}`, Accept: 'application/vnd.github.raw+json', 'X-GitHub-Api-Version': '2022-11-28' },
    });
  } catch {
    return { ok: false, erro: 'rede', mensagem: 'Sem conexão com o GitHub.' };
  }
  if (r.status === 401) return { ok: false, erro: 'token', mensagem: 'Token inválido ou expirado.' };
  if (r.status === 403 || r.status === 429) {
    const restante = r.headers?.get?.('x-ratelimit-remaining');
    const espera = r.headers?.get?.('retry-after');
    if (r.status === 429 || restante === '0' || espera) return { ok: false, erro: 'limite', mensagem: 'Limite de uso da API do GitHub atingido. Tente mais tarde.' };
    return { ok: false, erro: 'token', mensagem: 'O token não tem acesso a este repositório.' };
  }
  if (r.status === 404) return { ok: false, erro: 'caminho', mensagem: 'Arquivo não encontrado. Confira o repositório, o caminho e o acesso do token.' };
  if (!r.ok) return { ok: false, erro: 'rede', mensagem: `O GitHub respondeu HTTP ${r.status}.` };
  return interpretar(r);
}
