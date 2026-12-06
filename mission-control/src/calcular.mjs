// Cálculo das métricas e das listas do Mission Control, a partir do que o
// coletar.mjs leu do GitHub. Sem DOM, sem rede e sem armazenamento.
// Tudo sai de etiquetas, PRs, issues e dos marcadores fixos do contrato
// ("Rodada N de 3", "Tentativa N de 2", "Motivo:", "Execução: <agente>").
// Gera o documento no formato de mission-control/ESQUEMA.md (esquema 2).
// Fonte das regras: docs/CONTRATO.md ("Métricas do workflow").

export const ESQUEMA = 2;
export const DIAS_PERIODO = 7;
export const MARGEM_DIAS = 30; // quanto antes do período ainda se lê para achar rodadas, tentativas e criações

const AGENTES = ['orquestrador', 'revisor-de-plano', 'implementador', 'revisor', 'juridico', 'seguranca',
  'bibliotecario-de-consulta', 'bibliotecario-de-registro', 'mantenedor-diario'];

const RE_RODADA = /Rodada\s+(\d+)\s+de\s+3/g;
const RE_TENTATIVA = /Tentativa\s+(\d+)\s+de\s+2/g;
const RE_MOTIVO = /^\W*Motivo:\W*(\d)/gm;
const RE_EXECUCAO = /^\W*Execução:\s*`?([a-z-]+)/gm;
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
function execucoes(mae, comentarios) {
  const textos = [mae.corpo, ...(comentarios[mae.numero] ?? []).map((c) => c.corpo)];
  return textos.flatMap((t) => grupos1(RE_EXECUCAO, t)).filter((a) => AGENTES.includes(a));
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
// alto risco aguardando o dono, nunca "mesclado automaticamente". Um comentário só conta com
// `editado === false` (sem a informação, conta como editado).

const ORDEM_NIVEL = { baixo: 0, 'médio': 1, alto: 2 };
const nfc = (t) => String(t ?? '').normalize('NFC');
const primeiraLinha = (t) => nfc(t).split(/\r?\n/).map((l) => l.trim()).find(Boolean) ?? '';
const valoresDe = (t, campo) => Array.from(nfc(t).matchAll(new RegExp(`^[ \\t]*${escapar(campo)}:(.*)$`, 'gm')), (m) => m[1].trim());
const umValor = (t, campo) => { const v = valoresDe(t, campo); return v.length === 1 ? v[0] : null; };
const maisAlto = (a, b) => (ORDEM_NIVEL[a] >= ORDEM_NIVEL[b] ? a : b);
const intacto = (c) => c.editado === false;
const RE_REGISTRO = /registro\s*do\s*plano/i; // também mal escrito ("**Registro do plano**")
const RE_CLASSIFICACAO = /classifica[cç][aã]o\s*de\s*risco/i; // idem ("**Classificação de risco:** baixo")
const RE_NIVEL = /(?<![\p{L}\p{N}_])(baixo|médio|alto)(?![\p{L}\p{N}_])/gu;

// Nível de um valor de "Risco:" ou "Classificação de risco:": começa com o nível; outro nível citado
// depois também vale (o mais alto). Ilegível: null.
function nivelDoValor(valor) {
  const v = nfc(valor).trim().toLowerCase();
  const achados = Array.from(v.matchAll(RE_NIVEL), (m) => m[1]);
  if (!achados.length || !v.startsWith(achados[0])) return null;
  return achados.reduce(maisAlto);
}

const CABECAS_VEREDITO = ['Revisão do PR final', 'Jurídico — Revisão do PR final', 'Segurança — Revisão do PR final'];

// Nível de risco do PR final aberto, para o painel: o mais restritivo entre a última classificação
// do orquestrador (no commit atual), o plano (linha "Risco:" da issue mãe e os registros do plano)
// e os vereditos do PR final. Quem decide o merge é o gate, em código; isto só mostra.
export function nivelDoFinal(p, pr, mae) {
  if (!mae) return 'alto';
  const sha = String(pr.sha ?? '').toLowerCase();
  let nivel = 'baixo';
  const subir = (n) => { nivel = maisAlto(nivel, n ?? 'alto'); };
  const doPr = [...(p.comentarios[pr.numero] ?? [])].sort((a, b) => a.criado - b.criado);

  // Classificação de risco: a última; editada, ilegível ou de outro commit = alto.
  const classificacoes = doPr.filter((c) => primeiraLinha(c.corpo).startsWith('Classificação de risco:'));
  const ultima = classificacoes[classificacoes.length - 1];
  if (!ultima || classificacoes.some((c) => !intacto(c))) subir('alto');
  else {
    const commit = umValor(ultima.corpo, 'Commit');
    subir(commit && commit.toLowerCase() === sha ? nivelDoValor(primeiraLinha(ultima.corpo).slice('Classificação de risco:'.length)) : 'alto');
  }

  // Plano: a linha "Risco:" do corpo da issue mãe e cada "Registro do plano" (sem registro = alto).
  const doCorpo = valoresDe(mae.corpo, 'Risco');
  if (!doCorpo.length) subir('alto');
  for (const v of doCorpo) subir(nivelDoValor(v));
  const registros = (p.comentarios[mae.numero] ?? []).filter((c) => RE_REGISTRO.test(nfc(c.corpo).replace(/[*_`#>~]/g, '')));
  if (!registros.length) subir('alto');
  for (const r of registros) {
    const risco = umValor(r.corpo, 'Risco');
    const ok = intacto(r) && primeiraLinha(r.corpo) === 'Registro do plano' && risco !== null
      && aparar(umValor(r.corpo, 'Branch da feature') ?? '', '`').trim() === pr.ramo && umValor(r.corpo, 'Jurídico') !== null;
    subir(ok ? nivelDoValor(risco) : 'alto');
  }

  // Vereditos do PR final: no commit atual, o Risco: conta e um Veredito: que não seja APROVADO deixa
  // para o dono; editado ou ilegível, de qualquer commit, conta como alto. DONO DECIDE do jurídico também.
  for (const c of doPr) {
    const cabeca = primeiraLinha(c.corpo);
    if (cabeca.startsWith('Jurídico') && nfc(c.corpo).includes('DONO DECIDE')) subir('alto');
    if (!CABECAS_VEREDITO.includes(cabeca)) continue;
    const commit = umValor(c.corpo, 'Commit');
    const risco = nivelDoValor(umValor(c.corpo, 'Risco') ?? '');
    const veredito = umValor(c.corpo, 'Veredito');
    if (!intacto(c) || !commit || !risco || !veredito) { subir('alto'); continue; }
    if (commit.toLowerCase() !== sha) continue;
    subir(risco);
    if (veredito !== 'APROVADO') subir('alto');
  }
  return nivel;
}

// A feature usa o merge automático quando o PR final ou a issue mãe têm ao menos um marcador dele: uma
// classificação de risco, um registro do plano ou uma linha "Merge automático:", legível ou não, editado
// ou não. Sem nenhum, o PR final mostra o estado de sempre, sem o selo de alto risco; com um só, vale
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

function metrica(id, valor, nota = null, detalhe = undefined, p90 = undefined) {
  const m = { id, valor };
  if (nota) m.nota = nota;
  if (detalhe !== undefined) m.detalhe = detalhe;
  if (p90 !== undefined && p90 !== null) m.p90 = p90;
  return m;
}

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

  for (const p of projetos) {
    const issues = new Map(p.issues.map((i) => [i.numero, i]));
    const maes = p.issues.filter(eMae);
    const com = p.comentarios;
    const comCorrecao = (mae) => tarefasDaMae(mae).some((n) => issues.has(n) && tentativa(issues.get(n), com));
    for (const pr of p.prs) {
      if (pr.tipo === 'tarefa' && noPeriodo(pr.mesclado)) {
        tarefasMescladas.push(pr);
        const r = rodadas(pr, com);
        if (r) rodadasPrs.push(r);
        if (r > 1) {
          const primeiro = (com[pr.numero] ?? []).filter((c) => numeros(RE_RODADA, c.corpo).length).map((c) => c.criado.getTime());
          if (primeiro.length) temposRetrabalho.push(horas(Math.min(...primeiro), pr.mesclado));
        }
        const n = contarNaoVerificados(pr.corpo);
        if (n !== null) naoVerificados.push(n);
        for (const numero of fecha(pr)) {
          const i = issues.get(numero);
          if (!i) continue;
          ciclosTarefa.push(horas(i.criada, pr.mesclado));
        }
      }
      if (pr.tipo === 'final' && noPeriodo(pr.mesclado)) {
        finaisMesclados.push(pr);
        const mae = maeDoFinal(pr, maes);
        if (mae) {
          ciclosFeature.push(horas(mae.criada, pr.mesclado));
          entregues += 1;
          if (comCorrecao(mae)) entreguesComFalha += 1;
        }
        const pedidos = (p.eventos[pr.numero] ?? [])
          .filter((e) => e.evento === 'assigned' && e.atribuido === dono && e.criado <= pr.mesclado)
          .map((e) => e.criado.getTime());
        const espera = pedidos.length ? horas(Math.max(...pedidos), pr.mesclado) : null;
        if (espera !== null) esperas.push(espera);
        if (mae) paresEspera.push([espera ?? 0, horas(mae.criada, pr.mesclado)]); // sem marcação, a espera é 0
      }
    }
    for (const i of p.issues) {
      if (!eTarefa(i)) continue;
      if (!i.aberta && noPeriodo(i.fechada)) {
        const marcas = (com[i.numero] ?? []).filter((c) => numeros(RE_MOTIVO, c.corpo).length).map((c) => c.criado.getTime());
        if (marcas.length) recuperacoes.push(horas(Math.min(...marcas), i.fechada));
      }
      if (!(i.aberta || noPeriodo(i.criada) || noPeriodo(i.fechada))) continue;
      subAtivas += 1;
      const m = motivo(i.numero, com);
      if (i.aberta && (m || i.etiquetas.includes('agente:bloqueada'))) {
        bloqueadas += 1;
        if (m) porMotivo[m] = (porMotivo[m] ?? 0) + 1;
      }
      if (tentativa(i, com) && noPeriodo(i.criada)) falhas += 1;
    }
    for (const mae of maes) {
      ajustes += (com[mae.numero] ?? []).filter((c) => noPeriodo(c.criado) && c.corpo.includes('AJUSTES NECESSÁRIOS')).length;
      const ativa = mae.aberta || noPeriodo(mae.fechada) || noPeriodo(mae.criada);
      if (!ativa) continue;
      featuresAtivas += 1;
      const refs = tarefasDaMae(mae);
      const maisDeUmaRodada = p.prs.some((pr) => pr.tipo === 'tarefa' && fecha(pr).some((n) => refs.includes(n)) && rodadas(pr, com) > 1);
      if (comCorrecao(mae) || maisDeUmaRodada) featuresComRetrabalho += 1;
      if (mae.aberta && secao(mae.corpo, 'Sua vez').includes('retomar esta feature')) paradas += 1;
      const ex = execucoes(mae, com);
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
      if (CONCLUSOES_FALHA.includes(r.conclusao)) falhasCi.push([p.id, `${p.id}#${r.pr ?? p.prs.find((x) => x.sha === r.sha)?.numero ?? (r.ramo || r.sha)}`]);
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

  return {
    vazao: [
      metrica('prs-tarefa-por-dia', arredondar(tarefasMescladas.length / dias, 1), 'PRs de tarefa mesclados por dia'),
      metrica('features-por-semana', finaisMesclados.length, 'PRs finais mesclados: a frequência de entrega'),
      metrica('ciclo-tarefa', percentil(ciclosTarefa, 0.5), 'mediana, da criação da sub-issue ao merge na branch da feature', undefined, percentil(ciclosTarefa, 0.9)),
      metrica('ciclo-feature', percentil(ciclosFeature, 0.5), 'mediana (lead time), da criação da issue mãe ao merge na principal', undefined, percentil(ciclosFeature, 0.9)),
    ],
    dependencia: [
      metrica('autonomia', fracao(chamadas.filter((c) => c <= TOQUES_PREVISTOS).length, chamadas.length),
        `features sem intervenção além de aprovar o plano e fazer o merge (${chamadas.length} ativas)`),
      metrica('intervencoes-nao-previstas', media(chamadas.map((c) => Math.max(0, c - TOQUES_PREVISTOS))), 'chamadas além dos 2 toques previstos, por feature'),
      metrica('parcela-espera-dono', sobreCiclo ? Math.min(1, arredondar(soma(paresEspera.map(([e]) => e)) / sobreCiclo, 2)) : null,
        'parcela do lead time gasta esperando por você'),
      metrica('espera-pelo-dono', percentil(esperas, 0.5), 'mediana, da marcação como responsável ao merge do PR final', undefined, percentil(esperas, 0.9)),
      metrica('chamadas-por-feature', media(chamadas), 'vezes em que você foi marcado como responsável, por feature'),
    ],
    retrabalho: [
      metrica('rodadas-por-pr', media(rodadasPrs), `${rodadasPrs.length} PRs de tarefa com veredito`),
      metrica('aprovados-de-primeira', fracao(rodadasPrs.filter((r) => r === 1).length, rodadasPrs.length), 'PRs de tarefa aprovados na rodada 1'),
      metrica('tempo-em-retrabalho', percentil(temposRetrabalho, 0.5), 'mediana, do primeiro veredito ao merge, só PRs com mais de 1 rodada', undefined, percentil(temposRetrabalho, 0.9)),
      metrica('taxa-de-correcao', fracao(falhas, subAtivas), `${falhas} tarefas de correção em ${subAtivas} tarefas`),
      metrica('features-com-retrabalho', fracao(featuresComRetrabalho, featuresAtivas), `${featuresComRetrabalho} de ${featuresAtivas} features, por correção ou mais de 1 rodada`),
      metrica('ajustes-revisor-de-plano', ajustes, 'vereditos AJUSTES NECESSÁRIOS'),
      metrica('reexecucoes-de-ci', reexecucoesCi, 'execuções de CI em PRs que precisaram de nova tentativa'),
      metrica('nao-verificados-por-pr', media(naoVerificados), 'itens declarados como não verificados, por PR de tarefa'),
    ],
    confiabilidade: [
      metrica('taxa-falha-de-mudanca', fracao(entreguesComFalha, entregues), `${entreguesComFalha} de ${entregues} features entregues precisaram de tarefa de correção`),
      metrica('tempo-de-recuperacao', percentil(recuperacoes, 0.5), 'mediana, do bloqueio ou falha ao fechamento da tarefa', undefined, percentil(recuperacoes, 0.9)),
      metrica('tarefas-bloqueadas', fracao(bloqueadas, subAtivas), `${bloqueadas} de ${subAtivas} tarefas`,
        ordenado(porMotivo).map(([k, v]) => ({ rotulo: String(k), valor: v }))),
      metrica('execucoes-ci-com-falha', falhasCi.length, 'execuções de CI em PRs que falharam',
        ordenado(falhasPorProjeto).map(([k, v]) => ({ rotulo: k, valor: v }))),
      metrica('taxa-falha-ci', fracao(falhasCi.length, execucoesCi), `${falhasCi.length} de ${execucoesCi} execuções concluídas (Actions e CI externo)`),
      metrica('prs-com-falha-de-ci', prsComFalha, 'PRs com ao menos uma execução de CI que falhou'),
      metrica('ci-externo-por-feature', temCi ? media(ciExt) : null, temCi ? 'checks do CI externo no PR final' : 'nenhum projeto declara CI externo'),
    ],
    saude: [
      metrica('features-paradas', paradas, 'marcadas pela vigia'),
      metrica('execucoes-por-feature', media(execFeature), 'linhas Execução: na issue mãe'),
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
export function calcularComTendencia(projetos, notasVault, inicio, fim, dono, geral = false) {
  const atual = calcularMetricas(projetos, notasVault, inicio, fim, dono, geral);
  const anterior = calcularMetricas(projetos, notasVault, new Date(inicio.getTime() - DIAS_PERIODO * DIA_MS), new Date(inicio.getTime() - 1), dono, geral);
  const diarias = Array.from({ length: DIAS_PERIODO }, (_, k) => {
    const ini = new Date(inicio.getTime() + k * DIA_MS);
    return calcularMetricas(projetos, notasVault, ini, new Date(ini.getTime() + DIA_MS - 1), dono, geral);
  });
  for (const [grupo, lista] of Object.entries(atual)) {
    for (const m of lista) {
      if (SEM_TENDENCIA.has(m.id)) continue;
      const em = (g) => g[grupo].find((x) => x.id === m.id);
      m.anterior = em(anterior)?.valor ?? null;
      m.serie = diarias.map((d) => em(d)?.valor ?? null);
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

  for (const { mae, estado, finais, refs, esperandoVoce } of infos) {
    const detalhe = `Feature #${mae.numero}: ${mae.titulo}`;
    if ((estado === 'aguardando-merge' || estado === 'alto-risco') && finais.length) juntar('fazer-merge', `Fazer merge do PR final #${finais[0].numero}${estado === 'alto-risco' ? ' (alto risco)' : ''}`, detalhe, finais[0].link, mae.numero, ultimaMarca(p, [mae.numero, finais[0].numero], dono) ?? mae.atualizada);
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
// Pronto para o merge, é "alto-risco" quando a feature usa o merge automático e o nível pelos
// marcadores é alto (ou não se lê).
function estadoDoFinal(p, pr, mae) {
  const chk = p.checks[pr.numero] ?? [];
  if (chk.some((c) => ['failure', 'timed_out', 'cancelled', 'action_required'].includes(c.conclusao))) return 'prova-falhou';
  if (pr.rascunho || chk.some((c) => c.estado !== 'completed')) return 'prova-pendente';
  if (!usaMergeAutomatico(p, pr, mae)) return 'aguardando-merge';
  return nivelDoFinal(p, pr, mae) === 'alto' ? 'alto-risco' : 'aguardando-merge';
}

// `desde`: início do período; uma feature já fechada aparece se o PR final dela foi mesclado
// automaticamente depois disso.
export function listasDoProjeto(p, avisos, dono = null, desde = null) {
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
  // O PR final da mãe mesclado pelo merge automático (só pelos marcadores), o mais recente.
  const finalAutomatico = (mae) => p.prs.filter((pr) => pr.tipo === 'final' && !pr.aberto && maeDoFinal(pr, todasMaes) === mae && mescladoAutomaticamente(p, pr, mae))
    .sort((a, b) => b.mesclado - a.mesclado)[0] ?? null;

  for (const i of abertas) {
    if (eTarefa(i) && tentativa(i, com)) {
      quebrou.push({ tipo: 'prova-falhou', projeto: p.id, titulo: `Prova da feature falhou: ${i.titulo}`,
        detalhe: `Tarefa de correção #${i.numero}`, tentativa: tentativa(i, com), link: i.link });
    }
    if (i.etiquetas.includes('agente:bloqueada')) {
      const m = motivo(i.numero, com);
      if (m === null) avisos.push(`${p.repo}#${i.numero}: bloqueada sem linha 'Motivo:'; fora de 'o que quebrou'.`);
      else quebrou.push({ tipo: 'tarefa-bloqueada', projeto: p.id, titulo: `Tarefa #${i.numero} bloqueada`, detalhe: i.titulo, motivo: m, link: i.link });
    }
  }

  for (const mae of maes) {
    const corpoVez = secao(mae.corpo, 'Sua vez');
    if (corpoVez.includes('retomar esta feature')) {
      quebrou.push({ tipo: 'feature-parada', projeto: p.id, titulo: `Feature #${mae.numero} parada`, detalhe: mae.titulo, link: mae.link });
    }
    const refs = tarefasDaMae(mae);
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
      else { estado = estados.includes('alto-risco') ? 'alto-risco' : 'aguardando-merge'; detalhe = `PR final #${finais[0].numero}`; }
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
    if (estado) features.push(f);
    infos.push({ mae, estado, finais, refs, esperandoVoce });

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
      estado: esperandoCi ? 'esperando-ci' : esperandoVoce ? 'esperando-voce' : 'ativo' });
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
    if (eTarefa(i) && i.etiquetas.includes('agente:em-andamento')) agentes.push({ projeto: p.id, agente: 'implementador', alvo: `tarefa #${i.numero}`, estado: 'ativo' });
    if (eTarefa(i) && i.etiquetas.includes('agente:bloqueada')) agentes.push({ projeto: p.id, agente: 'implementador', alvo: `tarefa #${i.numero}`, estado: 'parado' });
  }

  for (const pr of prsAbertos) {
    const ligadas = fecha(pr).filter((n) => issues.has(n)).map((n) => issues.get(n));
    const etiquetas = new Set(ligadas.flatMap((i) => i.etiquetas));
    let estado;
    if (pr.tipo === 'final') {
      estado = estadoDoFinal(p, pr, maeDoFinal(pr, todasMaes));
    } else {
      estado = etiquetas.has('agente:aguardando-merge') ? 'aprovado' : 'em-revisao';
      if (estado === 'em-revisao') agentes.push({ projeto: p.id, agente: 'revisor', alvo: `PR #${pr.numero}`, estado: 'ativo' });
    }
    const bruta = semComentarios(secao(pr.corpo, 'Prova de verificação'));
    const prova = bruta.split(/\r?\n/).filter((l) => l.trim()).map((l) => aparar(l, '- ').trim()).join(' ').replace(/[*`]/g, '');
    const item = { projeto: p.id, numero: pr.numero, titulo: pr.titulo, link: pr.link, tipo: pr.tipo, estado,
      prova: (prova || 'sem prova de verificação').slice(0, 160) };
    const r = rodadas(pr, com);
    if (pr.tipo === 'tarefa' && r) item.rodada = r;
    prs.push(item);
  }

  const contagem = { pronto: 'agente:pronto', emAndamento: 'agente:em-andamento', revisao: 'agente:revisao',
    aguardandoMerge: 'agente:aguardando-merge', bloqueada: 'agente:bloqueada' };
  const linha = { projeto: p.id };
  for (const [k, v] of Object.entries(contagem)) linha[k] = abertas.filter((i) => i.etiquetas.includes(v)).length;
  return { quebrou, features, suaVez, agentes, prs, issues: [linha] };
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
export function montar(projetos, notasVault, fim, geradoEm, dono) {
  const avisos = [];
  const donoMin = dono ? dono.toLowerCase() : dono;
  const fimInstante = new Date(fim.getTime());
  const inicio = new Date(fimInstante.getTime() - DIAS_PERIODO * DIA_MS + 1);
  const anteriorInicio = new Date(inicio.getTime() - DIAS_PERIODO * DIA_MS);
  const anteriorFim = new Date(inicio.getTime() - 1);
  const listas = Object.fromEntries(projetos.map((p) => [p.id, listasDoProjeto(p, avisos, donoMin, inicio)]));
  const escopo = (ps, lista, geral) => {
    const metricas = calcularComTendencia(ps, notasVault, inicio, fimInstante, donoMin, geral);
    metricas.dependencia.push(...metricasDaFila(lista.suaVez, geradoEm));
    return { ...lista, metricas };
  };
  const escopos = {};
  const geral = { quebrou: [], features: [], suaVez: [], agentes: [], prs: [], issues: [] };
  for (const p of projetos) {
    escopos[p.id] = escopo([p], listas[p.id], false);
    for (const k of Object.keys(geral)) geral[k].push(...listas[p.id][k]);
  }
  escopos.geral = escopo(projetos, geral, true);
  return {
    doc: {
      esquema: ESQUEMA,
      geradoEm: geradoEm.toISOString().replace(/\.\d{3}Z$/, 'Z'),
      periodo: { inicio: dia(inicio), fim: dia(fimInstante), anterior: { inicio: dia(anteriorInicio), fim: dia(anteriorFim) } },
      projetos: projetos.map((p) => ({ id: p.id, nome: p.id })),
      escopos,
    },
    avisos,
  };
}
