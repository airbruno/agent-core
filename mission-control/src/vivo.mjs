// Leitura ao vivo: junta a coleta no GitHub e o cálculo num único `metricas.json`
// em memória, sem repositório de dados no meio. A fonte é isolada nesta função
// (`ler` devolve { ok, doc } como o lerExemplo), para trocar por outra origem,
// como um relé de webhooks com SSE, sem mexer na tela.
// Sem DOM e sem armazenamento.
//
// Para não refazer dezenas de pedidos a cada ciclo, cada repositório tem uma sonda barata
// (coletar.mjs, `sondarProjeto`): com a mesma assinatura da leitura anterior, o projeto é pulado e
// vale o que já foi lido. Uma leitura completa acontece de qualquer forma de tempos em tempos
// (o estado do CI externo não mexe na sonda) e quando o dono pede "Atualizar".

import { criarGitHub, ErroGitHub } from './github.mjs';
import { descobrirProjetos, coletarProjeto, coletarVault, sondarProjeto } from './coletar.mjs';
import { montar, DIAS_PERIODO, MARGEM_DIAS } from './calcular.mjs';
import { validar } from './dados.mjs';
import { lerCanal, sessoesDoCanal, ordenarSessoes } from './aovivo.mjs';

const REDESCOBRIR_MS = 10 * 60_000; // a lista de projetos muda raramente
const COMPLETO_MS = 5 * 60_000;     // sem mudança na sonda, ainda assim relê o projeto inteiro neste intervalo
const COMPLETO_CI_MS = 60_000;      // projeto com CI externo: os checks não aparecem na sonda
const VAULT_MS = 10 * 60_000;       // as notas do vault mudam devagar
const RE_REPO = /^(?!\.{1,2}$)[\w.-]+$/;
export const PERIODOS = [7, 30];

// Chama o aviso de quem lê sem deixar um erro dele derrubar a leitura.
function avisar(fn, valor) {
  if (typeof fn !== 'function') return;
  try { fn(valor); } catch { /* o erro é da tela, não da leitura */ }
}

export function listaDeRepos(texto) {
  return String(texto ?? '').split(/[\s,]+/).map((r) => r.trim()).filter(Boolean);
}

// Início do dia (UTC) de `agora` menos o período atual, o anterior e a margem: fixo durante o dia,
// para a URL repetir e o ETag valer.
function desdeDe(agora, dias) {
  const hoje = Date.UTC(agora.getUTCFullYear(), agora.getUTCMonth(), agora.getUTCDate());
  return new Date(hoje - (2 * dias + MARGEM_DIAS) * 86_400_000);
}

// Uma fonte guarda o cliente (com os ETags), a lista de projetos e a última leitura de cada um.
// `dias`: janela (7 ou 30). `bots`, `ciExterno` e `vault`: configurações do aparelho (ver coletar.mjs).
export function criarFonte({ token, dono, repos = [], fetchFn = fetch, agora = () => new Date(), dias = DIAS_PERIODO, bots = [], ciExterno = [], vault = null, tempoLimite, esperaRede, graphql = false }) {
  const gh = criarGitHub({ token, fetchFn, enxugado: true, agora: () => agora().getTime(), ...(tempoLimite ? { tempoLimite } : {}), ...(esperaRede !== undefined ? { esperaRede } : {}) });
  const janela = PERIODOS.includes(dias) ? dias : DIAS_PERIODO;
  let projetos = null;
  // Experimental. A GraphQL não tem ETag: ela só lê o projeto que ainda não tem nada no cache (a primeira
  // leitura no aparelho), e a REST, com 304, segue dali. Desliga sozinha na primeira falha que não é de rede.
  let usarGraphql = graphql === true;
  const lidosPelaGraphql = new Set(); // depois de uma leitura pela GraphQL, a seguinte é pela REST, que enche o cache
  let avisosDescoberta = [];
  let descobertoEm = 0;
  const lidos = new Map();   // repo -> { bruto, assinatura, lidoEm, desde }
  let notasGuardadas = null; // { notas, lidoEm, repo, desde }
  let ultimo = null;         // { doc, avisos, minuto }
  const canais = new Map();  // repo -> { numero, procuradoEm }: a issue do canal ao vivo
  // O que a leitura rápida do canal pediu continua no cache de ETags quando a leitura completa termina.
  const doCanal = (url) => {
    const u = url.toLowerCase();
    return [...canais.entries()].some(([repo, c]) => u.startsWith(`${gh.api}/repos/${repo}/issues`.toLowerCase())
      && (u.includes('agent-core%3aao-vivo') || (c.numero && u.includes(`/issues/${c.numero}/comments`))));
  };

  async function lerProjeto(p, t, desde, inicioAnterior, completo) {
    const guardado = lidos.get(p.repo);
    const assinatura = await sondarProjeto(gh, p);
    const validade = p.cfg['ci-externo'] ? COMPLETO_CI_MS : COMPLETO_MS;
    if (guardado && !completo && guardado.assinatura === assinatura && guardado.desde === desde.getTime() && t.getTime() - guardado.lidoEm < validade) {
      return { bruto: guardado.bruto, pulado: true };
    }
    // A lista de issues da leitura completa (a sonda, com per_page=3, não conta).
    const pelaGraphql = usarGraphql && !lidosPelaGraphql.has(p.repo) && !gh.temCache(`${gh.api}/repos/${p.repo}/issues?per_page=100`);
    const bruto = await coletarProjeto(gh, p, desde, inicioAnterior, dono, { bots, graphql: pelaGraphql });
    if (bruto.graphqlFalhou) usarGraphql = false;
    else if (pelaGraphql) lidosPelaGraphql.add(p.repo);
    lidos.set(p.repo, { bruto, assinatura, lidoEm: t.getTime(), desde: desde.getTime() });
    return { bruto, pulado: false };
  }

  // `completo`: ignora as sondas e relê tudo (o botão "Atualizar").
  // Carregamento progressivo: `aoDescobrir(ids)` recebe os projetos assim que a lista é conhecida, e
  // `aoProjeto({ id, doc, pendentes })` é chamado quando cada projeto chega, com um documento parcial
  // (só os projetos lidos até ali) e os ids que ainda faltam. Um erro nos avisos não atrapalha a leitura.
  async function ler({ completo = false, aoDescobrir = null, aoProjeto = null } = {}) {
    if (!RE_REPO.test(dono ?? '') || repos.some((r) => !RE_REPO.test(r))) {
      return { ok: false, erro: 'caminho', mensagem: 'Dono ou repositório inválido. Confira as configurações.' };
    }
    gh.iniciarCiclo();
    const antes = { requisicoes: gh.estado.requisicoes, reaproveitadas: gh.estado.reaproveitadas };
    const comecou = Date.now();
    try {
      const t = agora();
      if (!projetos || t.getTime() - descobertoEm > REDESCOBRIR_MS) {
        avisosDescoberta = [];
        projetos = await descobrirProjetos(gh, dono, repos, avisosDescoberta, { ciExterno, vault });
        descobertoEm = t.getTime();
      }
      if (!projetos.length) {
        projetos = null;
        return { ok: false, erro: 'caminho', mensagem: `Nenhum repositório de ${dono} com config.md e versao-agent-core. Confira o dono, a lista de repositórios e o acesso do token.` };
      }
      const desde = desdeDe(t, janela);
      avisar(aoDescobrir, projetos.map((p) => p.id));
      const inicioAnterior = new Date(t.getTime() - 2 * janela * 86_400_000); // as execuções de CI valem desde o período anterior
      const avisos = [...avisosDescoberta];
      // O vault depende só do config.md (já lido): vai junto com os projetos. Falha de rede nele não derruba a leitura.
      const repoDoVault = projetos[0].cfg['repositorio-de-conhecimento'] || null;
      const vaultValido = notasGuardadas && !completo && notasGuardadas.repo === repoDoVault && notasGuardadas.desde === desde.getTime()
        && t.getTime() - notasGuardadas.lidoEm < VAULT_MS;
      const leituraVault = vaultValido ? null : coletarVault(gh, dono, desde, repoDoVault).then(
        (notas) => { notasGuardadas = { notas, lidoEm: t.getTime(), repo: repoDoVault, desde: desde.getTime() }; },
        (e) => {
          if (e instanceof ErroGitHub && (e.codigo === 'token' || e.codigo === 'caminho')) { notasGuardadas = { notas: [], lidoEm: t.getTime(), repo: repoDoVault, desde: desde.getTime() }; return; }
          if (e instanceof ErroGitHub && e.codigo === 'limite') throw e;
          avisos.push('Notas do vault: não consegui ler agora; usando a leitura anterior.');
          notasGuardadas ??= { notas: [], lidoEm: 0, repo: repoDoVault, desde: desde.getTime() };
        });
      // Um projeto que falha não derruba os outros; limite e token valem para todos.
      const chegados = new Map(); // índice -> bruto, para os documentos parciais
      const parcial = (i, bruto) => {
        if (!aoProjeto) return;
        chegados.set(i, bruto);
        const pendentes = projetos.filter((_, k) => !chegados.has(k)).map((p) => p.id);
        try {
          const lista = projetos.map((_, k) => chegados.get(k)).filter(Boolean);
          const { doc } = montar(lista, notasGuardadas?.notas ?? [], t, t, dono, { dias: janela });
          avisar(aoProjeto, { id: projetos[i].id, doc, pendentes });
        } catch { avisar(aoProjeto, { id: projetos[i].id, doc: null, pendentes }); }
      };
      const lerUm = (p, i) => lerProjeto(p, t, desde, inicioAnterior, completo).then(
        (v) => { parcial(i, v.bruto); return v; },
        (e) => { const velho = lidos.get(p.repo); parcial(i, velho && velho.desde === desde.getTime() ? velho.bruto : null); throw e; });
      const [resultados] = await Promise.all([Promise.allSettled(projetos.map(lerUm)), leituraVault]);
      const brutos = [];
      const pulados = new Set();
      const falhos = new Set();
      resultados.forEach((l, i) => {
        if (l.status === 'fulfilled') {
          brutos.push(l.value.bruto);
          if (l.value.pulado) pulados.add(projetos[i].repo.toLowerCase());
          return;
        }
        const e = l.reason;
        if (e instanceof ErroGitHub && (e.codigo === 'limite' || e.codigo === 'token')) throw e;
        // Conexão ruim: vale a última leitura boa deste projeto, se a janela é a mesma.
        const velho = lidos.get(projetos[i].repo);
        falhos.add(projetos[i].repo.toLowerCase()); // os ETags dele continuam valendo para a próxima tentativa
        if (velho && velho.desde === desde.getTime()) {
          brutos.push(velho.bruto);
          avisos.push(`${projetos[i].repo}: não consegui ler agora; mostrando a leitura de ${new Date(velho.lidoEm).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}.`);
          return;
        }
        avisos.push(`${projetos[i].repo}: não consegui ler agora (${e instanceof ErroGitHub ? e.message : 'resposta inesperada'}).`);
      });
      if (!brutos.length) throw new ErroGitHub('rede', 'Nenhum projeto pôde ser lido agora.');


      // O que foi pulado de propósito continua no cache de ETags.
      const prefixos = [...pulados, ...falhos].map((r) => `${gh.api}/repos/${r}/`.toLowerCase());
      if (vaultValido) prefixos.push(`${gh.api}/repos/${(repoDoVault || `${dono}/knowledge-vault`)}/`.toLowerCase());
      const encerrar = () => gh.encerrarCiclo((url) => doCanal(url) || prefixos.some((p) => url.toLowerCase().startsWith(p)));
      const uso = () => ({ ...gh.estado, ciclo: { requisicoes: gh.estado.requisicoes - antes.requisicoes, semCusto: gh.estado.reaproveitadas - antes.reaproveitadas,
        ms: Date.now() - comecou, lidos: projetos.length - pulados.size, pulados: pulados.size } });

      // Nada mudou e o minuto é o mesmo: o documento anterior vale, sem recalcular.
      const minuto = Math.floor(t.getTime() / 60_000);
      if (ultimo && ultimo.minuto === minuto && vaultValido && pulados.size === projetos.length && brutos.length === projetos.length) {
        encerrar();
        return { ok: true, doc: ultimo.doc, avisos: ultimo.avisos, uso: uso(), igual: true };
      }

      const { doc, avisos: avisosDoCalculo } = montar(brutos, notasGuardadas.notas, t, t, dono, { dias: janela });
      avisos.push(...avisosDoCalculo, ...brutos.flatMap((b) => b.avisos ?? []));
      const erros = validar(doc);
      if (erros.length) return { ok: false, erro: 'esquema', mensagem: `O cálculo gerou um documento fora do esquema: ${erros.slice(0, 2).join(' ')}` };
      encerrar();
      ultimo = { doc, avisos, minuto };
      return { ok: true, doc, avisos, uso: uso() };
    } catch (e) {
      if (e instanceof ErroGitHub) return { ok: false, erro: e.codigo, mensagem: e.message, ate: e.ate, recusado: e.recusado === true };
      return { ok: false, erro: 'formato', mensagem: 'Os dados do GitHub vieram num formato inesperado.' };
    }
  }

  // Leitura rápida do canal ao vivo, só a issue do canal de cada projeto (com ETag). Precisa da lista de
  // projetos da leitura completa; antes dela, devolve `pendente`.
  async function lerAoVivo() {
    if (!projetos) return { ok: false, pendente: true };
    const t = agora().getTime();
    const lista = projetos;
    const resultados = await Promise.allSettled(lista.map((p) => {
      if (!canais.has(p.repo)) canais.set(p.repo, {});
      return lerCanal(gh, p, t, canais.get(p.repo));
    }));
    const sessoes = [];
    let comCanal = 0;
    for (const [i, r] of resultados.entries()) {
      if (r.status === 'rejected') {
        const e = r.reason;
        if (e instanceof ErroGitHub) return { ok: false, erro: e.codigo, mensagem: e.message, ate: e.ate };
        return { ok: false, erro: 'formato', mensagem: 'O canal ao vivo veio num formato inesperado.' };
      }
      if (r.value.numero) comCanal += 1;
      sessoes.push(...sessoesDoCanal(r.value.comentarios, { projeto: lista[i].id, repo: lista[i].repo, publico: lista[i].publico === true, dono, bots, agora: t }));
    }
    return { ok: true, sessoes: ordenarSessoes(sessoes), canais: comCanal, projetos: lista.length, lidoEm: t };
  }

  return {
    ler,
    lerAoVivo,
    esquecer: () => { gh.esquecer(); projetos = null; lidos.clear(); notasGuardadas = null; ultimo = null; canais.clear(); },
    abortar: () => gh.abortar(),
    estado: gh.estado,
    get versaoCache() { return gh.versaoCache; },
    exportarCache: () => gh.exportarCache(),
    importarCache: (entradas) => gh.importarCache(entradas),
  };
}
