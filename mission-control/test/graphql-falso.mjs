// Responde às consultas de src/graphql.mjs a partir dos mesmos dados (no formato da REST) de um GitHub
// falso, como o GitHub responderia. Serve para conferir que a leitura pela GraphQL e pela REST dão o
// mesmo documento. `issues`, `prs`, `comentarios` e `eventos` (número -> lista) no formato da REST.
const autor = (u) => (u?.login ? (u.login.endsWith('[bot]') ? { login: u.login.slice(0, -5), __typename: 'Bot' } : { login: u.login, __typename: 'User' }) : null);
const lista = (nodes) => ({ nodes });

export function respostaGraphql({ query, variables }, { issues = [], prs = [], comentarios = [], eventos = {} }) {
  const comentariosDe = (n) => lista(comentarios.filter((c) => Number(c.issue_url.split('/').pop()) === n).map((c, i) => ({
    databaseId: c.id ?? i, body: c.body, createdAt: c.created_at, updatedAt: c.updated_at ?? c.created_at,
    lastEditedAt: c.updated_at && c.created_at && c.updated_at === c.created_at ? null : (c.updated_at ?? c.created_at), url: c.html_url ?? null,
    authorAssociation: c.author_association ?? 'NONE', author: autor(c.user),
  })).slice(-100));
  const atribuicoes = (n) => lista((eventos[n] ?? []).filter((e) => e.event === 'assigned').map((e) => ({ createdAt: e.created_at, assignee: autor(e.assignee) })));
  const comum = (x) => ({ number: x.number, title: x.title, body: x.body, createdAt: x.created_at, updatedAt: x.updated_at, closedAt: x.closed_at ?? null,
    url: x.html_url, authorAssociation: x.author_association ?? 'OWNER', author: autor(x.user), assignees: lista((x.assignees ?? []).map((a) => ({ login: a.login }))),
    comments: comentariosDe(x.number), timelineItems: atribuicoes(x.number) });
  const pagina = (nodes) => {
    const inicio = Number(variables.depois ?? 0);
    const fim = inicio + 50;
    return { pageInfo: { hasNextPage: fim < nodes.length, endCursor: String(fim) }, nodes: nodes.slice(inicio, fim) };
  };
  if (query.startsWith('query McIssues')) {
    let l = issues.filter((i) => !i.pull_request);
    if (variables.estados) l = l.filter((i) => variables.estados.includes(i.state.toUpperCase()));
    if (variables.desde) l = l.filter((i) => i.updated_at >= variables.desde.replace(/\.\d{3}Z$/, 'Z'));
    l = [...l].sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
    return { data: { repository: { issues: pagina(l.map((i) => ({ ...comum(i), state: i.state.toUpperCase(), labels: lista((i.labels ?? []).map((e) => ({ name: typeof e === 'string' ? e : e.name }))) }))) } } };
  }
  if (query.startsWith('query McPrs')) {
    const estado = (p) => (p.state === 'open' ? 'OPEN' : p.merged_at ? 'MERGED' : 'CLOSED');
    const l = prs.filter((p) => variables.estados.includes(estado(p))).sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1));
    return { data: { repository: { pullRequests: pagina(l.map((p) => ({ ...comum(p), state: estado(p), isDraft: p.draft === true, mergedAt: p.merged_at ?? null,
      baseRefName: p.base.ref, headRefName: p.head.ref, headRefOid: p.head.sha,
      reviewRequests: lista((p.requested_reviewers ?? []).map((r) => ({ requestedReviewer: { login: r.login } }))),
      reviews: lista([]) }))) } } };
  }
  return { errors: [{ message: 'consulta desconhecida' }] };
}
