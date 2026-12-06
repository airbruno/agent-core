// Lógica pura do Mission Control: valida o documento, monta a visão de um escopo
// e lê o exemplo local. Os dados reais vêm do vivo.mjs, calculados no aparelho.
// Sem DOM e sem armazenamento: roda no navegador e no `node --test`.
// Fonte das regras: docs/CONTRATO.md e mission-control/ESQUEMA.md.

export const ESQUEMA = 2;

// Tabelas sem protótipo: "constructor" ou "toString" não passam por chave válida.
const tabela = (o) => Object.freeze(Object.assign(Object.create(null), o));
const temChave = (o, k) => o !== null && typeof o === 'object' && Object.hasOwn(o, k);

// `melhor`: para onde o número deve ir (colore a tendência). `p90`: mostra o percentil 90.
// `tendencia: false`: métrica de estado de agora, sem período anterior nem série.
export const GRUPOS = [
  { id: 'vazao', rotulo: 'Vazão e lead time', metricas: [
    { id: 'prs-tarefa-por-dia', rotulo: 'PRs de tarefa mesclados por dia', unidade: 'decimal', melhor: 'maior' },
    { id: 'features-por-semana', rotulo: 'Features entregues na semana', unidade: 'inteiro', melhor: 'maior' },
    { id: 'ciclo-tarefa', rotulo: 'Tempo de ciclo da tarefa', unidade: 'horas', melhor: 'menor', p90: true },
    { id: 'ciclo-feature', rotulo: 'Lead time da feature', unidade: 'dias', melhor: 'menor', p90: true },
  ] },
  { id: 'dependencia', rotulo: 'Dependência de você', metricas: [
    { id: 'autonomia', rotulo: 'Autonomia', unidade: 'fracao', melhor: 'maior', tendencia: false },
    { id: 'intervencoes-nao-previstas', rotulo: 'Intervenções não previstas por feature', unidade: 'decimal', melhor: 'menor', tendencia: false },
    { id: 'parcela-espera-dono', rotulo: 'Lead time gasto esperando você', unidade: 'fracao', melhor: 'menor' },
    { id: 'espera-pelo-dono', rotulo: 'Tempo de espera por você', unidade: 'horas', melhor: 'menor', p90: true },
    { id: 'chamadas-por-feature', rotulo: 'Chamadas por feature', unidade: 'decimal', melhor: 'menor', tendencia: false },
    { id: 'fila-sua-vez', rotulo: 'Fila esperando você', unidade: 'inteiro', melhor: 'menor', tendencia: false, detalhe: 'acao' },
    { id: 'item-mais-antigo', rotulo: 'Item mais antigo na fila', unidade: 'horas', melhor: 'menor', tendencia: false },
  ] },
  { id: 'retrabalho', rotulo: 'Retrabalho', metricas: [
    { id: 'rodadas-por-pr', rotulo: 'Rodadas de revisão por PR', unidade: 'decimal', melhor: 'menor' },
    { id: 'aprovados-de-primeira', rotulo: 'Aprovados de primeira', unidade: 'fracao', melhor: 'maior' },
    { id: 'tempo-em-retrabalho', rotulo: 'Tempo em retrabalho', unidade: 'horas', melhor: 'menor', p90: true },
    { id: 'taxa-de-correcao', rotulo: 'Tarefas de correção', unidade: 'fracao', melhor: 'menor', tendencia: false },
    { id: 'features-com-retrabalho', rotulo: 'Features com retrabalho', unidade: 'fracao', melhor: 'menor', tendencia: false },
    { id: 'ajustes-revisor-de-plano', rotulo: 'Ajustes pedidos pelo revisor de plano', unidade: 'inteiro', melhor: 'menor' },
    { id: 'reexecucoes-de-ci', rotulo: 'Reexecuções de CI', unidade: 'inteiro', melhor: 'menor' },
    { id: 'nao-verificados-por-pr', rotulo: 'Itens não verificados por PR', unidade: 'decimal', melhor: 'menor' },
  ] },
  { id: 'confiabilidade', rotulo: 'Confiabilidade', metricas: [
    { id: 'taxa-falha-de-mudanca', rotulo: 'Taxa de falha de mudança', unidade: 'fracao', melhor: 'menor' },
    { id: 'tempo-de-recuperacao', rotulo: 'Tempo de recuperação', unidade: 'horas', melhor: 'menor', p90: true },
    { id: 'tarefas-bloqueadas', rotulo: 'Tarefas bloqueadas', unidade: 'fracao', melhor: 'menor', tendencia: false, detalhe: 'motivo' },
    { id: 'execucoes-ci-com-falha', rotulo: 'Execuções de CI com falha', unidade: 'inteiro', melhor: 'menor', detalhe: 'projeto' },
    { id: 'taxa-falha-ci', rotulo: 'Taxa de falha do CI', unidade: 'fracao', melhor: 'menor' },
    { id: 'prs-com-falha-de-ci', rotulo: 'PRs com falha de CI', unidade: 'inteiro', melhor: 'menor' },
    { id: 'ci-externo-por-feature', rotulo: 'Checks do CI externo por PR final', unidade: 'decimal', melhor: null, tendencia: false },
  ] },
  { id: 'saude', rotulo: 'Saúde dos agentes', metricas: [
    { id: 'features-paradas', rotulo: 'Features paradas', unidade: 'inteiro', melhor: 'menor', tendencia: false },
    { id: 'execucoes-por-feature', rotulo: 'Execuções de agente por feature', unidade: 'decimal', melhor: null, tendencia: false },
    { id: 'execucoes-por-projeto', rotulo: 'Execuções de agente por projeto', unidade: 'inteiro', melhor: null, tendencia: false, detalhe: 'projeto' },
  ] },
  { id: 'conhecimento', rotulo: 'Conhecimento', metricas: [
    { id: 'notas-criadas', rotulo: 'Notas criadas', unidade: 'inteiro', melhor: 'maior' },
    { id: 'skills-criadas', rotulo: 'Skills criadas', unidade: 'inteiro', melhor: 'maior', tendencia: false },
    { id: 'skills-promovidas', rotulo: 'Skills promovidas', unidade: 'inteiro', melhor: 'maior', tendencia: false },
  ] },
];

// Resumo executivo: os indicadores que respondem, de relance, às duas perguntas do
// dono do projeto. Primeiro "quanto o workflow depende de mim" (autonomia e espera
// por você); depois "o workflow está saudável", com o trio clássico de entrega
// (lead time, taxa de falha de mudança, tempo de recuperação) e o sinal mais cedo
// de problema (falha do CI). Vazão bruta e conhecimento ficam nos grupos: mudam
// devagar e não pedem ação imediata. Rótulos curtos, para caber no cartão.
export const RESUMO = [
  { id: 'autonomia', rotulo: 'Autonomia' },
  { id: 'espera-pelo-dono', rotulo: 'Espera por você' },
  { id: 'ciclo-feature', rotulo: 'Lead time da feature' },
  { id: 'taxa-falha-de-mudanca', rotulo: 'Falha de mudança' },
  { id: 'tempo-de-recuperacao', rotulo: 'Tempo de recuperação' },
  { id: 'taxa-falha-ci', rotulo: 'Falha do CI' },
];

// Estados de feature em que o próximo passo é do dono do projeto.
const FEATURE_ESPERA_DONO = ['aguardando-plano', 'aguardando-merge', 'alto-risco', 'bloqueada'];
// Feature já entregue: aparece na lista, mas não conta como em andamento.
const FEATURE_ENTREGUE = ['mesclado-automaticamente'];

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
  'alto-risco': ['Alto risco, aguardando o seu merge', 'atencao'],
  'bloqueada': ['Bloqueada', 'erro'],
  'prova-falhou': ['Prova da feature falhou', 'erro'],
  'mesclado-automaticamente': ['Mesclado automaticamente', 'ok'],
});
const ESTADOS_PR = tabela({
  'em-revisao': ['Em revisão', 'ok'],
  'aprovado': ['Aprovado', 'ok'],
  'aguardando-merge': ['Aguardando o seu merge', 'atencao'],
  'alto-risco': ['Alto risco, aguardando o seu merge', 'atencao'],
  'prova-pendente': ['Prova da feature em andamento', 'atencao'],
  'prova-falhou': ['Prova da feature falhou', 'erro'],
});
const ROTULO_ACAO = tabela({
  'fazer-merge': 'Fazer merge', 'aprovar-plano': 'Aprovar plano', 'destravar-tarefa': 'Destravar tarefa', 'retomar-feature': 'Retomar feature',
  'aprovar-execucao': 'Aprovar execução', 'revisar': 'Revisar', 'responder-revisao': 'Responder à revisão',
});
const TIPOS_QUEBRA = ['prova-falhou', 'tarefa-bloqueada', 'feature-parada'];
const ACOES = ['fazer-merge', 'aprovar-plano', 'destravar-tarefa', 'retomar-feature', 'aprovar-execucao', 'revisar', 'responder-revisao'];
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
      for (const campo of ['p90', 'anterior']) {
        if (m[campo] !== undefined && m[campo] !== null && !ehNumero(m[campo])) erro(`${onde}.metricas.${g.id}[${i}]: ${campo} deve ser número ou null.`);
      }
      if (m.serie !== undefined && !(Array.isArray(m.serie) && m.serie.length <= 31 && m.serie.every((v) => v === null || ehNumero(v)))) {
        erro(`${onde}.metricas.${g.id}[${i}]: serie inválida.`);
      }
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
    if (v.desde !== undefined && v.desde !== null && (!ehTexto(v.desde) || Number.isNaN(Date.parse(v.desde)))) falha('desde inválido.');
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

// Há quanto tempo, em palavras curtas ("há 3 h", "há 2 dias").
function idadeEmMinutos(min) {
  if (!Number.isFinite(min)) return '';
  if (min < 1) return 'agora';
  if (min < 60) return `há ${min} min`;
  if (min < 48 * 60) return `há ${Math.round(min / 60)} h`;
  return `há ${Math.round(min / 1440)} dias`;
}

export function formatarIdade(agoraIso, desdeIso) {
  return idadeEmMinutos(Math.round((new Date(agoraIso) - new Date(desdeIso)) / 60_000));
}

// Variação contra o período anterior. tom: ok | erro | neutro, pela direção que é melhor.
export function calcularTendencia(valor, anterior, melhor) {
  if (!ehNumero(valor) || !ehNumero(anterior)) return null;
  const delta = valor - anterior;
  if (anterior === 0 && valor === 0) return { texto: 'igual à semana anterior', tom: 'neutro' };
  if (anterior === 0) return { texto: 'novo: era 0 na semana anterior', tom: melhor === 'menor' ? 'erro' : melhor === 'maior' ? 'ok' : 'neutro' };
  const pct = Math.round((Math.abs(delta) / Math.abs(anterior)) * 100);
  if (pct < 5) return { texto: 'estável vs semana anterior', tom: 'neutro' };
  const sobe = delta > 0;
  const tom = !melhor ? 'neutro' : (melhor === 'maior') === sobe ? 'ok' : 'erro';
  return { texto: `${sobe ? '▲' : '▼'} ${pct}% vs semana anterior`, tom };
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

  const grupos = montarGrupos(metricas, nomeProjeto, existe);
  const cartoes = grupos.flatMap((g) => g.cartoes);
  const suaVez = montarSuaVez(e.suaVez, doc.geradoEm, nomeProjeto);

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
    grupos,
    resumo: RESUMO.map((r) => ({ ...cartoes.find((c) => c.id === r.id), rotulo: r.rotulo })),
    dependencia: montarDependencia(cartoes, e, suaVez),
    features: e.features.map((f) => {
      const [estado, tom] = ESTADOS_FEATURE[f.estado];
      const pct = f.total > 0 ? Math.round((100 * f.feitas) / f.total) : 0;
      return { nome: f.nome, projeto: nomeProjeto(f.projeto), issue: `#${f.issue}`, link: f.link, feitas: f.feitas, total: f.total,
        pct, estado: f.detalhe ? `${estado}: ${f.detalhe}` : estado, tom };
    }),
    suaVez,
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

// `umProjeto`: no escopo de um projeto, o detalhe "por projeto" só repetiria o valor e fica de fora.
function montarGrupos(metricas, nomeProjeto, umProjeto) {
  return GRUPOS.map((g) => {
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
          numero: ehNumero(valor) ? valor : null, // só para desenhar barras; o texto é `valor`
          fracao: def.unidade === 'fracao',
          p90: ehNumero(m?.p90) ? `p90 ${formatarValor(def.unidade, m.p90)}` : '',
          tendencia: def.tendencia === false ? null : resumirTendencia(calcularTendencia(valor, m?.anterior, def.melhor)),
          anterior: def.tendencia !== false && ehNumero(m?.anterior) ? formatarValor(def.unidade, m.anterior) : '',
          faixa: def.tendencia === false ? '' : faixaDaSerie(def.unidade, m?.serie),
          serie: def.tendencia === false || !Array.isArray(m?.serie) ? [] : m.serie,
          detalhe: (umProjeto && def.detalhe === 'projeto' ? [] : m?.detalhe ?? []).map((d) => ({
            rotulo: def.detalhe === 'motivo' ? (MOTIVOS[d.rotulo] ?? d.rotulo)
              : def.detalhe === 'acao' ? (ROTULO_ACAO[d.rotulo] ?? d.rotulo) : nomeProjeto(d.rotulo),
            valor: formatarValor(def.detalhe === 'projeto' ? def.unidade : 'inteiro', d.valor),
          })),
        };
      }),
    };
  });
}

// Texto curto da variação, para os cartões ("▼ 20%", "estável", "novo").
function resumirTendencia(t) {
  if (!t) return null;
  const curto = /^[▲▼]/.test(t.texto) ? t.texto.replace(' vs semana anterior', '') : t.texto.split(/[ :]/)[0];
  return { ...t, curto };
}

// Menor e maior valor diário da série, em texto; vazio quando não há pontos bastantes.
function faixaDaSerie(unidade, serie) {
  const pontos = Array.isArray(serie) ? serie.filter(ehNumero) : [];
  if (pontos.length < 3) return '';
  return `Por dia, nos 7 dias: mínimo ${formatarValor(unidade, Math.min(...pontos))}, máximo ${formatarValor(unidade, Math.max(...pontos))}`;
}

// "Sua vez", do item que espera há mais tempo para o mais novo; sem data fica no fim.
function montarSuaVez(itens, agoraIso, nomeProjeto) {
  const quando = (v) => (v.desde ? Date.parse(v.desde) : Infinity);
  return [...itens].sort((a, b) => quando(a) - quando(b)).map((v) => ({
    acao: v.acao, rotuloAcao: ROTULO_ACAO[v.acao] ?? v.acao, titulo: v.titulo, projeto: nomeProjeto(v.projeto), detalhe: v.detalhe, link: v.link,
    idade: v.desde ? formatarIdade(agoraIso, v.desde) : '',
  }));
}

// Quanto o workflow depende do dono do projeto agora. Não cria dado: só junta a fila
// ("Sua vez"), o item mais antigo e o estado das features em andamento.
//   fluindo   = a fila está vazia;
//   esperando = há itens na fila, mas alguma feature segue sem você;
//   parado    = há itens na fila e toda feature em andamento espera um passo seu.
function montarDependencia(cartoes, e, suaVez) {
  const cartao = (id) => cartoes.find((c) => c.id === id);
  const fila = cartao('fila-sua-vez')?.numero ?? suaVez.length;
  const antigo = cartao('item-mais-antigo')?.numero ?? null;
  const total = e.features.filter((f) => !FEATURE_ENTREGUE.includes(f.estado)).length;
  const esperando = e.features.filter((f) => FEATURE_ESPERA_DONO.includes(f.estado)).length;
  const estado = fila <= 0 ? 'fluindo' : total > 0 && esperando === total ? 'parado' : 'esperando';
  const itens = `${fila} ${fila === 1 ? 'item espera' : 'itens esperam'} por você`;
  const idade = antigo === null ? '' : idadeEmMinutos(Math.round(antigo * 60));
  const haMais = idade.replace(/^há /, '');
  const fila_ = `${itens}${idade ? `; o mais antigo, ${idade}` : ''}.`;
  const [titulo, tom, texto, explicacao] = estado === 'fluindo' ? ['Fluindo sozinho', 'ok', 'Nada espera por você agora.', 'Nenhum passo depende de você agora.']
    : estado === 'parado' ? ['Parado esperando você', 'erro', `${fila_} Toda feature em andamento depende de um passo seu.`, 'Toda feature em andamento depende de um passo seu.']
      : ['Esperando você', 'atencao', fila_, total > 0 ? 'Parte do trabalho segue com os agentes.' : ''];
  const porAcao = new Map();
  for (const v of suaVez) porAcao.set(v.rotuloAcao, (porAcao.get(v.rotuloAcao) ?? 0) + 1);
  return {
    estado, titulo, tom, texto, explicacao,
    fila,
    maisAntigo: fila > 0 ? haMais : '',
    porAcao: [...porAcao].map(([rotulo, valor]) => ({ rotulo, valor })).sort((a, b) => b.valor - a.valor || a.rotulo.localeCompare(b.rotulo, 'pt-BR')),
    features: { total, esperando },
  };
}

function formatarDia(aaaammdd) {
  const [a, m, d] = String(aaaammdd).split('-');
  return d && m && a ? `${d}/${m}/${a}` : String(aaaammdd);
}

// ---------- Leitura ----------

// Resultado: { ok: true, doc } ou { ok: false, erro, mensagem }.
// erro: rede | caminho | formato | esquema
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
