// Leitura ao vivo: junta a coleta no GitHub e o cálculo num único `metricas.json`
// em memória, sem repositório de dados no meio. A fonte é isolada nesta função
// (`ler` devolve { ok, doc } como o lerExemplo), para trocar por outra origem,
// como um relé de webhooks com SSE, sem mexer na tela.
// Sem DOM e sem armazenamento.

import { criarGitHub, ErroGitHub } from './github.mjs';
import { descobrirProjetos, coletarProjeto, coletarVault } from './coletar.mjs';
import { montar, DIAS_PERIODO, MARGEM_DIAS } from './calcular.mjs';
import { validar } from './dados.mjs';

const REDESCOBRIR_MS = 10 * 60_000; // a lista de projetos muda raramente
const RE_REPO = /^(?!\.{1,2}$)[\w.-]+$/;

export function listaDeRepos(texto) {
  return String(texto ?? '').split(/[\s,]+/).map((r) => r.trim()).filter(Boolean);
}

// Início do dia (UTC) de `agora` menos o período atual, o anterior e a margem: fixo durante o dia,
// para a URL repetir e o ETag valer.
function desdeDe(agora) {
  const hoje = Date.UTC(agora.getUTCFullYear(), agora.getUTCMonth(), agora.getUTCDate());
  return new Date(hoje - (2 * DIAS_PERIODO + MARGEM_DIAS) * 86_400_000);
}

// Uma fonte guarda o cliente (com os ETags) e a lista de projetos entre as leituras.
export function criarFonte({ token, dono, repos = [], fetchFn = fetch, agora = () => new Date() }) {
  const gh = criarGitHub({ token, fetchFn, agora: () => agora().getTime() });
  let projetos = null;
  let avisosDescoberta = [];
  let descobertoEm = 0;

  async function ler() {
    if (!RE_REPO.test(dono ?? '') || repos.some((r) => !RE_REPO.test(r))) {
      return { ok: false, erro: 'caminho', mensagem: 'Dono ou repositório inválido. Confira as configurações.' };
    }
    gh.iniciarCiclo();
    try {
      const t = agora();
      if (!projetos || t.getTime() - descobertoEm > REDESCOBRIR_MS) {
        avisosDescoberta = [];
        projetos = await descobrirProjetos(gh, dono, repos, avisosDescoberta);
        descobertoEm = t.getTime();
      }
      if (!projetos.length) {
        projetos = null;
        return { ok: false, erro: 'caminho', mensagem: `Nenhum repositório de ${dono} com config.md e versao-agent-core. Confira o dono, a lista de repositórios e o acesso do token.` };
      }
      const desde = desdeDe(t);
      const inicioAnterior = new Date(t.getTime() - 2 * DIAS_PERIODO * 86_400_000); // as execuções de CI valem desde o período anterior
      const avisos = [...avisosDescoberta];
      // Um projeto que falha não derruba os outros; limite e token valem para todos.
      const lidos = await Promise.allSettled(projetos.map((p) => coletarProjeto(gh, p, desde, inicioAnterior, dono)));
      const brutos = [];
      lidos.forEach((l, i) => {
        if (l.status === 'fulfilled') { brutos.push(l.value); return; }
        const e = l.reason;
        if (e instanceof ErroGitHub && (e.codigo === 'limite' || e.codigo === 'token')) throw e;
        avisos.push(`${projetos[i].repo}: não consegui ler agora (${e instanceof ErroGitHub ? e.message : 'resposta inesperada'}).`);
      });
      if (!brutos.length) throw new ErroGitHub('rede', 'Nenhum projeto pôde ser lido agora.');
      const repoDoVault = brutos[0].cfg['repositorio-de-conhecimento'] || null;
      const notas = await coletarVault(gh, dono, desde, repoDoVault).catch((e) => {
        if (e instanceof ErroGitHub && (e.codigo === 'token' || e.codigo === 'caminho')) return []; // vault fora do alcance do token: só as notas ficam sem dados
        throw e;
      });
      const { doc, avisos: avisosDoCalculo } = montar(brutos, notas, t, t, dono);
      avisos.push(...avisosDoCalculo, ...brutos.flatMap((b) => b.avisos ?? []));
      const erros = validar(doc);
      if (erros.length) return { ok: false, erro: 'esquema', mensagem: `O cálculo gerou um documento fora do esquema: ${erros.slice(0, 2).join(' ')}` };
      gh.encerrarCiclo();
      return { ok: true, doc, avisos, uso: { ...gh.estado } };
    } catch (e) {
      if (e instanceof ErroGitHub) return { ok: false, erro: e.codigo, mensagem: e.message, ate: e.ate };
      return { ok: false, erro: 'formato', mensagem: 'Os dados do GitHub vieram num formato inesperado.' };
    }
  }

  return { ler, esquecer: () => { gh.esquecer(); projetos = null; }, estado: gh.estado };
}
