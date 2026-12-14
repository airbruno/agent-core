// Canal ao vivo: o que cada sessão de agentes está fazendo agora (docs/CONTRATO.md, "Canal ao vivo").
// O gancho do adaptador publica o estado da sessão num comentário, editado no lugar, da issue com a
// etiqueta `agent-core:ao-vivo`; aqui o painel lê esse comentário e o valida campo a campo: o texto vem
// do GitHub e vai para a tela. Sem DOM e sem armazenamento.

import { ETIQUETA_AO_VIVO, confiavel } from './coletar.mjs';

export const MARCADOR_AO_VIVO = '<!-- agent-core:ao-vivo -->';
export const SEM_SINAL_MS = 10 * 60_000;    // "rodando" sem publicar há mais que isso: sem sinal
export const ENCERRADA_MS = 2 * 3_600_000;  // sessão encerrada some depois disso
export const JANELA_MS = 24 * 3_600_000;    // só as sessões atualizadas nas últimas 24 horas
export const OCIOSA_MS = 30 * 60_000;      // ociosa (a da nuvem não encerra) some depois disso
const PROCURAR_ISSUE_MS = 2 * 60_000;       // a issue do canal muda raramente
const ESTADOS = ['rodando', 'esperando-voce', 'ocioso', 'encerrada'];
const ESTADOS_EXECUCAO = ['rodando', 'concluido', 'falhou', 'interrompido'];
const ORDEM = { 'esperando-voce': 0, rodando: 1, 'sem-sinal': 2, ocioso: 3, encerrada: 4 };
const RE_JSON = /```json[ \t]*\r?\n([\s\S]*?)\r?\n```/;
const RE_DATA = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$/;

const data = (v) => (typeof v === 'string' && RE_DATA.test(v) && Number.isFinite(Date.parse(v)) ? v : null);
const texto = (v, n) => (typeof v === 'string' && v.trim() ? v.trim().slice(0, n) : null);
const numero = (v) => (Number.isFinite(v) && v >= 0 ? Math.floor(v) : null);
const nomeSimples = (v, n = 60) => (typeof v === 'string' && /^[\w:.\- ]{1,60}$/.test(v) ? v.slice(0, n) : null);

// O estado de uma sessão a partir do corpo do comentário; null quando não é do canal ou está fora do formato.
export function lerSessao(corpo) {
  const bruto = String(corpo ?? '');
  if (!bruto.startsWith(MARCADOR_AO_VIVO)) return null;
  const m = RE_JSON.exec(bruto);
  if (!m) return null;
  let d;
  try { d = JSON.parse(m[1]); } catch { return null; }
  if (!d || typeof d !== 'object' || d.v !== 1 || !ESTADOS.includes(d.estado) || !data(d.inicio) || !data(d.atualizado)) return null;
  const sessao = typeof d.sessao === 'string' && /^[\w-]{1,16}$/.test(d.sessao) ? d.sessao : null;
  if (!sessao) return null;
  const agentes = (Array.isArray(d.agentes) ? d.agentes : []).slice(-30)
    .filter((a) => a && typeof a === 'object' && nomeSimples(a.agente) && ESTADOS_EXECUCAO.includes(a.estado) && data(a.inicio))
    .map((a) => ({
      agente: nomeSimples(a.agente), descricao: texto(a.descricao, 80), alvo: typeof a.alvo === 'string' && /^#\d{1,7}$/.test(a.alvo) ? a.alvo : null,
      inicio: a.inicio, fim: data(a.fim), estado: a.estado, ferramentas: numero(a.ferramentas),
      ultimaFerramenta: nomeSimples(a.ultimaFerramenta), tokens: numero(a.tokens),
    }));
  const ferramentas = Object.entries(d.ferramentas && typeof d.ferramentas === 'object' ? d.ferramentas : {})
    .filter(([k, v]) => nomeSimples(k) && numero(v) !== null).map(([k, v]) => [k, numero(v)])
    .sort((a, b) => b[1] - a[1]).slice(0, 40);
  const u = d.ultima && typeof d.ultima === 'object' ? d.ultima : null;
  const t = d.tokens && typeof d.tokens === 'object' ? d.tokens : null;
  return {
    sessao,
    papel: d.papel === 'orquestrador' ? 'orquestrador' : 'sessao',
    estado: d.estado,
    motivo: texto(d.motivo, 120),
    feature: Number.isInteger(d.feature) && d.feature > 0 ? d.feature : null,
    maquina: d.maquina === 'nuvem' ? 'nuvem' : 'local',
    inicio: d.inicio,
    atualizado: d.atualizado,
    ferramentas,
    falhas: numero(d.falhas) ?? 0,
    ultima: u && nomeSimples(u.ferramenta) && data(u.quando) ? { ferramenta: nomeSimples(u.ferramenta), quando: u.quando, agente: nomeSimples(u.agente) } : null,
    tokens: t && [t.entrada, t.saida, t.cache].every((x) => numero(x) !== null) ? { entrada: numero(t.entrada), saida: numero(t.saida), cache: numero(t.cache) } : null,
    agentes,
  };
}

// As sessões de um projeto, dos comentários da issue do canal. `agora` em ms.
export function sessoesDoCanal(comentarios, { projeto, repo, publico = false, dono = null, bots = [], agora }) {
  const sessoes = [];
  for (const c of comentarios ?? []) {
    if (!confiavel(publico, dono, c.user?.login, c.author_association, bots.map((b) => b.toLowerCase()))) continue;
    const s = lerSessao(c.body);
    if (!s) continue;
    const idade = agora - Date.parse(s.atualizado);
    if (idade > JANELA_MS || (s.estado === 'encerrada' && idade > ENCERRADA_MS) || (s.estado === 'ocioso' && idade > OCIOSA_MS)) continue;
    const situacao = s.estado === 'rodando' && idade > SEM_SINAL_MS ? 'sem-sinal' : s.estado;
    sessoes.push({
      ...s, situacao, projeto,
      link: typeof c.html_url === 'string' && c.html_url.startsWith(`https://github.com/${repo}/`) ? c.html_url : null,
      linkFeature: s.feature ? `https://github.com/${repo}/issues/${s.feature}` : null,
    });
  }
  // Uma sessão que reiniciou (na nuvem) pode ter mais de um comentário: fica o mais recente.
  const porSessao = new Map();
  for (const s of sessoes) {
    const atual = porSessao.get(s.sessao);
    if (!atual || Date.parse(s.atualizado) > Date.parse(atual.atualizado)) porSessao.set(s.sessao, s);
  }
  return [...porSessao.values()];
}

export function ordenarSessoes(sessoes) {
  return [...sessoes].sort((a, b) => (ORDEM[a.situacao] - ORDEM[b.situacao]) || (Date.parse(b.atualizado) - Date.parse(a.atualizado)));
}

// Início da janela arredondado para a hora: a URL repete durante a hora e o ETag vale (304 não gasta limite).
export function desdeDoCanal(agora) {
  return new Date(Math.floor((agora - JANELA_MS) / 3_600_000) * 3_600_000).toISOString().replace(/\.\d{3}Z$/, 'Z');
}

// Lê a issue do canal de um projeto e os comentários atualizados na janela. `cache` guarda o número da issue.
export async function lerCanal(gh, projeto, agora, cache) {
  if (!cache.procuradoEm || agora - cache.procuradoEm > PROCURAR_ISSUE_MS) {
    const lista = await gh.get(`/repos/${projeto.repo}/issues`, { labels: ETIQUETA_AO_VIVO, state: 'open', sort: 'created', direction: 'asc', per_page: 1 });
    cache.numero = Array.isArray(lista) && lista[0] && !lista[0].pull_request ? lista[0].number : null;
    cache.procuradoEm = agora;
  }
  if (!cache.numero) return { numero: null, comentarios: [] };
  const comentarios = await gh.paginar(`/repos/${projeto.repo}/issues/${cache.numero}/comments`, { since: desdeDoCanal(agora) });
  return { numero: cache.numero, comentarios };
}

// As sessões que a tela de agentes mostra: as encerradas e as sem sinal ficam de fora (o log de eventos ainda avisa das sem sinal).
export function sessoesNaTela(sessoes) {
  return sessoes.filter((s) => s.situacao !== 'encerrada' && s.situacao !== 'sem-sinal');
}

// Resumo para o cabeçalho da seção e para o selo: quantas sessões em cada situação.
export function contarSessoes(sessoes) {
  const n = { rodando: 0, 'esperando-voce': 0, 'sem-sinal': 0, ocioso: 0, encerrada: 0, agentes: 0 };
  for (const s of sessoes) {
    n[s.situacao] += 1;
    if (s.situacao === 'rodando' || s.situacao === 'esperando-voce') n.agentes += s.agentes.filter((a) => a.estado === 'rodando').length;
  }
  return n;
}

// Sessões inventadas, relativas a `agora`, para o modo de exemplo (sem token).
export function exemploAoVivo(agora) {
  const iso = (minutosAtras) => new Date(agora - minutosAtras * 60_000).toISOString().replace(/\.\d{3}Z$/, 'Z');
  return ordenarSessoes([
    {
      sessao: 'a1b2c3d4', papel: 'orquestrador', estado: 'rodando', situacao: 'rodando', motivo: null, feature: 41, maquina: 'nuvem',
      inicio: iso(48), atualizado: iso(0.1), falhas: 1, projeto: 'exemplo-app', link: null, linkFeature: null,
      ferramentas: [['Bash', 31], ['Read', 22], ['Agent', 6], ['Edit', 4], ['Grep', 3]],
      ultima: { ferramenta: 'Edit', quando: iso(0.1), agente: 'implementador' },
      tokens: { entrada: 18_420, saida: 9_310, cache: 1_204_000 },
      agentes: [
        { agente: 'bibliotecario-de-consulta', descricao: 'Notas do vault', alvo: null, inicio: iso(47), fim: iso(45), estado: 'concluido', ferramentas: 6, ultimaFerramenta: 'Grep', tokens: 8_900 },
        { agente: 'revisor-de-plano', descricao: 'Revisar o plano', alvo: '#41', inicio: iso(44), fim: iso(38), estado: 'concluido', ferramentas: 9, ultimaFerramenta: 'Read', tokens: 21_300 },
        { agente: 'implementador', descricao: 'Tarefa #42', alvo: '#42', inicio: iso(30), fim: iso(16), estado: 'concluido', ferramentas: 41, ultimaFerramenta: 'Bash', tokens: 64_200 },
        { agente: 'revisor', descricao: 'Revisar PR #45', alvo: '#45', inicio: iso(15), fim: iso(9), estado: 'concluido', ferramentas: 12, ultimaFerramenta: 'Bash', tokens: 19_800 },
        { agente: 'implementador', descricao: 'Tarefa #43', alvo: '#43', inicio: iso(7.5), fim: null, estado: 'rodando', ferramentas: 18, ultimaFerramenta: 'Edit', tokens: null },
        { agente: 'seguranca', descricao: 'Revisar PR #45', alvo: '#45', inicio: iso(3), fim: null, estado: 'rodando', ferramentas: 4, ultimaFerramenta: 'Read', tokens: null },
      ],
    },
    {
      sessao: 'e5f6a7b8', papel: 'sessao', estado: 'esperando-voce', situacao: 'esperando-voce', motivo: 'Claude precisa da sua permissão para usar Bash', feature: null, maquina: 'local',
      inicio: iso(12), atualizado: iso(1.5), falhas: 0, projeto: 'exemplo-app', link: null, linkFeature: null,
      ferramentas: [['Read', 9], ['Grep', 5]], ultima: { ferramenta: 'Grep', quando: iso(1.6), agente: null }, tokens: null, agentes: [],
    },
    {
      sessao: 'c9d0e1f2', papel: 'orquestrador', estado: 'ocioso', situacao: 'ocioso', motivo: null, feature: 38, maquina: 'local',
      inicio: iso(190), atualizado: iso(95), falhas: 0, projeto: 'exemplo-app', link: null, linkFeature: null,
      ferramentas: [['Bash', 54], ['Agent', 9]], ultima: { ferramenta: 'Bash', quando: iso(95), agente: null },
      tokens: { entrada: 40_100, saida: 22_870, cache: 3_900_000 },
      agentes: [
        { agente: 'implementador', descricao: 'Tarefa #39', alvo: '#39', inicio: iso(180), fim: iso(140), estado: 'concluido', ferramentas: 66, ultimaFerramenta: 'Bash', tokens: 98_000 },
        { agente: 'revisor', descricao: 'Revisar PR #40', alvo: '#40', inicio: iso(138), fim: iso(130), estado: 'falhou', ferramentas: 3, ultimaFerramenta: 'Bash', tokens: 4_100 },
        { agente: 'revisor', descricao: 'Revisar PR #40', alvo: '#40', inicio: iso(128), fim: iso(110), estado: 'concluido', ferramentas: 15, ultimaFerramenta: 'Read', tokens: 22_500 },
      ],
    },
  ]);
}

// Tempo decorrido para os cronômetros, que andam a cada segundo no aparelho: "12 s", "3 min 05 s", "2 h 07 min", "1 d 4 h".
export function formatarDecorrido(ms) {
  const s = Math.max(0, Math.floor(ms / 1000));
  const dois = (n) => String(n).padStart(2, '0');
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min ${dois(s % 60)} s`;
  if (s < 86_400) return `${Math.floor(s / 3600)} h ${dois(Math.floor((s % 3600) / 60))} min`;
  return `${Math.floor(s / 86_400)} d ${Math.floor((s % 86_400) / 3600)} h`;
}

// Linha do tempo da sessão: uma faixa por agente, na ordem em que apareceram, com as execuções dele.
export function faixasDaSessao(agentes) {
  const faixas = new Map();
  for (const a of agentes) {
    if (!faixas.has(a.agente)) faixas.set(a.agente, []);
    faixas.get(a.agente).push(a);
  }
  return [...faixas.entries()].map(([agente, execucoes]) => ({ agente, execucoes }));
}

// Posição de uma barra na faixa, em % do intervalo [de, ate] (ms); fim nulo = ainda rodando, até `ate`.
export function posicaoDaBarra(inicio, fim, de, ate) {
  const total = Math.max(ate - de, 1);
  const a = Math.min(Math.max(inicio, de), ate);
  const b = Math.min(Math.max(fim ?? ate, a), ate);
  const esquerda = ((a - de) / total) * 100;
  return { esquerda, largura: Math.max(((b - a) / total) * 100, 0.6) };
}
