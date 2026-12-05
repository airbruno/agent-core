// Coleta do estado dos projetos no GitHub, só leitura. Devolve dados brutos já
// normalizados (datas como Date); quem calcula é o calcular.mjs.
// Fonte das regras: docs/CONTRATO.md ("Métricas do workflow").

import { emParalelo, ErroGitHub } from './github.mjs';
import { eMae, maeDoFinal } from './calcular.mjs';

export const REPOSITORIO_VAULT = 'knowledge-vault';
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
export async function descobrirProjetos(gh, dono, lista = null) {
  const repos = lista?.length
    ? (await emParalelo(lista, PARALELO, (nome) => gh.get(`/repos/${dono}/${nome}`))).filter(Boolean)
    : await gh.paginar('/user/repos', { affiliation: 'owner,collaborator', sort: 'full_name' });
  const candidatos = repos.filter((r) => r.owner?.login === dono && !r.archived && !r.is_template);
  const lidos = await emParalelo(candidatos, PARALELO, async (r) => {
    const conteudo = await gh.get(`/repos/${r.full_name}/contents/config.md`);
    if (!conteudo || conteudo.encoding !== 'base64') return null;
    const cfg = lerCabecalhoConfig(decodificar(conteudo.content));
    if (!cfg['versao-agent-core'] || (cfg.projeto ?? '').includes('<PREENCHER')) return null;
    const id = RE_ID.test(cfg.projeto ?? '') ? cfg.projeto : r.name.toLowerCase();
    return { id, repo: r.full_name, cfg };
  });
  return lidos.filter(Boolean).sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
}

export async function coletarProjeto(gh, projeto, desde, inicioPeriodo = desde, dono = null) {
  const { repo } = projeto;
  const principal = projeto.cfg['branch-principal'] || 'main';
  const desdeIso = iso(desde);

  const [abertas, recentes, brutosPrs, brutosComentarios] = await Promise.all([
    gh.paginar(`/repos/${repo}/issues`, { state: 'open' }),
    gh.paginar(`/repos/${repo}/issues`, { state: 'all', since: desdeIso }),
    gh.paginar(`/repos/${repo}/pulls`, { state: 'all', sort: 'updated', direction: 'desc' },
      (p) => p.state !== 'open' && data(p.updated_at) < desde),
    gh.paginar(`/repos/${repo}/issues/comments`, { since: desdeIso, sort: 'created' }),
  ]);

  const porNumero = new Map();
  for (const i of [...abertas, ...recentes]) porNumero.set(i.number, i);
  const issues = [...porNumero.values()].filter((i) => !i.pull_request).map((i) => ({
    numero: i.number, titulo: i.title, corpo: i.body ?? '', aberta: i.state === 'open',
    criada: data(i.created_at), fechada: data(i.closed_at), atualizada: data(i.updated_at),
    etiquetas: (i.labels ?? []).map((e) => (typeof e === 'string' ? e : e.name)), link: i.html_url,
    atribuidos: (i.assignees ?? []).map((a) => a.login),
  }));

  let prs = brutosPrs.map((p) => ({
    numero: p.number, titulo: p.title, corpo: p.body ?? '', aberto: p.state === 'open',
    criado: data(p.created_at), mesclado: data(p.merged_at), base: p.base.ref, sha: p.head.sha,
    link: p.html_url, tipo: p.base.ref === principal ? 'final' : 'tarefa',
    autor: p.user?.login ?? null, rascunho: p.draft === true,
    atribuidos: (p.assignees ?? []).map((a) => a.login),
    revisores: (p.requested_reviewers ?? []).map((r) => r.login),
  }));

  const comentarios = {};
  for (const c of brutosComentarios) {
    const numero = Number(c.issue_url.replace(/\/+$/, '').split('/').pop());
    (comentarios[numero] ??= []).push({ corpo: c.body ?? '', criado: data(c.created_at) });
  }

  const maes = issues.filter(eMae);
  // PR para a principal só conta como PR final quando aponta para uma issue mãe;
  // os outros (de antes do agent-core ou fora do fluxo) ficam de fora.
  prs = prs.filter((p) => p.tipo === 'tarefa' || maeDoFinal(p, maes));
  const finais = prs.filter((p) => p.tipo === 'final');

  const numerosEventos = [...finais.map((p) => p.numero), ...maes.map((m) => m.numero)];
  const eventos = {};
  await emParalelo(numerosEventos, PARALELO, async (numero) => {
    const lista = await gh.paginar(`/repos/${repo}/issues/${numero}/events`);
    eventos[numero] = lista.map((e) => ({ evento: e.event, criado: data(e.created_at), atribuido: e.assignee?.login ?? null }));
  });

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
  const execucao = (r) => ({ id: r.id, nome: r.name ?? r.display_title ?? 'workflow', estado: r.status, conclusao: r.conclusion ?? null,
    sha: r.head_sha, ramo: r.head_branch ?? '', pr: r.pull_requests?.[0]?.number ?? null, criado: data(r.created_at), link: r.html_url, evento: r.event, tentativa: r.run_attempt ?? 1 });
  const [brutasRuns, esperando, exigindo] = await Promise.all([
    opcional([], semActions, () => gh.paginar(`/repos/${repo}/actions/runs`, { event: 'pull_request', created: `>=${iso(inicioPeriodo).slice(0, 10)}` }, null, 'workflow_runs')),
    opcional([], semActions, () => gh.paginar(`/repos/${repo}/actions/runs`, { status: 'waiting' }, null, 'workflow_runs')),
    opcional([], semActions, () => gh.paginar(`/repos/${repo}/actions/runs`, { status: 'action_required' }, null, 'workflow_runs')),
  ]);
  const runs = brutasRuns.map(execucao);
  const idsAguardando = new Set();
  const aguardando = [...esperando, ...exigindo].filter((r) => !idsAguardando.has(r.id) && idsAguardando.add(r.id)).map(execucao);

  // Reviews só dos PRs abertos que são seus (autor ou responsável): para achar "mudanças pedidas".
  const reviews = {};
  if (dono) {
    const seus = prs.filter((p) => p.aberto && (p.autor === dono || p.atribuidos.includes(dono)));
    await emParalelo(seus, PARALELO, async (p) => {
      const lista = await opcional([], `${repo}: o token não lê os reviews dos PRs.`, () => gh.paginar(`/repos/${repo}/pulls/${p.numero}/reviews`));
      reviews[p.numero] = lista.map((r) => ({ usuario: r.user?.login ?? '', estado: r.state, quando: data(r.submitted_at) }));
    });
  }

  const checks = {};
  if (projeto.cfg['ci-externo']) {
    await emParalelo(finais, PARALELO, async (p) => {
      try {
        const dados = (await gh.get(`/repos/${repo}/commits/${p.sha}/check-runs`, { per_page: 100 })) ?? {};
        checks[p.numero] = (dados.check_runs ?? []).map((c) => ({ app: c.app?.slug ?? '', estado: c.status, conclusao: c.conclusion ?? null }));
      } catch (e) {
        // Token sem a permissão Checks: o painel segue, só sem o estado do CI externo.
        if (!(e instanceof ErroGitHub) || e.codigo !== 'token') throw e;
        checks[p.numero] = [];
        if (!avisos.length) avisos.push(`${repo}: o token não lê os checks do CI externo; o estado do CI não aparece.`);
      }
    });
  }
  return { id: projeto.id, repo, cfg: projeto.cfg, issues, prs, comentarios, eventos, checks, runs, aguardando, reviews, avisos };
}

// Arquivos .md acrescentados por PRs mesclados no vault.
export async function coletarVault(gh, dono, desde) {
  const repo = `${dono}/${REPOSITORIO_VAULT}`;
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
