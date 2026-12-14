// Cálculo das métricas e das listas do Mission Control, a partir do que o
// coletar.mjs leu do GitHub. Sem DOM, sem rede e sem armazenamento.
// Tudo sai de etiquetas, PRs, issues e dos marcadores fixos do contrato
// ("Rodada N de 3", "Tentativa N de 2", "Motivo:", "Execução: <agente>").
// Gera o documento no formato de mission-control/ESQUEMA.md (esquema 2).
// Fonte das regras: docs/CONTRATO.md ("Métricas do workflow").

export const ESQUEMA = 2;
export const DIAS_PERIODO = 7;
export const MARGEM_DIAS = 30; // quanto antes do período ainda se lê para achar rodadas, tentativas e criações

export const AGENTES = ['orquestrador', 'revisor-de-plano', 'implementador', 'revisor', 'juridico', 'seguranca',
  'bibliotecario-de-consulta', 'bibliotecario-de-registro', 'mantenedor-diario'];

const RE_RODADA = /Rodada\s+(\d+)\s+de\s+3/g;
const RE_TENTATIVA = /Tentativa\s+(\d+)\s+de\s+2/g;
const RE_MOTIVO = /^\W*Motivo:\W*(\d)/gm;
// Um trecho "Execução: ..." vai até o fim da linha ou até o próximo "Execução:" na mesma linha.
const RE_EXECUCAO = /Execução:([^\n]*?)(?=Execução:|\n|$)/g;
const CONCLUSOES_FALHA = ['failure', 'timed_out', 'startup_failure'];
const CONCLUSOES_CI = ['success', ...CONCLUSOES_FALHA]; // cancelada, pulada e neutra não contam
const RE_FECHA = /\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)/gi;

// ---------- Utilidades ----------

const numeros = (re, texto) => Array.from(String(texto ?? '').matchAll(re), (m) => Number(m[1]));
const grupos1 = (re, texto) => Array.from(String(texto ?? '').matchAll(re), (m) => m[1]);
const escapar = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const soma = (lista) => lista.reduce((a, b) => a + b, 0);
const maximo = (lista) => (lista.length ? Math.max(...lista) : null);
// Tira de cada ponta os caracteres de `chars`, como o strip do Python.
const aparar = (texto, chars) => {
  let i = 0;
  let f = texto.length;
  while (i < f && chars.includes(texto[i])) i += 1;
  while (f > i && chars.includes(texto[f - 1])) f -= 1;
  return texto.slice(i, f);
};

export function arredondar(v, casas = 1) {
  const f = 10 ** casas;
  return Math.round((v + Number.EPSILON) * f) / f;
}
export function media(valores, casas = 1) {
  const v = valores.filter((x) => x !== null && x !== undefined);
  return v.length ? arredondar(soma(v) / v.length, casas) : null;
}
const horas = (inicio, fim) => (fim - inicio) / 3_600_000;
const fracao = (a, b) => (b ? arredondar(a / b, 2) : null);

// Texto de uma seção "## titulo" até a próxima "## ".
export function secao(corpo, titulo) {
  const re = new RegExp(`^##\\s+${escapar(titulo)}\\s*$([\\s\\S]*?)(?=^##\\s|(?![\\s\\S]))`, 'm');
  const m = re.exec(corpo ?? '');
  return m ? m[1].trim() : '';
}

export function contarNaoVerificados(corpo) {
  const m = /N[ãa]o verificad[oa][^:\n]*:\**\s*(.*)/.exec(corpo ?? '');
  if (!m) return null;
  const texto = aparar(m[1].replace(/<!--.*?-->/g, '').trim(), ' .*');
  if (!texto || /^(?:nada|nenhum|nenhuma|-)$/i.test(texto)) return 0;
  return texto.split(/;|,|\s+e\s+/).filter((p) => p.trim()).length;
}

// ---------- Classificação ----------

export const eMae = (i) => i.corpo.includes('## Sua vez') && i.corpo.includes('## Objetivo');
export const eTarefa = (i) => !eMae(i) && i.corpo.includes('## Critério de pronto');

export function tentativa(issue, comentarios) {
  const textos = [issue.corpo, ...(comentarios[issue.numero] ?? []).map((c) => c.corpo)];
  return maximo(textos.flatMap((t) => numeros(RE_TENTATIVA, t)));
}
export function motivo(numero, comentarios) {
  const achados = (comentarios[numero] ?? []).flatMap((c) => numeros(RE_MOTIVO, c.corpo));
  const ultimo = achados[achados.length - 1];
  return ultimo >= 1 && ultimo <= 6 ? ultimo : null;
}
export function rodadas(pr, comentarios) {
  return maximo((comentarios[pr.numero] ?? []).flatMap((c) => numeros(RE_RODADA, c.corpo)));
}
// Os agentes de cada trecho "Execução:". O orquestrador às vezes junta vários numa linha
// ("revisor, regulatorio e juridico (#429)", "implementador, revisor (#402); ..."): conta cada um.
// O que está entre parênteses e o que vem depois de um travessão ou de um ponto é comentário.
// Só valem nomes conhecidos: os das fichas e os agentes próprios do projeto.
export function agentesDaExecucao(texto, conhecidos = AGENTES) {
  const nomes = [];
  for (const trecho of grupos1(RE_EXECUCAO, texto)) {
    const limpo = trecho.replace(/`/g, '').replace(/\([^)]*\)/g, ' ').split(/\s[—–-]\s|\.(?:\s|$)|:/)[0];
    for (const t of limpo.split(/[,;/]|\s+e\s+|\s+and\s+/)) {
      const nome = t.trim().toLowerCase();
      if (conhecidos.includes(nome)) nomes.push(nome);
    }
  }
  return nomes;
}
// As fichas e, depois, os agentes próprios do projeto (`.claude/agents/`), como o `regulatorio` do Logbook.
export const agentesDoProjeto = (p) => [...AGENTES, ...(p.agentes ?? []).filter((a) => !AGENTES.includes(a)).sort()];
function execucoes(mae, comentarios, conhecidos = AGENTES) {
  const textos = [mae.corpo, ...(comentarios[mae.numero] ?? []).map((c) => c.corpo)];
  return textos.flatMap((t) => agentesDaExecucao(t, conhecidos));
}
export const tarefasDaMae = (mae) => numeros(/#(\d+)/g, secao(mae.corpo, 'Tarefas'));
export const fecha = (pr) => numeros(RE_FECHA, pr.corpo);

// A issue mãe do PR final: a que ele fecha ("Closes #N"); sem isso, a única mãe que ele cita.
// Citar duas mães sem fechar nenhuma é ambíguo: nenhuma é escolhida.
export function maeDoFinal(pr, maes) {
  const porNumero = new Map(maes.map((m) => [m.numero, m]));
  for (const n of fecha(pr)) if (porNumero.has(n)) return porNumero.get(n);
  const citadas = [...new Set(numeros(/#(\d+)/g, `${pr.titulo}\n${pr.corpo}`))].filter((n) => porNumero.has(n));
  return citadas.length === 1 ? porNumero.get(citadas[0]) : null;
}

// ---------- Merge automático (contrato, seções "Merge automático" e "Mission Control") ----------
// Só pelos marcadores no PR final e na issue mãe, nunca pela conta que fez o merge (a dos agentes
// pode ser a mesma do dono). Marcador ausente, ilegível ou editado deixa o estado conservador:
// tópico sensível aguardando o dono, nunca "mesclado automaticamente". Um comentário só conta com
// `editado === false` (sem a informação, conta como editado).

export const TOPICOS = ['financeiro', 'dados-pessoais', 'integridade-de-dados', 'acesso-e-segredos', 'dependencias',
  'producao-e-ci', 'efeito-externo', 'juridico-e-regulado', 'governanca-dos-agentes'];
const TOPICO_JURIDICO = 'juridico-e-regulado';
const nfc = (t) => String(t ?? '').normalize('NFC');
const primeiraLinha = (t) => nfc(t).split(/\r?\n/).map((l) => l.trim()).find(Boolean) ?? '';
const valoresDe = (t, campo) => Array.from(nfc(t).matchAll(new RegExp(`^[ \\t]*${escapar(campo)}:(.*)$`, 'gm')), (m) => m[1].trim());
const umValor = (t, campo) => { const v = valoresDe(t, campo); return v.length === 1 ? v[0] : null; };
const intacto = (c) => c.editado === false;
const RE_REGISTRO = /registro\s*do\s*plano/i; // também mal escrito ("**Registro do plano**")
const RE_CLASSIFICACAO = /classifica[cç][aã]o\s*de\s*t[oó]picos/i; // idem ("**Classificação de tópicos:** nenhum")
const RE_NOME = /[\p{L}\p{N}](?:[\p{L}\p{N}_-]*[\p{L}\p{N}])?/u;
const RE_CONHECIDO = new RegExp(`(?<![\\p{L}\\p{N}_-])(${TOPICOS.map(escapar).join('|')})(?![\\p{L}\\p{N}_-])`, 'gu');

// Tópicos sensíveis de um valor de "Tópicos:" ou "Classificação de tópicos:" (mesma regra do `ler_topicos`
// do gate). "nenhum" (com ou sem explicação) não dá tópico, a menos que a explicação cite um da lista. Fora
// isso, a primeira palavra de cada item separado por vírgula é um tópico (da lista ou outro nome: qualquer
// nome conta como sensível), mais os da lista citados em qualquer ponto. Vazio ou sem nome: null (ilegível).
export function lerTopicos(valor) {
  const v = nfc(valor).trim().toLowerCase();
  const citados = Array.from(v.matchAll(RE_CONHECIDO), (m) => m[1]);
  if (/^nenhum(?![\p{L}\p{N}_-])/u.test(v)) return [...new Set(citados)].sort();
  const nomes = v.split(',').map((item) => RE_NOME.exec(item)?.[0]).filter(Boolean);
  if (!nomes.length) return null;
  return [...new Set([...nomes, ...citados])].sort();
}

const CABECAS_VEREDITO = ['Revisão do PR final', 'Jurídico — Revisão do PR final', 'Segurança — Revisão do PR final'];

// Tópicos sensíveis do PR final aberto, para o painel: a união entre a última classificação do
// orquestrador (no commit atual), o plano (linha "Tópicos:" da issue mãe e os registros do plano) e os
// vereditos do PR final. Devolve { topicos, sensivel, ilegivel }: `sensivel` com algum tópico ou com algum
// marcador ausente, ilegível, editado ou de outro commit (`ilegivel`), um `Veredito:` que não seja
// APROVADO incluído. Quem decide o merge é o gate, em código; isto só mostra.
export function topicosDoFinal(p, pr, mae) {
  if (!mae) return { topicos: [], sensivel: true, ilegivel: true };
  const sha = String(pr.sha ?? '').toLowerCase();
  const achados = new Set();
  let ilegivel = false;
  const travar = () => { ilegivel = true; };
  const somar = (valor) => {
    const t = valor === null ? null : lerTopicos(valor);
    if (t === null) travar(); else t.forEach((x) => achados.add(x));
  };
  const doPr = [...(p.comentarios[pr.numero] ?? [])].sort((a, b) => a.criado - b.criado);

  // Classificação de tópicos: a última; ausente, editada, ilegível ou de outro commit = sensível.
  const classificacoes = doPr.filter((c) => primeiraLinha(c.corpo).startsWith('Classificação de tópicos:'));
  const ultima = classificacoes[classificacoes.length - 1];
  if (!ultima || classificacoes.some((c) => !intacto(c))) travar();
  else {
    const commit = umValor(ultima.corpo, 'Commit');
    if (commit && commit.toLowerCase() === sha) somar(primeiraLinha(ultima.corpo).slice('Classificação de tópicos:'.length));
    else travar();
  }

  // Plano: a linha "Tópicos:" do corpo da issue mãe e cada "Registro do plano" (sem registro = sensível).
  const doCorpo = valoresDe(mae.corpo, 'Tópicos');
  if (!doCorpo.length) travar();
  for (const v of doCorpo) somar(v);
  const registros = (p.comentarios[mae.numero] ?? []).filter((c) => RE_REGISTRO.test(nfc(c.corpo).replace(/[*_`#>~]/g, '')));
  if (!registros.length) travar();
  for (const r of registros) {
    const valor = umValor(r.corpo, 'Tópicos');
    const ok = intacto(r) && primeiraLinha(r.corpo) === 'Registro do plano' && valor !== null
      && aparar(umValor(r.corpo, 'Branch da feature') ?? '', '`').trim() === pr.ramo && umValor(r.corpo, 'Jurídico') !== null;
    if (ok) somar(valor); else travar();
  }

  // Vereditos do PR final: no commit atual, os Tópicos: contam e um Veredito: que não seja APROVADO deixa
  // para o dono; editado ou ilegível, de qualquer commit, é sensível. DONO DECIDE do jurídico é o tópico
  // juridico-e-regulado.
  for (const c of doPr) {
    const cabeca = primeiraLinha(c.corpo);
    if (cabeca.startsWith('Jurídico') && nfc(c.corpo).includes('DONO DECIDE')) achados.add(TOPICO_JURIDICO);
    if (!CABECAS_VEREDITO.includes(cabeca)) continue;
    const commit = umValor(c.corpo, 'Commit');
    const valor = umValor(c.corpo, 'Tópicos');
    const topicos = valor === null ? null : lerTopicos(valor);
    const veredito = umValor(c.corpo, 'Veredito');
    if (!intacto(c) || !commit || topicos === null || !veredito) { travar(); continue; }
    if (commit.toLowerCase() !== sha) continue;
    topicos.forEach((x) => achados.add(x));
    if (veredito !== 'APROVADO') travar();
  }
  const topicos = [...achados].sort((a, b) => {
    const ia = TOPICOS.indexOf(a); const ib = TOPICOS.indexOf(b);
    return ia < 0 && ib < 0 ? (a < b ? -1 : 1) : ia < 0 ? 1 : ib < 0 ? -1 : ia - ib;
  });
  return { topicos, sensivel: topicos.length > 0 || ilegivel, ilegivel };
}

// A feature usa o merge automático quando o PR final ou a issue mãe têm ao menos um marcador dele: uma
// classificação de tópicos, um registro do plano ou uma linha "Merge automático:", legível ou não, editado
// ou não. Sem nenhum, o PR final mostra o estado de sempre, sem o selo de tópico sensível; com um só, vale
// a regra conservadora inteira.
export function usaMergeAutomatico(p, pr, mae) {
  const numeros = [pr.numero, ...(mae ? [mae.numero] : [])];
  return numeros.some((n) => (p.comentarios[n] ?? []).some((c) => {
    const corpo = nfc(c.corpo);
    const semMarcas = corpo.replace(/[*_`#>~]/g, '');
    return RE_CLASSIFICACAO.test(semMarcas) || RE_REGISTRO.test(semMarcas)
      || /^[ \t]*Merge automático:/m.test(corpo);
  }));
}

// PR final mesclado pelo merge automático: a linha "Merge automático: #<PR> <sha>" (o sha inteiro do
// commit mesclado) num comentário intacto do PR final e num da issue mãe.
export function mescladoAutomaticamente(p, pr, mae) {
  if (!mae || !pr.mesclado || pr.tipo !== 'final') return false;
  const sha = String(pr.sha ?? '').toLowerCase();
  if (!/^[0-9a-f]{40}$/.test(sha)) return false;
  const marca = new RegExp(`^[ \\t]*Merge automático:[ \\t]*#${pr.numero}[ \\t]+${sha}(?![0-9A-Za-z])`, 'm');
  const tem = (numero) => (p.comentarios[numero] ?? []).some((c) => intacto(c) && marca.test(nfc(c.corpo)));
  return tem(pr.numero) && tem(mae.numero);
}

// ---------- Métricas ----------

const DIA_MS = 86_400_000;
const TOQUES_PREVISTOS = 2; // aprovar o plano e fazer o merge: o resto é intervenção não prevista

// Percentil com interpolação linear (p50 de [1, 3] é 2).
export function percentil(valores, p, casas = 2) {
  const v = valores.filter((x) => x !== null && x !== undefined).sort((a, b) => a - b);
  if (!v.length) return null;
  const pos = (v.length - 1) * p; // interpolação linear entre as duas amostras vizinhas
  const baixo = Math.floor(pos);
  const alto = Math.ceil(pos);
  return arredondar(v[baixo] + (v[alto] - v[baixo]) * (pos - baixo), casas);
}

// `n`: tamanho da amostra (quantos itens entraram na conta). `itens`: o que compõe o número, com link.
const MAX_ITENS = 20;
function metrica(id, valor, nota = null, detalhe = undefined, p90 = undefined, { n, itens } = {}) {
  const m = { id, valor };
  if (nota) m.nota = nota;
  if (detalhe !== undefined) m.detalhe = detalhe;
  if (p90 !== undefined && p90 !== null) m.p90 = p90;
  if (typeof n === 'number') m.n = n;
  if (itens?.length) m.itens = itens.slice(0, MAX_ITENS);
  return m;
}
const item = (texto, link) => ({ rotulo: String(texto).slice(0, 90), link });
const deIssue = (i) => item(`#${i.numero} ${i.titulo}`, i.link);
const dePr = (pr) => item(`PR #${pr.numero} ${pr.titulo}`, pr.link);
// Detalhe do merge automático: "nenhum", os tópicos da lista, outros nomes e, por último, "ilegivel".
const ordemTopico = (t) => (t === 'nenhum' ? -1 : t === 'ilegivel' ? Infinity : TOPICOS.indexOf(t) >= 0 ? TOPICOS.indexOf(t) : TOPICOS.length);
// Quem escreveu um veredito "Rodada N de 3", pelo cabeçalho fixo do contrato.
const agenteDoVeredito = (corpo) => {
  const cabeca = primeiraLinha(corpo);
  return cabeca.startsWith('Jurídico') ? 'juridico' : cabeca.startsWith('Segurança') ? 'seguranca' : 'revisor';
};

// Métricas de uma janela [inicio, fim]. Só as que dependem de eventos dentro da
// janela podem ser recalculadas para outras janelas (ver SEM_TENDENCIA).
export function calcularMetricas(projetos, notasVault, inicio, fim, dono, geral = false) {
  const noPeriodo = (d) => d !== null && d !== undefined && inicio <= d && d <= fim;
  const dias = Math.max(1, Math.round((fim - inicio + 1) / DIA_MS));
  const tarefasMescladas = [];
  const finaisMesclados = [];
  const ciclosTarefa = [];
  const ciclosFeature = [];
  const rodadasPrs = [];
  const naoVerificados = [];
  const temposRetrabalho = [];
  const recuperacoes = [];
  const esperas = [];
  const paresEspera = []; // [espera, ciclo] do mesmo PR final
  const chamadas = [];
  const ciExt = [];
  const execFeature = [];
  const execProjeto = [];
  const falhasCi = [];       // [projeto, chave do PR] de cada execução com falha
  let execucoesCi = 0;       // execuções concluídas (sucesso ou falha)
  let reexecucoesCi = 0;
  let falhas = 0;
  let subAtivas = 0;
  let bloqueadas = 0;
  let ajustes = 0;
  let paradas = 0;
  let featuresAtivas = 0;
  let featuresComRetrabalho = 0;
  let entregues = 0;         // features concluídas que tinham uma issue mãe
  let entreguesComFalha = 0; // ...e precisaram de tarefa de correção
  let temCi = false;
  const porMotivo = {};
  // Itens que compõem cada número (para o detalhamento), etapas do funil, Pareto, merge automático e custo.
  const itens = { finais: [], falhaMudanca: [], espera: [], rodadas: [], naoVerificados: [], recuperacao: [], bloqueadas: [],
    correcao: [], retrabalho: [], paradas: [], falhasCi: [], prsComFalha: new Map() };
  const etapas = { plano: [], implementacao: [], revisao: [], prova: [], merge: [] };
  const primeiraPorProjeto = [];   // [projeto, 1 se aprovado na rodada 1]
  const bloqueiosPeriodo = {};     // motivo -> comentários "Motivo:" na janela
  const extrasPorAgente = {};      // agente -> vereditos de rodada 2 ou 3 na janela
  const porTopico = {};            // tópico (ou nenhum/ilegivel) -> PRs finais mesclados (só de quem usa o merge automático)
  let automaticos = 0;
  const execEntregue = [];
  let tarefasEntregues = 0;
  let horasCi = 0;
  const prsComCi = new Set();

  for (const p of projetos) {
    const issues = new Map(p.issues.map((i) => [i.numero, i]));
    const maes = p.issues.filter(eMae);
    const com = p.comentarios;
    const comCorrecao = (mae) => tarefasDaMae(mae).some((n) => issues.has(n) && tentativa(issues.get(n), com));
    for (const pr of p.prs) {
      if (pr.tipo === 'tarefa' && noPeriodo(pr.mesclado)) {
        tarefasMescladas.push(pr);
        const r = rodadas(pr, com);
        if (r) { rodadasPrs.push(r); primeiraPorProjeto.push([p.id, r === 1 ? 1 : 0]); }
        if (r > 1) {
          const primeiro = (com[pr.numero] ?? []).filter((c) => numeros(RE_RODADA, c.corpo).length).map((c) => c.criado.getTime());
          if (primeiro.length) temposRetrabalho.push(horas(Math.min(...primeiro), pr.mesclado));
          itens.rodadas.push(dePr(pr));
        }
        const n = contarNaoVerificados(pr.corpo);
        if (n !== null) naoVerificados.push(n);
        if (n) itens.naoVerificados.push(dePr(pr));
        etapas.revisao.push(Math.max(0, horas(pr.criado, pr.mesclado)));
        for (const numero of fecha(pr)) {
          const i = issues.get(numero);
          if (!i) continue;
          ciclosTarefa.push(horas(i.criada, pr.mesclado));
          etapas.implementacao.push(Math.max(0, horas(i.criada, pr.criado)));
        }
      }
      if (pr.tipo === 'final' && noPeriodo(pr.mesclado)) {
        finaisMesclados.push(pr);
        itens.finais.push(dePr(pr));
        const mae = maeDoFinal(pr, maes);
        if (mae) {
          ciclosFeature.push(horas(mae.criada, pr.mesclado));
          entregues += 1;
          if (comCorrecao(mae)) { entreguesComFalha += 1; itens.falhaMudanca.push(deIssue(mae)); }
          const refs = tarefasDaMae(mae);
          const criadas = refs.map((n) => issues.get(n)?.criada?.getTime()).filter((t) => Number.isFinite(t));
          if (criadas.length) etapas.plano.push(Math.max(0, horas(mae.criada, Math.min(...criadas))));
          execEntregue.push(execucoes(mae, com, agentesDoProjeto(p)).length);
          tarefasEntregues += refs.length;
          if (mescladoAutomaticamente(p, pr, mae)) automaticos += 1;
          if (usaMergeAutomatico(p, pr, mae)) {
            const t = topicosDoFinal(p, pr, mae);
            const rotulos = [...t.topicos, ...(t.ilegivel ? ['ilegivel'] : []), ...(t.sensivel ? [] : ['nenhum'])];
            for (const r of rotulos) porTopico[r] = (porTopico[r] ?? 0) + 1;
          }
        }
        const pedidos = (p.eventos[pr.numero] ?? [])
          .filter((e) => e.evento === 'assigned' && e.atribuido === dono && e.criado <= pr.mesclado)
          .map((e) => e.criado.getTime());
        const espera = pedidos.length ? horas(Math.max(...pedidos), pr.mesclado) : null;
        if (espera !== null) { esperas.push(espera); itens.espera.push(dePr(pr)); }
        etapas.prova.push(Math.max(0, horas(pr.criado, pedidos.length ? Math.max(...pedidos) : pr.mesclado)));
        etapas.merge.push(espera ?? 0);
        if (mae) paresEspera.push([espera ?? 0, horas(mae.criada, pr.mesclado)]); // sem marcação, a espera é 0
      }
      if (pr.tipo === 'tarefa') {
        for (const c of com[pr.numero] ?? []) {
          if (!noPeriodo(c.criado) || !(maximo(numeros(RE_RODADA, c.corpo)) > 1)) continue;
          const a = agenteDoVeredito(c.corpo);
          extrasPorAgente[a] = (extrasPorAgente[a] ?? 0) + 1;
        }
      }
    }
    for (const i of p.issues) {
      if (!eTarefa(i)) continue;
      for (const c of com[i.numero] ?? []) {
        if (!noPeriodo(c.criado)) continue;
        for (const m of numeros(RE_MOTIVO, c.corpo)) if (m >= 1 && m <= 6) bloqueiosPeriodo[m] = (bloqueiosPeriodo[m] ?? 0) + 1;
      }
      if (!i.aberta && noPeriodo(i.fechada)) {
        const marcas = (com[i.numero] ?? []).filter((c) => numeros(RE_MOTIVO, c.corpo).length).map((c) => c.criado.getTime());
        if (marcas.length) { recuperacoes.push(horas(Math.min(...marcas), i.fechada)); itens.recuperacao.push(deIssue(i)); }
      }
      if (!(i.aberta || noPeriodo(i.criada) || noPeriodo(i.fechada))) continue;
      subAtivas += 1;
      const m = motivo(i.numero, com);
      if (i.aberta && (m || i.etiquetas.includes('agente:bloqueada'))) {
        bloqueadas += 1;
        itens.bloqueadas.push(deIssue(i));
        if (m) porMotivo[m] = (porMotivo[m] ?? 0) + 1;
      }
      if (tentativa(i, com) && noPeriodo(i.criada)) { falhas += 1; itens.correcao.push(deIssue(i)); }
    }
    for (const mae of maes) {
      ajustes += (com[mae.numero] ?? []).filter((c) => noPeriodo(c.criado) && c.corpo.includes('AJUSTES NECESSÁRIOS')).length;
      const ativa = mae.aberta || noPeriodo(mae.fechada) || noPeriodo(mae.criada);
      if (!ativa) continue;
      featuresAtivas += 1;
      const refs = tarefasDaMae(mae);
      const maisDeUmaRodada = p.prs.some((pr) => pr.tipo === 'tarefa' && fecha(pr).some((n) => refs.includes(n)) && rodadas(pr, com) > 1);
      if (comCorrecao(mae) || maisDeUmaRodada) { featuresComRetrabalho += 1; itens.retrabalho.push(deIssue(mae)); }
      if (mae.aberta && secao(mae.corpo, 'Sua vez').includes('retomar esta feature')) { paradas += 1; itens.paradas.push(deIssue(mae)); }
      const ex = execucoes(mae, com, agentesDoProjeto(p));
      execFeature.push(ex.length);
      execProjeto.push([p.id, ex.length]);
      const finaisDaMae = p.prs.filter((pr) => pr.tipo === 'final' && maeDoFinal(pr, maes) === mae);
      chamadas.push(soma([mae.numero, ...finaisDaMae.map((f) => f.numero)]
        .map((n) => (p.eventos[n] ?? []).filter((e) => e.evento === 'assigned' && e.atribuido === dono).length)));
    }
    for (const r of p.runs ?? []) {
      if (!noPeriodo(r.criado) || !CONCLUSOES_CI.includes(r.conclusao)) continue;
      execucoesCi += 1;
      if ((r.tentativa ?? 1) > 1) reexecucoesCi += 1;
      const doRun = p.prs.find((x) => x.numero === r.pr) ?? p.prs.find((x) => x.sha === r.sha) ?? null;
      const chave = `${p.id}#${r.pr ?? doRun?.numero ?? (r.ramo || r.sha)}`;
      prsComCi.add(chave);
      if (r.atualizado) horasCi += Math.max(0, horas(r.criado, r.atualizado));
      if (CONCLUSOES_FALHA.includes(r.conclusao)) {
        falhasCi.push([p.id, chave]);
        itens.falhasCi.push(item(`${r.nome} · ${r.ramo || r.sha}`, r.link));
        if (!itens.prsComFalha.has(chave)) itens.prsComFalha.set(chave, doRun ? dePr(doRun) : item(`${r.nome} · ${r.ramo || r.sha}`, r.link));
      }
    }
    if (p.cfg['ci-externo']) {
      temCi = true;
      // Checks do CI externo no PR final: cada um conta na janela em que terminou.
      for (const pr of p.prs) {
        if (pr.tipo !== 'final') continue;
        for (const c of p.checks[pr.numero] ?? []) {
          if (c.app === 'github-actions' || !CONCLUSOES_CI.includes(c.conclusao) || !noPeriodo(c.concluido)) continue;
          execucoesCi += 1;
          if (CONCLUSOES_FALHA.includes(c.conclusao)) falhasCi.push([p.id, `${p.id}#${pr.numero}`]);
        }
        if (pr.aberto || noPeriodo(pr.mesclado)) ciExt.push((p.checks[pr.numero] ?? []).filter((c) => c.app !== 'github-actions').length);
      }
    }
  }

  const idsProjetos = new Set(projetos.map((p) => p.id));
  const notas = notasVault.filter((n) => noPeriodo(n.mesclado) && (geral || idsProjetos.has(n.arquivo.split('/')[0])));
  const somaPorProjeto = (pares) => {
    const out = {};
    for (const [id, n] of pares) out[id] = (out[id] ?? 0) + n;
    return out;
  };
  const porProjeto = somaPorProjeto(execProjeto);
  const falhasPorProjeto = somaPorProjeto(falhasCi.map(([id]) => [id, 1]));
  const prsComFalha = new Set(falhasCi.map(([, chave]) => chave)).size;
  const ordenado = (obj) => Object.entries(obj).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  const sobreCiclo = soma(paresEspera.map(([, c]) => c));
  const primeiras = {};
  for (const [id, ok] of primeiraPorProjeto) { primeiras[id] ??= [0, 0]; primeiras[id][0] += ok; primeiras[id][1] += 1; }
  const tempo = (id, lista, nota, extra = {}) => metrica(id, percentil(lista, 0.5), nota, undefined, percentil(lista, 0.9), { n: lista.length, ...extra });
  const execEntregues = soma(execEntregue);

  return {
    vazao: [
      metrica('prs-tarefa-por-dia', arredondar(tarefasMescladas.length / dias, 1), 'PRs de tarefa mesclados por dia'),
      metrica('features-por-semana', finaisMesclados.length, 'PRs finais mesclados: a frequência de entrega', undefined, undefined, { itens: itens.finais }),
      tempo('ciclo-tarefa', ciclosTarefa, 'mediana, da criação da sub-issue ao merge na branch da feature'),
      tempo('ciclo-feature', ciclosFeature, 'mediana (lead time), da criação da issue mãe ao merge na principal', { itens: itens.finais }),
    ],
    funil: [
      tempo('etapa-plano', etapas.plano, 'da criação da issue mãe à primeira tarefa criada, nas features entregues'),
      tempo('etapa-implementacao', etapas.implementacao, 'da criação da tarefa à abertura do PR dela'),
      tempo('etapa-revisao', etapas.revisao, 'da abertura do PR de tarefa ao merge na branch da feature'),
      tempo('etapa-prova', etapas.prova, 'da abertura do PR final ao pedido de merge (ou ao merge, quando automático)'),
      tempo('etapa-merge', etapas.merge, 'do pedido de merge ao merge do PR final; 0 quando ninguém foi marcado'),
    ],
    dependencia: [
      metrica('autonomia', fracao(chamadas.filter((c) => c <= TOQUES_PREVISTOS).length, chamadas.length),
        `features sem intervenção além de aprovar o plano e fazer o merge (${chamadas.length} ativas)`, undefined, undefined, { n: chamadas.length }),
      metrica('intervencoes-nao-previstas', media(chamadas.map((c) => Math.max(0, c - TOQUES_PREVISTOS))), 'chamadas além dos 2 toques previstos, por feature'),
      metrica('parcela-espera-dono', sobreCiclo ? Math.min(1, arredondar(soma(paresEspera.map(([e]) => e)) / sobreCiclo, 2)) : null,
        'parcela do lead time gasta esperando por você'),
      tempo('espera-pelo-dono', esperas, 'mediana, da marcação como responsável ao merge do PR final', { itens: itens.espera }),
      metrica('chamadas-por-feature', media(chamadas), 'vezes em que você foi marcado como responsável, por feature', undefined, undefined, { n: chamadas.length }),
      metrica('merge-automatico', fracao(automaticos, entregues), `${automaticos} de ${entregues} features entregues entraram pelo merge automático`,
        Object.keys(porTopico).sort((a, b) => ordemTopico(a) - ordemTopico(b) || (a < b ? -1 : 1)).map((t) => ({ rotulo: t, valor: porTopico[t] })), undefined, { n: entregues }),
    ],
    retrabalho: [
      metrica('rodadas-por-pr', media(rodadasPrs), `${rodadasPrs.length} PRs de tarefa com veredito`, undefined, undefined, { n: rodadasPrs.length, itens: itens.rodadas }),
      metrica('aprovados-de-primeira', fracao(rodadasPrs.filter((r) => r === 1).length, rodadasPrs.length), 'PRs de tarefa aprovados na rodada 1',
        ordenado(primeiras).map(([k, [ok, total]]) => ({ rotulo: k, valor: fracao(ok, total) })), undefined, { n: rodadasPrs.length, itens: itens.rodadas }),
      tempo('tempo-em-retrabalho', temposRetrabalho, 'mediana, do primeiro veredito ao merge, só PRs com mais de 1 rodada', { itens: itens.rodadas }),
      metrica('rodadas-extras', soma(Object.values(extrasPorAgente)), 'vereditos de rodada 2 ou 3 em PRs de tarefa, por quem devolveu',
        ordenado(extrasPorAgente).map(([k, v]) => ({ rotulo: k, valor: v }))),
      metrica('taxa-de-correcao', fracao(falhas, subAtivas), `${falhas} tarefas de correção em ${subAtivas} tarefas`, undefined, undefined, { n: subAtivas, itens: itens.correcao }),
      metrica('features-com-retrabalho', fracao(featuresComRetrabalho, featuresAtivas), `${featuresComRetrabalho} de ${featuresAtivas} features, por correção ou mais de 1 rodada`, undefined, undefined, { n: featuresAtivas, itens: itens.retrabalho }),
      metrica('ajustes-revisor-de-plano', ajustes, 'vereditos AJUSTES NECESSÁRIOS'),
      metrica('reexecucoes-de-ci', reexecucoesCi, 'execuções de CI em PRs que precisaram de nova tentativa'),
      metrica('nao-verificados-por-pr', media(naoVerificados), 'itens declarados como não verificados, por PR de tarefa', undefined, undefined, { n: naoVerificados.length, itens: itens.naoVerificados }),
    ],
    confiabilidade: [
      metrica('taxa-falha-de-mudanca', fracao(entreguesComFalha, entregues), `${entreguesComFalha} de ${entregues} features entregues precisaram de tarefa de correção`, undefined, undefined, { n: entregues, itens: itens.falhaMudanca }),
      tempo('tempo-de-recuperacao', recuperacoes, 'mediana, do bloqueio ou falha ao fechamento da tarefa', { itens: itens.recuperacao }),
      metrica('tarefas-bloqueadas', fracao(bloqueadas, subAtivas), `${bloqueadas} de ${subAtivas} tarefas`,
        ordenado(porMotivo).map(([k, v]) => ({ rotulo: String(k), valor: v })), undefined, { n: subAtivas, itens: itens.bloqueadas }),
      metrica('bloqueios-no-periodo', soma(Object.values(bloqueiosPeriodo)), 'comentários de bloqueio (linha Motivo:) na janela, por motivo',
        ordenado(bloqueiosPeriodo).map(([k, v]) => ({ rotulo: String(k), valor: v }))),
      metrica('execucoes-ci-com-falha', falhasCi.length, 'execuções de CI em PRs que falharam',
        ordenado(falhasPorProjeto).map(([k, v]) => ({ rotulo: k, valor: v })), undefined, { itens: itens.falhasCi }),
      metrica('taxa-falha-ci', fracao(falhasCi.length, execucoesCi), `${falhasCi.length} de ${execucoesCi} execuções concluídas (Actions e CI externo)`, undefined, undefined, { n: execucoesCi, itens: itens.falhasCi }),
      metrica('prs-com-falha-de-ci', prsComFalha, 'PRs com ao menos uma execução de CI que falhou', undefined, undefined, { itens: [...itens.prsComFalha.values()] }),
      metrica('ci-externo-por-feature', temCi ? media(ciExt) : null, temCi ? 'checks do CI externo no PR final' : 'nenhum projeto declara CI externo'),
    ],
    saude: [
      metrica('features-paradas', paradas, 'marcadas pela vigia', undefined, undefined, { itens: itens.paradas }),
      metrica('execucoes-por-feature', media(execFeature), 'linhas Execução: na issue mãe', undefined, undefined, { n: execFeature.length }),
      metrica('execucoes-por-feature-entregue', media(execEntregue), 'execuções de agente por feature entregue na janela: o custo de uma entrega', undefined, undefined, { n: execEntregue.length }),
      metrica('execucoes-por-tarefa', tarefasEntregues ? arredondar(execEntregues / tarefasEntregues, 1) : null, 'execuções de agente por tarefa, nas features entregues', undefined, undefined, { n: tarefasEntregues }),
      metrica('ci-por-pr', prsComCi.size ? arredondar(horasCi / prsComCi.size, 2) : null, 'tempo de CI (do início ao fim de cada execução) por PR com execução na janela', undefined, undefined, { n: prsComCi.size }),
      metrica('execucoes-por-projeto', soma(Object.values(porProjeto)), 'features ativas no período',
        ordenado(porProjeto).map(([k, v]) => ({ rotulo: k, valor: v }))),
    ],
    conhecimento: [
      metrica('notas-criadas', notas.length, 'notas novas no vault'),
      metrica('skills-criadas', null, 'sem fonte ainda'),
      metrica('skills-promovidas', null, 'sem fonte ainda'),
    ],
  };
}

// Métricas que dependem do estado de agora (itens abertos), não só de eventos
// da janela: não têm período anterior nem série diária.
export const SEM_TENDENCIA = new Set(['autonomia', 'intervencoes-nao-previstas', 'chamadas-por-feature', 'taxa-de-correcao',
  'features-com-retrabalho', 'tarefas-bloqueadas', 'ci-externo-por-feature', 'features-paradas', 'execucoes-por-feature',
  'execucoes-por-projeto', 'skills-criadas', 'skills-promovidas']);

// Valor atual com o período anterior e a série diária (7 pontos, do mais antigo ao mais novo).
// Pontos da série: um por dia na janela de 7 dias; 10 trechos de 3 dias na de 30.
export const pontosDaSerie = (dias) => (dias <= 7 ? dias : 10);

export function calcularComTendencia(projetos, notasVault, inicio, fim, dono, geral = false, dias = DIAS_PERIODO) {
  const atual = calcularMetricas(projetos, notasVault, inicio, fim, dono, geral);
  const anterior = calcularMetricas(projetos, notasVault, new Date(inicio.getTime() - dias * DIA_MS), new Date(inicio.getTime() - 1), dono, geral);
  const pontos = pontosDaSerie(dias);
  const passo = (dias * DIA_MS) / pontos;
  const diarias = Array.from({ length: pontos }, (_, k) => {
    const ini = new Date(inicio.getTime() + k * passo);
    return calcularMetricas(projetos, notasVault, ini, new Date(ini.getTime() + passo - 1), dono, geral);
  });
  for (const [grupo, lista] of Object.entries(atual)) {
    for (const m of lista) {
      if (SEM_TENDENCIA.has(m.id)) continue;
      const em = (g) => g[grupo].find((x) => x.id === m.id);
      m.anterior = em(anterior)?.valor ?? null;
      m.serie = diarias.map((d) => em(d)?.valor ?? null);
      // Nas métricas de tempo, o p90 de cada trecho também (o p50 é a própria `serie`).
      if (m.p90 !== undefined) m.serieP90 = diarias.map((d) => em(d)?.p90 ?? null);
    }
  }
  return atual;
}

// ---------- Listas ----------

export function classificarAcao(linha) {
  const t = linha.toLowerCase();
  if (t.includes('retomar')) return 'retomar-feature';
  if (t.includes('merge') || t.includes('mesclar')) return 'fazer-merge';
  if (t.includes('plano') || t.includes('aprovar')) return 'aprovar-plano';
  return 'destravar-tarefa';
}

const semComentarios = (t) => t.replace(/<!--[\s\S]*?-->/g, '');

// Itens que esperam pelo dono do projeto, calculados do estado do GitHub e sem
// depender do texto que o agente escreveu em "Sua vez". Um item que o bloco
// "Sua vez" já traz (mesma ação e mesma feature, ou mesmo link) não se repete.
function derivarEspera(p, { dono, abertas, prsAbertos, suaVez, infos }) {
  const chaves = new Set();
  const links = new Set(); // qualquer ação já lista este item
  const maesCobertas = new Set();
  const marcar = (v) => {
    chaves.add(`${v.acao}|${v.link}`);
    links.add(v.link);
    const m = /^Feature #(\d+)/.exec(v.detalhe);
    if (m) { chaves.add(`${v.acao}|mae${m[1]}`); maesCobertas.add(Number(m[1])); }
  };
  suaVez.forEach(marcar);
  const juntar = (acao, titulo, detalhe, link, mae = null, desde = null) => {
    if (chaves.has(`${acao}|${link}`) || (mae !== null && chaves.has(`${acao}|mae${mae}`))) return;
    if (acao === 'revisar' && links.has(link)) return; // já aparece com uma ação mais específica
    const item = { projeto: p.id, acao, titulo: titulo.slice(0, 140), detalhe: detalhe.slice(0, 140), link };
    if (desde) item.desde = isoZ(desde);
    suaVez.push(item);
    marcar({ ...item, detalhe: mae !== null ? `Feature #${mae}` : item.detalhe });
    if (mae !== null) maesCobertas.add(mae);
  };

  for (const { mae, estado, finais, refs, esperandoVoce, topicos } of infos) {
    const detalhe = `Feature #${mae.numero}: ${mae.titulo}`;
    if ((estado === 'aguardando-merge' || estado === 'topico-sensivel') && finais.length) juntar('fazer-merge', `Fazer merge do PR final #${finais[0].numero}${estado === 'topico-sensivel' ? ` (tópico sensível${topicos.length ? `: ${topicos.join(', ')}` : ''})` : ''}`, detalhe, finais[0].link, mae.numero, ultimaMarca(p, [mae.numero, finais[0].numero], dono) ?? mae.atualizada);
    if (estado === 'aguardando-plano' && esperandoVoce) juntar('aprovar-plano', `Aprovar o plano da feature #${mae.numero}`, detalhe, mae.link, mae.numero, ultimaMarca(p, [mae.numero], dono) ?? mae.atualizada);
    for (const i of abertas) {
      if (refs.includes(i.numero) && eTarefa(i) && i.etiquetas.includes('agente:bloqueada')) juntar('destravar-tarefa', `Destravar a tarefa #${i.numero}`, `${detalhe} · ${i.titulo}`, i.link, null, i.atualizada);
    }
  }
  // Tarefa bloqueada que nenhuma feature em andamento traz.
  for (const i of abertas) {
    if (eTarefa(i) && i.etiquetas.includes('agente:bloqueada')) juntar('destravar-tarefa', `Destravar a tarefa #${i.numero}`, i.titulo, i.link, null, i.atualizada);
  }
  if (dono) {
    for (const pr of prsAbertos) {
      const seu = pr.autor === dono || (pr.atribuidos ?? []).includes(dono);
      const ultimos = new Map();
      for (const r of [...(p.reviews?.[pr.numero] ?? [])].sort((a, b) => a.quando - b.quando)) {
        if (['APPROVED', 'CHANGES_REQUESTED', 'DISMISSED'].includes(r.estado)) ultimos.set(r.usuario, r.estado);
      }
      if (seu && [...ultimos.values()].includes('CHANGES_REQUESTED')) juntar('responder-revisao', `Responder à revisão do PR #${pr.numero}`, pr.titulo, pr.link, null, pr.criado);
      else if ((pr.revisores ?? []).includes(dono) && !pr.rascunho) juntar('revisar', `Revisar o PR #${pr.numero}`, pr.titulo, pr.link, null, pr.criado);
      else if ((pr.atribuidos ?? []).includes(dono)) juntar('revisar', `PR #${pr.numero} atribuído a você`, pr.titulo, pr.link, null, pr.criado);
    }
    for (const i of abertas) {
      const meu = (i.atribuidos ?? []).includes(dono);
      if (meu && !eMae(i) && !i.etiquetas.includes('agente:bloqueada')) juntar('revisar', `Issue #${i.numero} atribuída a você`, i.titulo, i.link, null, i.atualizada);
      if (meu && eMae(i) && !maesCobertas.has(i.numero)) juntar('revisar', `Feature #${i.numero} atribuída a você`, i.titulo, i.link, null, ultimaMarca(p, [i.numero], dono) ?? i.atualizada);
    }
  }
  for (const r of p.aguardando ?? []) {
    juntar('aprovar-execucao', `Aprovar a execução "${r.nome}"`, `${r.ramo}${r.pr ? ` · PR #${r.pr}` : ''}`, r.link, null, r.criado);
  }
}

const isoZ = (d) => (d ? d.toISOString().replace(/\.\d{3}Z$/, 'Z') : null);

// Quando o dono foi marcado pela última vez como responsável nestas issues e PRs.
function ultimaMarca(p, numeros, dono) {
  const datas = numeros.flatMap((n) => (p.eventos[n] ?? []).filter((e) => e.evento === 'assigned' && e.atribuido === dono).map((e) => e.criado.getTime()));
  return datas.length ? new Date(Math.max(...datas)) : null;
}

// Estado de um PR final pela prova (checks do CI externo); PR em rascunho ainda não é de merge.
// Pronto para o merge, é "topico-sensivel" quando a feature usa o merge automático e os marcadores
// citam algum tópico sensível (ou não se leem).
function estadoDoFinal(p, pr, mae) {
  const chk = p.checks[pr.numero] ?? [];
  if (chk.some((c) => ['failure', 'timed_out', 'cancelled', 'action_required'].includes(c.conclusao))) return 'prova-falhou';
  if (pr.rascunho || chk.some((c) => c.estado !== 'completed')) return 'prova-pendente';
  if (!usaMergeAutomatico(p, pr, mae)) return 'aguardando-merge';
  return topicosDoFinal(p, pr, mae).sensivel ? 'topico-sensivel' : 'aguardando-merge';
}

// `desde`: início do período; uma feature já fechada aparece se o PR final dela foi mesclado
// automaticamente depois disso.
const INATIVO_HORAS = 6;        // agente "ativo" sem atividade há mais que isso aparece como sem atividade recente
const SEM_ATIVIDADE_HORAS = 24; // a mesma régua da vigia de features paradas
const SEM_VEREDITO_HORAS = 6;   // PR de tarefa aberto sem nenhum veredito
const CI_MINIMO_HORAS = 0.5;    // piso para "CI demorado" quando o p90 é curto

// `agora`: instante da leitura, para as idades e os sinais de travamento (sem ele, esses ficam de fora).
export function listasDoProjeto(p, avisos, dono = null, desde = null, agora = null) {
  const issues = new Map(p.issues.map((i) => [i.numero, i]));
  const todasMaes = p.issues.filter(eMae);
  const com = p.comentarios;
  const maes = p.issues.filter((i) => eMae(i) && i.aberta);
  const abertas = p.issues.filter((i) => i.aberta);
  const prsAbertos = p.prs.filter((pr) => pr.aberto);
  const quebrou = [];
  const features = [];
  const suaVez = [];
  const agentes = [];
  const prs = [];
  const infos = []; // por feature: a issue mãe, o estado e os PRs finais abertos
  const incidentes = []; // o que quebrou e já foi resolvido na janela
  const atencao = [];    // sinais de travamento que o painel deduz sozinho
  const horasDesde = (d) => (agora && d ? (agora - d) / 3_600_000 : 0);
  const primeiroMotivo = (numero) => {
    const marcas = (com[numero] ?? []).filter((c) => numeros(RE_MOTIVO, c.corpo).length).map((c) => c.criado.getTime());
    return marcas.length ? new Date(Math.min(...marcas)) : null;
  };
  // Última atividade de uma feature: a issue mãe, as tarefas dela e os PRs ligados.
  const atividadeDa = (mae, refs) => {
    const datas = [mae.atualizada, ...refs.map((n) => issues.get(n)?.atualizada),
      ...p.prs.filter((pr) => fecha(pr).some((n) => refs.includes(n)) || (pr.tipo === 'final' && maeDoFinal(pr, todasMaes) === mae)).map((pr) => pr.atualizado ?? pr.criado)]
      .filter(Boolean).map((d) => d.getTime());
    return datas.length ? new Date(Math.max(...datas)) : null;
  };
  // O PR final da mãe mesclado pelo merge automático (só pelos marcadores), o mais recente.
  const finalAutomatico = (mae) => p.prs.filter((pr) => pr.tipo === 'final' && !pr.aberto && maeDoFinal(pr, todasMaes) === mae && mescladoAutomaticamente(p, pr, mae))
    .sort((a, b) => b.mesclado - a.mesclado)[0] ?? null;

  for (const i of abertas) {
    if (eTarefa(i) && tentativa(i, com)) {
      quebrou.push({ tipo: 'prova-falhou', projeto: p.id, titulo: `Prova da feature falhou: ${i.titulo}`,
        detalhe: `Tarefa de correção #${i.numero}`, tentativa: tentativa(i, com), link: i.link, desde: isoZ(i.criada) });
    }
    if (i.etiquetas.includes('agente:bloqueada')) {
      const m = motivo(i.numero, com);
      if (m === null) avisos.push(`${p.repo}#${i.numero}: bloqueada sem linha 'Motivo:'; fora de 'o que quebrou'.`);
      else quebrou.push({ tipo: 'tarefa-bloqueada', projeto: p.id, titulo: `Tarefa #${i.numero} bloqueada`, detalhe: i.titulo, motivo: m, link: i.link, desde: isoZ(primeiroMotivo(i.numero) ?? i.atualizada) });
    }
  }
  // Incidentes resolvidos na janela: tarefa que bloqueou ou tarefa de correção, já fechada.
  for (const i of p.issues) {
    if (!eTarefa(i) || i.aberta || !i.fechada || !desde || i.fechada < desde) continue;
    const bloqueio = primeiroMotivo(i.numero);
    if (bloqueio && bloqueio < i.fechada) incidentes.push({ tipo: 'tarefa-bloqueada', projeto: p.id, titulo: `Tarefa #${i.numero} bloqueada`, detalhe: i.titulo, link: i.link, inicio: isoZ(bloqueio), fim: isoZ(i.fechada) });
    else if (tentativa(i, com)) incidentes.push({ tipo: 'prova-falhou', projeto: p.id, titulo: `Prova da feature falhou: ${i.titulo}`, detalhe: `Tarefa de correção #${i.numero}`, link: i.link, inicio: isoZ(i.criada), fim: isoZ(i.fechada) });
  }

  for (const mae of maes) {
    const corpoVez = secao(mae.corpo, 'Sua vez');
    if (corpoVez.includes('retomar esta feature')) {
      quebrou.push({ tipo: 'feature-parada', projeto: p.id, titulo: `Feature #${mae.numero} parada`, detalhe: mae.titulo, link: mae.link, desde: isoZ(mae.atualizada) });
    }
    const refs = tarefasDaMae(mae);
    const atividade = atividadeDa(mae, refs);
    const feitas = refs.filter((n) => issues.has(n) && !issues.get(n).aberta).length;
    const finais = prsAbertos.filter((pr) => pr.tipo === 'final' && maeDoFinal(pr, todasMaes) === mae);
    const esperandoVoce = Boolean(corpoVez) && !corpoVez.toLowerCase().includes('nada pendente');
    const tentativas = refs.filter((n) => issues.has(n) && issues.get(n).aberta).map((n) => tentativa(issues.get(n), com)).filter(Boolean);
    const bloqueada = refs.some((n) => issues.has(n) && issues.get(n).etiquetas.includes('agente:bloqueada'));
    let estado;
    let detalhe = null;
    if (tentativas.length) { estado = 'prova-falhou'; detalhe = `Tentativa ${Math.max(...tentativas)} de 2`; }
    else if (bloqueada) estado = 'bloqueada';
    else if (finais.length) {
      const estados = finais.map((fi) => estadoDoFinal(p, fi, mae));
      if (estados.includes('prova-falhou')) { estado = 'prova-falhou'; detalhe = `PR final #${finais[0].numero}`; }
      else if (estados.includes('prova-pendente')) { estado = 'em-andamento'; detalhe = `PR final #${finais[0].numero} em verificação`; }
      else { estado = estados.includes('topico-sensivel') ? 'topico-sensivel' : 'aguardando-merge'; detalhe = `PR final #${finais[0].numero}`; }
    }
    else if (finalAutomatico(mae)) {
      // Entregue: some da lista 7 dias depois do merge, com a mãe aberta ou fechada.
      const final = finalAutomatico(mae);
      estado = desde && final.mesclado < desde ? null : 'mesclado-automaticamente';
      detalhe = `PR final #${final.numero}`;
    }
    else if (!refs.length) estado = esperandoVoce ? 'aguardando-plano' : 'em-andamento';
    else estado = 'em-andamento';
    const f = { projeto: p.id, nome: mae.titulo, issue: mae.numero, link: mae.link, feitas, total: refs.length, estado };
    if (detalhe) f.detalhe = detalhe;
    if (atividade) f.atividade = isoZ(atividade);
    if (estado) features.push(f);
    infos.push({ mae, estado, finais, refs, esperandoVoce, topicos: estado === 'topico-sensivel' ? topicosDoFinal(p, finais[0], mae).topicos : [] });
    if (estado === 'em-andamento' && !esperandoVoce && !corpoVez.includes('retomar esta feature') && horasDesde(atividade) > SEM_ATIVIDADE_HORAS) {
      atencao.push({ tipo: 'sem-atividade', projeto: p.id, titulo: `Feature #${mae.numero} sem atividade`, detalhe: mae.titulo, link: mae.link, desde: isoZ(atividade) });
    }

    for (const linha of corpoVez.split(/\r?\n/)) {
      const texto = semComentarios(linha).trim().replace(/^[-* ]+/, '').trim();
      if (!texto || texto.toLowerCase().includes('nada pendente')) continue;
      const url = /https:\/\/github\.com\/\S+?(?=[)\s]|$)/.exec(texto);
      const desde = ultimaMarca(p, [mae.numero, ...finais.map((f_) => f_.numero)], dono) ?? mae.atualizada;
      suaVez.push({ projeto: p.id, acao: classificarAcao(texto),
        titulo: texto.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').slice(0, 140),
        detalhe: `Feature #${mae.numero}: ${mae.titulo}`.slice(0, 140),
        link: url && url[0].startsWith(`https://github.com/${p.repo}/`) ? url[0] : mae.link, desde: isoZ(desde) });
    }

    const esperandoCi = finais.some((fi) => (p.checks[fi.numero] ?? []).some((c) => c.estado !== 'completed'));
    agentes.push({ projeto: p.id, agente: 'orquestrador', alvo: `feature #${mae.numero}`,
      estado: esperandoCi ? 'esperando-ci' : esperandoVoce ? 'esperando-voce' : 'ativo', atividade: isoZ(atividade) });
  }

  // Features já fechadas cujo PR final foi mesclado automaticamente no período.
  for (const mae of todasMaes) {
    const final = !mae.aberta && desde ? finalAutomatico(mae) : null;
    if (!final || final.mesclado < desde) continue;
    const refs = tarefasDaMae(mae);
    features.push({ projeto: p.id, nome: mae.titulo, issue: mae.numero, link: mae.link,
      feitas: refs.filter((n) => issues.has(n) && !issues.get(n).aberta).length, total: refs.length,
      estado: 'mesclado-automaticamente', detalhe: `PR final #${final.numero}` });
  }

  derivarEspera(p, { dono, abertas, prsAbertos, suaVez, infos });

  for (const i of abertas) {
    if (eTarefa(i) && i.etiquetas.includes('agente:em-andamento')) agentes.push({ projeto: p.id, agente: 'implementador', alvo: `tarefa #${i.numero}`, estado: 'ativo', atividade: isoZ(i.atualizada) });
    if (eTarefa(i) && i.etiquetas.includes('agente:bloqueada')) agentes.push({ projeto: p.id, agente: 'implementador', alvo: `tarefa #${i.numero}`, estado: 'parado', atividade: isoZ(i.atualizada) });
  }

  for (const pr of prsAbertos) {
    const ligadas = fecha(pr).filter((n) => issues.has(n)).map((n) => issues.get(n));
    const etiquetas = new Set(ligadas.flatMap((i) => i.etiquetas));
    let estado;
    if (pr.tipo === 'final') {
      estado = estadoDoFinal(p, pr, maeDoFinal(pr, todasMaes));
    } else {
      estado = etiquetas.has('agente:aguardando-merge') ? 'aprovado' : 'em-revisao';
      if (estado === 'em-revisao') agentes.push({ projeto: p.id, agente: 'revisor', alvo: `PR #${pr.numero}`, estado: 'ativo', atividade: isoZ(pr.atualizado ?? pr.criado) });
      if (estado === 'em-revisao' && !pr.rascunho && !rodadas(pr, com) && horasDesde(pr.criado) > SEM_VEREDITO_HORAS) {
        atencao.push({ tipo: 'revisao-sem-veredito', projeto: p.id, titulo: `PR #${pr.numero} sem veredito`, detalhe: pr.titulo, link: pr.link, desde: isoZ(pr.criado) });
      }
    }
    const bruta = semComentarios(secao(pr.corpo, 'Prova de verificação'));
    const prova = bruta.split(/\r?\n/).filter((l) => l.trim()).map((l) => aparar(l, '- ').trim()).join(' ').replace(/[*`]/g, '');
    const item = { projeto: p.id, numero: pr.numero, titulo: pr.titulo, link: pr.link, tipo: pr.tipo, estado,
      prova: (prova || 'sem prova de verificação').slice(0, 160) };
    const r = rodadas(pr, com);
    if (pr.tipo === 'tarefa' && r) item.rodada = r;
    if (pr.criado) item.aberto = isoZ(pr.criado);
    if (pr.atualizado ?? pr.criado) item.atividade = isoZ(pr.atualizado ?? pr.criado);
    prs.push(item);
  }

  // CI demorado: execução ainda em curso há mais tempo que o p90 das concluídas (com um piso).
  const duracoes = (p.runs ?? []).filter((r) => r.estado === 'completed' && r.atualizado).map((r) => horas(r.criado, r.atualizado));
  const tetoCi = Math.max(percentil(duracoes, 0.9) ?? 0, CI_MINIMO_HORAS);
  for (const r of p.runs ?? []) {
    if (r.estado === 'completed' || !r.criado || horasDesde(r.criado) <= tetoCi) continue;
    atencao.push({ tipo: 'ci-demorado', projeto: p.id, titulo: `CI "${r.nome}" em curso além do normal`, detalhe: `${r.ramo}${r.pr ? ` · PR #${r.pr}` : ''}`, link: r.link, desde: isoZ(r.criado) });
  }

  // Agente "ativo" sem atividade recente não está de fato rodando.
  for (const a of agentes) {
    if (!a.atividade) { delete a.atividade; continue; }
    if (a.estado === 'ativo' && horasDesde(new Date(a.atividade)) > INATIVO_HORAS) a.estado = 'inativo';
  }

  // Batimento: a última execução de cada agente. Num comentário, o horário é o dele; no corpo da issue
  // mãe, que o orquestrador vai editando, o melhor que se tem é a última atualização da mãe (aproximada).
  const conhecidos = agentesDoProjeto(p);
  const batidas = new Map();
  for (const mae of todasMaes) {
    const fontes = [{ corpo: mae.corpo, criado: mae.atualizada ?? null, aproximada: true }, ...(com[mae.numero] ?? [])];
    for (const f of fontes) {
      for (const a of agentesDaExecucao(f.corpo, conhecidos)) {
        const b = batidas.get(a) ?? { agente: a, execucoes: 0, ultima: null, aproximada: false, issue: null };
        b.execucoes += 1;
        if (f.criado && (!b.ultima || f.criado > b.ultima)) { b.ultima = f.criado; b.aproximada = Boolean(f.aproximada); b.issue = mae.numero; }
        batidas.set(a, b);
      }
    }
  }
  const batimentos = conhecidos.filter((a) => batidas.has(a)).map((a) => {
    const { aproximada, issue, ...b } = batidas.get(a);
    const item = { ...b, ultima: isoZ(b.ultima) };
    if (aproximada) item.aproximada = true;
    if (issue) item.issue = issue;
    return item;
  });

  const contagem = { pronto: 'agente:pronto', emAndamento: 'agente:em-andamento', revisao: 'agente:revisao',
    aguardandoMerge: 'agente:aguardando-merge', bloqueada: 'agente:bloqueada' };
  const linha = { projeto: p.id };
  const paradaHa = {};
  for (const [k, v] of Object.entries(contagem)) {
    const doEstado = abertas.filter((i) => i.etiquetas.includes(v));
    linha[k] = doEstado.length;
    if (agora && doEstado.length) paradaHa[k] = arredondar(Math.max(...doEstado.map((i) => horasDesde(i.atualizada))), 1);
  }
  if (Object.keys(paradaHa).length) linha.paradaHa = paradaHa;
  return { quebrou, features, suaVez, agentes, prs, issues: [linha], incidentes, atencao, batimentos };
}

// ---------- Documento ----------

const dia = (d) => d.toISOString().slice(0, 10);

// Métricas do que está esperando por você agora: contagem e item mais antigo.
function metricasDaFila(suaVez, agora) {
  const porAcao = {};
  for (const v of suaVez) porAcao[v.acao] = (porAcao[v.acao] ?? 0) + 1;
  const idades = suaVez.filter((v) => v.desde).map((v) => (agora - new Date(v.desde)) / 3_600_000);
  return [
    metrica('fila-sua-vez', suaVez.length, 'itens esperando por você agora',
      Object.entries(porAcao).sort(([a], [b]) => (a < b ? -1 : 1)).map(([k, v]) => ({ rotulo: k, valor: v }))),
    metrica('item-mais-antigo', idades.length ? arredondar(Math.max(...idades), 2) : null, 'há quanto tempo o item mais antigo espera'),
  ];
}

// Janelas móveis de 7 x 24 h terminando em `fim` (um Date): a atual, a anterior e os 7 dias da série.
// Assim a janela atual nunca tem menos horas do que a anterior, a qualquer hora do dia.
// Devolve { doc, avisos }.
// `dias`: tamanho da janela (7 ou 30).
export function montar(projetos, notasVault, fim, geradoEm, dono, { dias = DIAS_PERIODO } = {}) {
  const avisos = [];
  const donoMin = dono ? dono.toLowerCase() : dono;
  const fimInstante = new Date(fim.getTime());
  const inicio = new Date(fimInstante.getTime() - dias * DIA_MS + 1);
  const anteriorInicio = new Date(inicio.getTime() - dias * DIA_MS);
  const anteriorFim = new Date(inicio.getTime() - 1);
  const listas = Object.fromEntries(projetos.map((p) => [p.id, listasDoProjeto(p, avisos, donoMin, inicio, geradoEm)]));
  const escopo = (ps, lista, geral) => {
    const metricas = calcularComTendencia(ps, notasVault, inicio, fimInstante, donoMin, geral, dias);
    metricas.dependencia.push(...metricasDaFila(lista.suaVez, geradoEm));
    return { ...lista, metricas };
  };
  const escopos = {};
  const geral = { quebrou: [], features: [], suaVez: [], agentes: [], prs: [], issues: [], incidentes: [], atencao: [] };
  const batidas = new Map();
  for (const p of projetos) {
    escopos[p.id] = escopo([p], listas[p.id], false);
    // Previsão de entrega: tarefas que faltam vezes o ciclo de tarefa do projeto (uma por vez; p50 e p90).
    const ciclo = escopos[p.id].metricas.vazao.find((m) => m.id === 'ciclo-tarefa');
    for (const f of listas[p.id].features) {
      const faltam = f.total - f.feitas;
      if (faltam > 0 && f.estado !== 'mesclado-automaticamente' && typeof ciclo?.valor === 'number') {
        f.previsao = { p50: arredondar(faltam * ciclo.valor, 1), p90: arredondar(faltam * (ciclo.p90 ?? ciclo.valor), 1) };
      }
    }
    for (const k of Object.keys(geral)) geral[k].push(...listas[p.id][k]);
    for (const b of listas[p.id].batimentos) {
      const g = batidas.get(b.agente) ?? { agente: b.agente, execucoes: 0, ultima: null };
      g.execucoes += b.execucoes;
      if (b.ultima && (!g.ultima || b.ultima > g.ultima)) {
        g.ultima = b.ultima;
        if (b.aproximada) g.aproximada = true; else delete g.aproximada;
        g.issue = b.issue;
        g.projeto = p.id;
      }
      batidas.set(b.agente, g);
    }
  }
  const proprios = [...batidas.keys()].filter((a) => !AGENTES.includes(a)).sort();
  geral.batimentos = [...AGENTES, ...proprios].filter((a) => batidas.has(a)).map((a) => batidas.get(a));
  escopos.geral = escopo(projetos, geral, true);
  return {
    doc: {
      esquema: ESQUEMA,
      geradoEm: geradoEm.toISOString().replace(/\.\d{3}Z$/, 'Z'),
      periodo: { inicio: dia(inicio), fim: dia(fimInstante), dias, anterior: { inicio: dia(anteriorInicio), fim: dia(anteriorFim) } },
      projetos: projetos.map((p) => {
        const versao = p.cfg?.['versao-agent-core'];
        return versao && versao !== '?' ? { id: p.id, nome: p.id, versao } : { id: p.id, nome: p.id };
      }),
      escopos,
    },
    avisos,
  };
}
