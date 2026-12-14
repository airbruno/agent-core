// Leitura experimental pela API GraphQL do GitHub (configuração "Ler pela GraphQL").
// Numa consulta por página vêm as issues e os PRs com os comentários, as atribuições e os reviews,
// que pela REST são uma lista inteira mais um pedido por issue. Menos bytes e menos idas na primeira
// leitura; em troca, a GraphQL não tem ETag (cada leitura gasta pontos do limite dela) e não cobre o
// Actions, os checks nem o vault, que continuam pela REST. A sonda também continua pela REST.
// Os objetos saem no formato da REST: o resto da coleta (coletar.mjs) não muda.
// Sem DOM e sem armazenamento.

import { ErroGitHub } from './github.mjs';

const POR_PAGINA = 50;    // nós com comentários aninhados: páginas menores para o GitHub não estourar o tempo
const MAXIMO_PAGINAS = 20;

const FRAGMENTOS = `
fragment Autor on Actor { login __typename }
fragment Responsavel on Assignee { __typename ... on User { login } ... on Bot { login } ... on Mannequin { login } ... on Organization { login } }
fragment Comentario on IssueComment { databaseId body createdAt updatedAt lastEditedAt url authorAssociation author { ...Autor } }
fragment Atribuicoes on AssignedEvent { createdAt assignee { ...Responsavel } }`;

const CAMPOS_COMUNS = `number title body createdAt updatedAt closedAt url authorAssociation
  author { ...Autor }
  assignees(first: 20) { nodes { login } }
  comments(last: 100) { nodes { ...Comentario } }
  timelineItems(itemTypes: [ASSIGNED_EVENT], first: 100) { nodes { ...Atribuicoes } }`;

export const CONSULTA_ISSUES = `query McIssues($dono: String!, $nome: String!, $depois: String, $desde: DateTime, $estados: [IssueState!]) {
  repository(owner: $dono, name: $nome) {
    issues(first: ${POR_PAGINA}, after: $depois, states: $estados, filterBy: { since: $desde }, orderBy: { field: CREATED_AT, direction: DESC }) {
      pageInfo { hasNextPage endCursor }
      nodes { state ${CAMPOS_COMUNS} labels(first: 50) { nodes { name } } }
    }
  }
}${FRAGMENTOS}`;

export const CONSULTA_PRS = `query McPrs($dono: String!, $nome: String!, $depois: String, $estados: [PullRequestState!]) {
  repository(owner: $dono, name: $nome) {
    pullRequests(first: ${POR_PAGINA}, after: $depois, states: $estados, orderBy: { field: UPDATED_AT, direction: DESC }) {
      pageInfo { hasNextPage endCursor }
      nodes {
        state isDraft mergedAt baseRefName headRefName headRefOid ${CAMPOS_COMUNS}
        reviewRequests(first: 20) { nodes { requestedReviewer { ... on User { login } ... on Bot { login } ... on Mannequin { login } } } }
        reviews(last: 100) { nodes { state submittedAt author { ...Autor } } }
      }
    }
  }
}${FRAGMENTOS}`;

// Na REST, a conta de um bot termina em "[bot]"; na GraphQL, não. A coleta confia em contas "[bot]".
const login = (a) => (a?.login ? (a.__typename === 'Bot' && !a.login.endsWith('[bot]') ? `${a.login}[bot]` : a.login) : null);
const usuario = (a) => (login(a) ? { login: login(a) } : null);
const nos = (conexao) => (Array.isArray(conexao?.nodes) ? conexao.nodes.filter(Boolean) : []);

// Comentário como `/issues/comments` devolve. Editado na GraphQL é `lastEditedAt`; na REST, `updated_at`
// diferente de `created_at`: um comentário nunca editado sai com as duas datas iguais.
function comentarioRest(c, api, repo, numero) {
  return {
    id: c.databaseId ?? null, body: c.body ?? '', created_at: c.createdAt, updated_at: c.lastEditedAt ? c.updatedAt : c.createdAt,
    html_url: c.url ?? null, user: usuario(c.author), author_association: c.authorAssociation, issue_url: `${api}/repos/${repo}/issues/${numero}`,
    atualizado: c.updatedAt, // só para o filtro `since`; a coleta não lê
  };
}
const eventosRest = (n) => nos(n.timelineItems).map((e) => ({ event: 'assigned', created_at: e.createdAt, assignee: usuario(e.assignee) }));

export function issueRest(n) {
  return {
    number: n.number, title: n.title, body: n.body ?? '', state: String(n.state).toLowerCase() === 'open' ? 'open' : 'closed',
    created_at: n.createdAt, updated_at: n.updatedAt, closed_at: n.closedAt ?? null, html_url: n.url,
    labels: nos(n.labels).map((l) => ({ name: l.name })), assignees: nos(n.assignees).map((a) => ({ login: a.login })),
    user: usuario(n.author), author_association: n.authorAssociation,
  };
}

export function prRest(n) {
  return {
    number: n.number, title: n.title, body: n.body ?? '', state: n.state === 'OPEN' ? 'open' : 'closed', draft: n.isDraft === true,
    created_at: n.createdAt, updated_at: n.updatedAt, closed_at: n.closedAt ?? null, merged_at: n.mergedAt ?? null, html_url: n.url,
    base: { ref: n.baseRefName }, head: { sha: n.headRefOid, ref: n.headRefName },
    user: usuario(n.author), author_association: n.authorAssociation,
    assignees: nos(n.assignees).map((a) => ({ login: a.login })),
    requested_reviewers: nos(n.reviewRequests).map((r) => r.requestedReviewer).filter((r) => r?.login).map((r) => ({ login: r.login })),
  };
}

// Todas as páginas de uma conexão; `parar(no)` verdadeiro encerra (PRs fechados mais velhos que a margem).
async function paginas(gh, consulta, variaveis, caminho, parar = null) {
  const itens = [];
  let depois = null;
  for (let i = 0; i < MAXIMO_PAGINAS; i += 1) {
    const dados = await gh.consultar(consulta, { ...variaveis, depois });
    if (dados?.repository === null) throw new ErroGitHub('caminho', 'Repositório não encontrado pela GraphQL.');
    const conexao = caminho(dados);
    if (!conexao || !Array.isArray(conexao.nodes)) throw new ErroGitHub('graphql', 'A GraphQL respondeu num formato inesperado.');
    for (const n of conexao.nodes) {
      if (!n) continue;
      if (parar && parar(n)) return itens;
      itens.push(n);
    }
    if (!conexao.pageInfo?.hasNextPage) return itens;
    depois = conexao.pageInfo.endCursor;
  }
  return itens;
}

// As listas que coletarProjeto lê pela REST, no mesmo formato: issues abertas, issues atualizadas desde
// `desde`, PRs (abertos e fechados atualizados desde `desde`) e comentários atualizados desde `desde`;
// mais os eventos de atribuição de cada issue e PR e os reviews de cada PR aberto.
export async function listasPorGraphql(gh, repo, desde) {
  const [dono, nome] = repo.split('/');
  const desdeIso = desde.toISOString();
  const issues = (d) => d?.repository?.issues;
  const prs = (d) => d?.repository?.pullRequests;
  const [abertasN, recentesN, prsAbertosN, prsFechadosN] = await Promise.all([
    paginas(gh, CONSULTA_ISSUES, { dono, nome, estados: ['OPEN'], desde: null }, issues),
    paginas(gh, CONSULTA_ISSUES, { dono, nome, estados: null, desde: desdeIso }, issues),
    paginas(gh, CONSULTA_PRS, { dono, nome, estados: ['OPEN'] }, prs),
    paginas(gh, CONSULTA_PRS, { dono, nome, estados: ['CLOSED', 'MERGED'] }, prs, (n) => new Date(n.updatedAt) < desde),
  ]);
  const unicos = (lista) => [...new Map(lista.map((n) => [n.number, n])).values()];
  const todasIssues = unicos([...abertasN, ...recentesN]);
  const todosPrs = unicos([...prsAbertosN, ...prsFechadosN]);

  const comentarios = [];
  const eventos = {};
  for (const n of [...todasIssues, ...todosPrs]) {
    for (const c of nos(n.comments)) if (c.updatedAt >= desdeIso) comentarios.push(comentarioRest(c, gh.api, repo, n.number));
    eventos[n.number] = eventosRest(n);
  }
  // A REST devolve os comentários do repositório em ordem de criação.
  comentarios.sort((a, b) => (a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : (a.id ?? 0) - (b.id ?? 0)));
  const reviews = {};
  for (const n of prsAbertosN) reviews[n.number] = nos(n.reviews).map((r) => ({ user: usuario(r.author), state: r.state, submitted_at: r.submittedAt ?? null }));

  return {
    abertas: abertasN.map(issueRest),
    recentes: recentesN.map(issueRest),
    prs: todosPrs.map(prRest),
    comentarios: comentarios.map(({ atualizado, ...c }) => c),
    eventos,  // número -> eventos crus no formato da REST (só `assigned`, o único que o cálculo lê)
    reviews,  // número do PR aberto -> reviews crus no formato da REST
  };
}
