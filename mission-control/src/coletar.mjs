// Coleta do estado dos projetos no GitHub, só leitura. Devolve dados brutos já
// normalizados (datas como Date); quem calcula é o calcular.mjs.
// Fonte das regras: docs/CONTRATO.md ("Métricas do workflow").

import { emParalelo, ErroGitHub } from './github.mjs';
import { listasPorGraphql } from './graphql.mjs';
import { eMae, maeDoFinal, tarefasDaMae } from './calcular.mjs';

export const REPOSITORIO_VAULT = 'knowledge-vault';
// Canal ao vivo (docs/CONTRATO.md, "Canal ao vivo"): a issue onde as sessões publicam o estado. Não é mãe
// nem tarefa e nada nela conta como marcador; a coleta e a sonda a deixam de fora.
export const ETIQUETA_AO_VIVO = 'agent-core:ao-vivo';
const doCanal = (i) => (i.labels ?? []).some((e) => (typeof e === 'string' ? e : e.name) === ETIQUETA_AO_VIVO);
const PARALELO = 6;
const RE_ID = /^[a-z0-9]+(-[a-z0-9]+)*$/;

const data = (texto) => (texto ? new Date(texto) : null);
export const iso = (d) => d.toISOString().replace(/\.\d{3}Z$/, 'Z');

export function lerCabecalhoConfig(texto) {
  const cfg = {};
  for (const linha of String(texto).split(/\n\n/, 1)[0].split(/\r?\n/)) {
    const m = /^([a-z][a-z0-9-]*):\s*(.*)$/.exec(linha);
    if (m) cfg[m[1]] = m[2].trim();
  }
  return cfg;
}

function decodificar(base64) {
  const bytes = Uint8Array.from(atob(String(base64).replace(/\s/g, '')), (c) => c.charCodeAt(0));
  return new TextDecoder('utf-8').decode(bytes);
}

// Projetos do dono: repositórios com `config.md` na raiz e `versao-agent-core`.
// Com `lista`, consulta só esses repositórios; sem ela, lista os da conta.
// `extras`: { ciExterno: [repositórios], vault: 'dono/repo' }, das configurações do aparelho. Só valem
// quando o token não lê o config.md (sem a permissão Contents) e a lista de repositórios foi dada:
// aí o projeto usa o nome e a branch padrão do repositório, que a permissão Metadata já entrega.
export async function descobrirProjetos(gh, dono, lista = null, avisos = [], extras = {}) {
  let repos;
  if (lista?.length) {
    const lidos = await emParalelo(lista, PARALELO, (nome) => gh.get(`/repos/${dono}/${nome}`));
    lidos.forEach((r, i) => { if (!r) avisos.push(`${dono}/${lista[i]}: repositório não encontrado ou fora do alcance do token.`); });
    repos = lidos.filter(Boolean);
  } else {
    repos = await gh.paginar('/user/repos', { affiliation: 'owner,collaborator', sort: 'full_name' });
  }
  const candidatos = repos.filter((r) => r.owner?.login?.toLowerCase() === dono.toLowerCase() && !r.archived && !r.is_template);
  const lidos = await emParalelo(candidatos, PARALELO, async (r) => {
    let conteudo;
    // A pasta dos agentes é lida junto com o config.md (uma ida a menos); sem uso, é descartada.
    const agentes = agentesProprios(gh, r.full_name, {}).catch((e) => e);
    try {
      conteudo = await gh.get(`/repos/${r.full_name}/contents/config.md`);
    } catch (e) {
      if (!(e instanceof ErroGitHub) || e.codigo !== 'token' || !lista?.length) throw e;
      const cfg = { projeto: r.name, 'versao-agent-core': '?', 'branch-principal': r.default_branch || 'main' };
      if ((extras.ciExterno ?? []).some((n) => n.toLowerCase() === r.name.toLowerCase())) cfg['ci-externo'] = 'sim';
      if (extras.vault) cfg['repositorio-de-conhecimento'] = extras.vault;
      avisos.push(`${r.full_name}: o token não lê o config.md; usando a branch padrão do repositório e as configurações deste aparelho.`);
      return { id: idDoProjeto(null, r.name), repo: r.full_name, cfg, publico: r.private === false };
    }
    if (!conteudo || conteudo.encoding !== 'base64') return null;
    const cfg = lerCabecalhoConfig(decodificar(conteudo.content));
    if (!cfg['versao-agent-core'] || (cfg.projeto ?? '').includes('<PREENCHER')) return null;
    const lidosAgentes = await agentes;
    if (lidosAgentes instanceof Error) throw lidosAgentes;
    return { id: idDoProjeto(cfg.projeto, r.name), repo: r.full_name, cfg, publico: r.private === false, agentes: cfg.plataforma && cfg.plataforma !== 'claude-code' ? [] : lidosAgentes };
  });
  const projetos = lidos.filter(Boolean).sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  // Dois projetos com o mesmo id (ou um chamado "geral", reservado) ganham um sufixo.
  const vistos = new Set(['geral']);
  for (const p of projetos) {
    let id = p.id;
    for (let n = 2; vistos.has(id); n += 1) id = `${p.id}-${n}`;
    vistos.add(id);
    p.id = id;
  }
  return projetos;
}

// Os agentes versionados no projeto (`.claude/agents/*.md`), para reconhecer nas linhas "Execução:"
// os que ficam fora do contrato (o `regulatorio` do Logbook). Sem a pasta ou sem leitura: nenhum.
async function agentesProprios(gh, repo, cfg) {
  if (cfg.plataforma && cfg.plataforma !== 'claude-code') return [];
  try {
    const itens = await gh.get(`/repos/${repo}/contents/.claude/agents`);
    if (!Array.isArray(itens)) return [];
    return itens.filter((i) => i.type === 'file' && /\.md$/.test(i.name)).map((i) => i.name.slice(0, -3)).filter((n) => RE_ID.test(n)).sort();
  } catch (e) {
    if (e instanceof ErroGitHub && e.codigo === 'token') return [];
    throw e;
  }
}

// id em kebab-case a partir de `projeto:` do config.md, ou do nome do repositório.
export function idDoProjeto(projeto, nomeRepo) {
  if (RE_ID.test(projeto ?? '')) return projeto;
  const kebab = (t) => String(t ?? '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  return kebab(nomeRepo) || kebab(projeto) || 'projeto';
}

// Em repositório público, qualquer pessoa pode abrir issue ou comentar: só valem os marcadores de
// quem tem papel no repositório (OWNER, MEMBER, COLLABORATOR), do dono e de bots (os agentes).
const PAPEIS = ['OWNER', 'MEMBER', 'COLLABORATOR'];
// `bots`: lista das contas de bot dos agentes (configurações); vazia, vale qualquer conta `[bot]`.
export function confiavel(publico, dono, usuario, associacao, bots = []) {
  if (!publico) return true; // repositório privado: só quem tem acesso escreve
  const login = (usuario ?? '').toLowerCase();
  if (PAPEIS.includes(associacao) || login === (dono ?? '').toLowerCase()) return true;
  return bots.length ? bots.includes(login) : login.endsWith('[bot]');
}
const minusculo = (t) => (t ?? '').toLowerCase();

// `graphql`: lê as issues, os PRs, os comentários, as atribuições e os reviews pela GraphQL (experimental).
// Se ela falhar por qualquer motivo (HTTP de erro, tempo limite, resposta recusada) que não seja a falta
// de conexão ou a leitura largada por abortar(), o projeto é lido pela REST e o resultado traz
// `graphqlFalhou`, para a fonte parar de tentar.
export async function coletarProjeto(gh, projeto, desde, inicioPeriodo = desde, dono = null, { bots: listaBots = [], graphql = false } = {}) {
  const { repo } = projeto;
  const bots = listaBots.map((b) => b.toLowerCase());
  const publico = projeto.publico === true;
  const donoMin = minusculo(dono);
  const principal = projeto.cfg['branch-principal'] || 'main';
  const desdeIso = iso(desde);

  const avisos = [];
  // Leituras que dependem de uma permissão do token (Actions): sem ela o painel segue, sem esses dados.
  const opcional = async (valorSemAcesso, aviso, leitura) => {
    try { return await leitura(); } catch (e) {
      if (!(e instanceof ErroGitHub) || e.codigo !== 'token') throw e;
      if (!avisos.includes(aviso)) avisos.push(aviso);
      return valorSemAcesso;
    }
  };
  const semActions = `${repo}: o token não lê as execuções do Actions; falhas de CI e aprovações pendentes não aparecem.`;
  // As execuções do Actions não dependem de nada: começam junto com as listas.
  const actions = Promise.all([
    opcional([], semActions, () => gh.paginar(`/repos/${repo}/actions/runs`, { event: 'pull_request', created: `>=${iso(inicioPeriodo).slice(0, 10)}` }, null, 'workflow_runs')),
    opcional([], semActions, () => gh.paginar(`/repos/${repo}/actions/runs`, { status: 'waiting' }, null, 'workflow_runs')),
    opcional([], semActions, () => gh.paginar(`/repos/${repo}/actions/runs`, { status: 'action_required' }, null, 'workflow_runs')),
  ]);
  actions.catch(() => {}); // a falha é lida mais abaixo
  let pelaGraphql = null;
  let graphqlFalhou = null;
  if (graphql) {
    try {
      pelaGraphql = await listasPorGraphql(gh, repo, desde);
    } catch (e) {
      // Sem conexão a REST também cairia, e a leitura largada não deve seguir: vale a leitura anterior.
      if (e instanceof ErroGitHub && (e.semConexao || e.abortado)) throw e;
      graphqlFalhou = e instanceof ErroGitHub ? e.message : 'resposta inesperada';
      avisos.push(`${repo}: a leitura pela GraphQL falhou (${graphqlFalhou}); li pela REST.`);
    }
  }
  const [abertas, recentes, brutosPrs, brutosComentarios] = pelaGraphql
    ? [pelaGraphql.abertas, pelaGraphql.recentes, pelaGraphql.prs, pelaGraphql.comentarios]
    : await Promise.all([
    gh.paginar(`/repos/${repo}/issues`, { state: 'open' }),
    gh.paginar(`/repos/${repo}/issues`, { state: 'all', since: desdeIso }),
    // Abertos sem corte (PR aberto antigo continua aberto); fechados só até o início da margem.
    Promise.all([
      gh.paginar(`/repos/${repo}/pulls`, { state: 'open', sort: 'updated', direction: 'desc' }),
      gh.paginar(`/repos/${repo}/pulls`, { state: 'closed', sort: 'updated', direction: 'desc' }, (p) => data(p.updated_at) < desde),
    ]).then(([a, f]) => [...new Map([...a, ...f].map((p) => [p.number, p])).values()]),
    gh.paginar(`/repos/${repo}/issues/comments`, { since: desdeIso, sort: 'created' }),
  ]);

  const porNumero = new Map();
  const canal = new Set();
  for (const i of [...abertas, ...recentes]) { if (doCanal(i)) canal.add(i.number); else porNumero.set(i.number, i); }
  const issuesBrutas = [...porNumero.values()].filter((i) => !i.pull_request && confiavel(publico, dono, i.user?.login, i.author_association, bots));
  const normalizar = (i) => ({
    numero: i.number, titulo: i.title, corpo: i.body ?? '', aberta: i.state === 'open',
    criada: data(i.created_at), fechada: data(i.closed_at), atualizada: data(i.updated_at),
    etiquetas: (i.labels ?? []).map((e) => (typeof e === 'string' ? e : e.name)), link: i.html_url,
    atribuidos: (i.assignees ?? []).map((a) => minusculo(a.login)),
  });
  const issues = issuesBrutas.map(normalizar);
  // Tarefa citada por uma mãe aberta, mas sem atividade na margem: lê pelo número para a feature não ficar com 0 feitas.
  const conhecidas = new Set(issues.map((i) => i.numero));
  const faltam = [...new Set(issues.filter((i) => i.aberta && eMae(i)).flatMap(tarefasDaMae))].filter((n) => !conhecidas.has(n)).slice(0, 50);
  // Eventos e reviews não esperam as tarefas que faltam: começam com o que já se sabe.
  const brutosPrsConfiaveis = brutosPrs.filter((p) => confiavel(publico, dono, p.user?.login, p.author_association, bots));
  const eventos = {};
  const deEventos = (lista) => lista.map((e) => ({ evento: e.event, criado: data(e.created_at), atribuido: e.assignee ? minusculo(e.assignee.login) : null }));
  // Pela GraphQL, as atribuições já vieram com cada issue e PR: a REST só lê as que faltarem.
  if (pelaGraphql) for (const [n, lista] of Object.entries(pelaGraphql.eventos)) eventos[n] = deEventos(lista);
  const lerEventos = (numeros) => emParalelo(numeros.filter((n) => !(n in eventos)), PARALELO, async (numero) => {
    eventos[numero] = null;
    eventos[numero] = deEventos(await gh.paginar(`/repos/${repo}/issues/${numero}/events`));
  });
  const numerosDeEventos = (iss) => {
    const ms = iss.filter(eMae);
    const fs = brutosPrsConfiaveis.filter((p) => p.base.ref === principal).map((p) => ({ numero: p.number, titulo: p.title, corpo: p.body ?? '' })).filter((p) => maeDoFinal(p, ms));
    return [...fs.map((p) => p.numero), ...ms.map((m) => m.numero)];
  };
  const reviews = {};
  const deReviews = (lista) => lista.map((r) => ({ usuario: minusculo(r.user?.login), estado: r.state, quando: data(r.submitted_at) }));
  const seus = dono ? brutosPrsConfiaveis.filter((p) => p.state === 'open' && (minusculo(p.user?.login) === donoMin || (p.assignees ?? []).some((a) => minusculo(a.login) === donoMin))) : [];
  const lerReviews = emParalelo(seus, PARALELO, async (p) => {
    if (pelaGraphql?.reviews[p.number]) { reviews[p.number] = deReviews(pelaGraphql.reviews[p.number]); return; }
    reviews[p.number] = deReviews(await opcional([], `${repo}: o token não lê os reviews dos PRs.`, () => gh.paginar(`/repos/${repo}/pulls/${p.number}/reviews`)));
  });
  const primeirosEventos = lerEventos(numerosDeEventos(issues));
  const [extras] = await Promise.all([emParalelo(faltam, PARALELO, (n) => gh.get(`/repos/${repo}/issues/${n}`)), primeirosEventos, lerReviews]);
  for (const i of extras) {
    if (i && !i.pull_request && confiavel(publico, dono, i.user?.login, i.author_association, bots)) issues.push(normalizar(i));
  }

  let prs = brutosPrs.filter((p) => confiavel(publico, dono, p.user?.login, p.author_association, bots)).map((p) => ({
    numero: p.number, titulo: p.title, corpo: p.body ?? '', aberto: p.state === 'open',
    criado: data(p.created_at), atualizado: data(p.updated_at), mesclado: data(p.merged_at), base: p.base.ref, sha: p.head.sha, ramo: p.head.ref ?? null,
    link: p.html_url, tipo: p.base.ref === principal ? 'final' : 'tarefa',
    autor: p.user ? minusculo(p.user.login) : null, rascunho: p.draft === true,
    atribuidos: (p.assignees ?? []).map((a) => minusculo(a.login)),
    revisores: (p.requested_reviewers ?? []).map((r) => minusculo(r.login)),
  }));

  const comentarios = {};
  for (const c of brutosComentarios) {
    if (!confiavel(publico, dono, c.user?.login, c.author_association, bots)) continue;
    const numero = Number(c.issue_url.replace(/\/+$/, '').split('/').pop());
    if (canal.has(numero)) continue;
    // Editado: `updated_at` diferente de `created_at` (sem as datas, conta como editado). Os marcadores do
    // merge automático só valem em comentário intacto.
    const editado = !c.created_at || c.updated_at !== c.created_at;
    (comentarios[numero] ??= []).push({ corpo: c.body ?? '', criado: data(c.created_at), editado, link: c.html_url ?? null });
  }

  const maes = issues.filter(eMae);
  // PR para a principal só conta como PR final quando aponta para uma issue mãe;
  // os outros (de antes do agent-core ou fora do fluxo) ficam de fora.
  prs = prs.filter((p) => p.tipo === 'tarefa' || maeDoFinal(p, maes));
  const finais = prs.filter((p) => p.tipo === 'final');

  const numerosEventos = [...finais.map((p) => p.numero), ...maes.map((m) => m.numero)];
  await lerEventos(numerosEventos); // só os que as tarefas lidas acima revelaram
  for (const n of Object.keys(eventos)) if (!numerosEventos.includes(Number(n))) delete eventos[n];

  const execucao = (r) => ({ id: r.id, nome: r.name ?? r.display_title ?? 'workflow', estado: r.status, conclusao: r.conclusion ?? null,
    sha: r.head_sha, ramo: r.head_branch ?? '', pr: r.pull_requests?.[0]?.number ?? null, criado: data(r.created_at), atualizado: data(r.updated_at), link: r.html_url, evento: r.event, tentativa: r.run_attempt ?? 1 });
  const [brutasRuns, esperando, exigindo] = await actions;
  const runs = brutasRuns.map(execucao);
  const idsAguardando = new Set();
  const aguardando = [...esperando, ...exigindo].filter((r) => !idsAguardando.has(r.id) && idsAguardando.add(r.id)).map(execucao);

  // Reviews (lidos acima) só dos PRs abertos que são seus e que ficaram na lista.
  for (const n of Object.keys(reviews)) if (!prs.some((p) => p.numero === Number(n))) delete reviews[n];

  const checks = {};
  if (projeto.cfg['ci-externo']) {
    await emParalelo(finais, PARALELO, async (p) => {
      try {
        const dados = (await gh.get(`/repos/${repo}/commits/${p.sha}/check-runs`, { per_page: 100 })) ?? {};
        checks[p.numero] = (dados.check_runs ?? []).map((c) => ({ app: c.app?.slug ?? '', estado: c.status, conclusao: c.conclusion ?? null, concluido: data(c.completed_at) }));
      } catch (e) {
        // Token sem a permissão Checks: o painel segue, só sem o estado do CI externo.
        if (!(e instanceof ErroGitHub) || e.codigo !== 'token') throw e;
        checks[p.numero] = [];
        const aviso = `${repo}: o token não lê os checks do CI externo; o estado do CI não aparece.`;
        if (!avisos.includes(aviso)) avisos.push(aviso);
      }
    });
  }
  return { id: projeto.id, repo, cfg: projeto.cfg, agentes: projeto.agentes ?? [], issues, prs, comentarios, eventos, checks, runs, aguardando, reviews, avisos,
    ...(graphqlFalhou ? { graphqlFalhou } : {}) };
}

// Arquivos .md acrescentados por PRs mesclados no vault.
export async function coletarVault(gh, dono, desde, repoDoVault = null) {
  const repo = repoDoVault || `${dono}/${REPOSITORIO_VAULT}`;
  const prs = await gh.paginar(`/repos/${repo}/pulls`, { state: 'closed', sort: 'updated', direction: 'desc' },
    (p) => data(p.updated_at) < desde);
  const mesclados = prs.filter((p) => p.merged_at);
  const porPr = await emParalelo(mesclados, PARALELO, async (p) => {
    const arquivos = await gh.paginar(`/repos/${repo}/pulls/${p.number}/files`);
    return arquivos
      .filter((f) => f.status === 'added' && f.filename.endsWith('.md') && !f.filename.endsWith('INDEX.md'))
      .map((f) => ({ arquivo: f.filename, mesclado: data(p.merged_at) }));
  });
  return porPr.flat();
}

// Sonda barata: o item atualizado por último (issue, PR ou comentário mexem no `updated_at`) e a
// execução mais nova do Actions. Assinatura igual à da leitura anterior = nada mudou no repositório.
export async function sondarProjeto(gh, projeto) {
  const [itens, runs] = await Promise.all([
    // Três, para pular a issue do canal ao vivo, que muda a cada poucos segundos.
    gh.get(`/repos/${projeto.repo}/issues`, { state: 'all', sort: 'updated', direction: 'desc', per_page: 3 }),
    gh.get(`/repos/${projeto.repo}/actions/runs`, { per_page: 1 }).catch((e) => {
      if (e instanceof ErroGitHub && e.codigo === 'token') return null; // sem a permissão Actions
      throw e;
    }),
  ]);
  const i = Array.isArray(itens) ? itens.find((x) => !doCanal(x)) ?? null : null;
  const r = runs?.workflow_runs?.[0] ?? null;
  return `${i ? `${i.number}@${i.updated_at}` : '-'}|${r ? `${r.id}@${r.status}@${r.updated_at}` : '-'}`;
}
