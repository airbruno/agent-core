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
const RE_REPO = /^[\w.-]+$/;

export function listaDeRepos(texto) {
  return String(texto ?? '').split(/[\s,]+/).map((r) => r.trim()).filter(Boolean);
}

// Início do dia (UTC) de `agora` menos o período e a margem: fixo durante o dia,
// para a URL repetir e o ETag valer.
function desdeDe(agora) {
  const hoje = Date.UTC(agora.getUTCFullYear(), agora.getUTCMonth(), agora.getUTCDate());
  return new Date(hoje - (2 * DIAS_PERIODO - 1 + MARGEM_DIAS) * 86_400_000); // período atual, o anterior e a margem
}

// Uma fonte guarda o cliente (com os ETags) e a lista de projetos entre as leituras.
export function criarFonte({ token, dono, repos = [], fetchFn = fetch, agora = () => new Date() }) {
  const gh = criarGitHub({ token, fetchFn, agora: () => agora().getTime() });
  let projetos = null;
  let descobertoEm = 0;

  async function ler() {
    if (!RE_REPO.test(dono ?? '') || repos.some((r) => !RE_REPO.test(r))) {
      return { ok: false, erro: 'caminho', mensagem: 'Dono ou repositório inválido. Confira as configurações.' };
    }
    try {
      const t = agora();
      if (!projetos || t.getTime() - descobertoEm > REDESCOBRIR_MS) {
        projetos = await descobrirProjetos(gh, dono, repos);
        descobertoEm = t.getTime();
      }
      if (!projetos.length) {
        projetos = null;
        return { ok: false, erro: 'caminho', mensagem: `Nenhum repositório de ${dono} com config.md e versao-agent-core. Confira o dono, a lista de repositórios e o acesso do token.` };
      }
      const desde = desdeDe(t);
      const inicio = new Date(desde.getTime() + MARGEM_DIAS * 86_400_000); // primeiro dia do período anterior
      const brutos = await Promise.all(projetos.map((p) => coletarProjeto(gh, p, desde, inicio, dono)));
      const notas = await coletarVault(gh, dono, desde).catch((e) => {
        if (e instanceof ErroGitHub && (e.codigo === 'token' || e.codigo === 'caminho')) return []; // vault fora do alcance do token: só as notas ficam sem dados
        throw e;
      });
      const { doc, avisos } = montar(brutos, notas, t, t, dono);
      avisos.push(...brutos.flatMap((b) => b.avisos ?? []));
      const erros = validar(doc);
      if (erros.length) return { ok: false, erro: 'esquema', mensagem: `O cálculo gerou um documento fora do esquema: ${erros.slice(0, 2).join(' ')}` };
      return { ok: true, doc, avisos, uso: { ...gh.estado } };
    } catch (e) {
      if (e instanceof ErroGitHub) return { ok: false, erro: e.codigo, mensagem: e.message, ate: e.ate };
      return { ok: false, erro: 'formato', mensagem: 'Os dados do GitHub vieram num formato inesperado.' };
    }
  }

  return { ler, esquecer: () => { gh.esquecer(); projetos = null; }, estado: gh.estado };
}
