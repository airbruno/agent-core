// Cálculo das métricas e das listas do Mission Control, a partir do que o
// coletar.mjs leu do GitHub. Sem DOM, sem rede e sem armazenamento.
// Tudo sai de etiquetas, PRs, issues e dos marcadores fixos do contrato
// ("Rodada N de 3", "Tentativa N de 2", "Motivo:", "Execução: <agente>").
// Gera o documento no formato de mission-control/ESQUEMA.md (esquema 1).
// Fonte das regras: docs/CONTRATO.md ("Métricas do workflow").

export const ESQUEMA = 1;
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

export function maeDoFinal(pr, maes) {
  const refs = new Set([...fecha(pr), ...numeros(/#(\d+)/g, `${pr.titulo}\n${pr.corpo}`)]);
  return maes.find((m) => refs.has(m.numero)) ?? null;
}

// ---------- Métricas ----------

function metrica(id, valor, nota = null, detalhe = undefined) {
  const m = { id, valor };
  if (nota) m.nota = nota;
  if (detalhe !== undefined) m.detalhe = detalhe;
  return m;
}

export function calcularMetricas(projetos, notasVault, inicio, fim, dono) {
  const noPeriodo = (d) => d !== null && d !== undefined && inicio <= d && d <= fim;
  const tarefasMescladas = [];
  const finaisMesclados = [];
  const ciclosTarefa = [];
  const ciclosFeature = [];
  const rodadasPrs = [];
  const naoVerificados = [];
  const esperas = [];
  const chamadas = [];
  const ciExt = [];
  const execFeature = [];
  const execProjeto = [];
  const falhasCi = [];       // [projeto, chave do PR] de cada execução com falha
  let execucoesCi = 0;       // execuções concluídas (sucesso ou falha)
  let falhas = 0;
  let tentativasFechadas = 0;
  let subAtivas = 0;
  let bloqueadas = 0;
  let ajustes = 0;
  let paradas = 0;
  let temCi = false;
  const porMotivo = {};

  for (const p of projetos) {
    const issues = new Map(p.issues.map((i) => [i.numero, i]));
    const maes = p.issues.filter(eMae);
    const com = p.comentarios;
    for (const pr of p.prs) {
      if (pr.tipo === 'tarefa' && noPeriodo(pr.mesclado)) {
        tarefasMescladas.push(pr);
        const r = rodadas(pr, com);
        if (r) rodadasPrs.push(r);
        const n = contarNaoVerificados(pr.corpo);
        if (n !== null) naoVerificados.push(n);
        for (const numero of fecha(pr)) {
          const i = issues.get(numero);
          if (!i) continue;
          ciclosTarefa.push(horas(i.criada, pr.mesclado));
          if (tentativa(i, com)) tentativasFechadas += 1;
        }
      }
      if (pr.tipo === 'final' && noPeriodo(pr.mesclado)) {
        finaisMesclados.push(pr);
        const mae = maeDoFinal(pr, maes);
        if (mae) ciclosFeature.push(horas(mae.criada, pr.mesclado));
        const pedidos = (p.eventos[pr.numero] ?? [])
          .filter((e) => e.evento === 'assigned' && e.atribuido === dono && e.criado <= pr.mesclado)
          .map((e) => e.criado.getTime());
        if (pedidos.length) esperas.push(horas(new Date(Math.max(...pedidos)), pr.mesclado));
      }
    }
    for (const i of p.issues) {
      if (!eTarefa(i) || !(i.aberta || noPeriodo(i.criada) || noPeriodo(i.fechada))) continue;
      subAtivas += 1;
      const m = motivo(i.numero, com);
      if (m || i.etiquetas.includes('agente:bloqueada')) {
        bloqueadas += 1;
        if (m) porMotivo[m] = (porMotivo[m] ?? 0) + 1;
      }
      if (tentativa(i, com) && noPeriodo(i.criada)) falhas += 1;
    }
    for (const mae of maes) {
      const ativa = mae.aberta || noPeriodo(mae.fechada) || noPeriodo(mae.criada);
      if (!ativa) continue;
      ajustes += (com[mae.numero] ?? []).filter((c) => noPeriodo(c.criado) && c.corpo.includes('AJUSTES NECESSÁRIOS')).length;
      if (mae.aberta && secao(mae.corpo, 'Sua vez').includes('retomar esta feature')) paradas += 1;
      const ex = execucoes(mae, com);
      execFeature.push(ex.length);
      execProjeto.push([p.id, ex.length]);
      const finaisDaMae = p.prs.filter((pr) => pr.tipo === 'final' && maeDoFinal(pr, [mae]));
      chamadas.push(soma([mae.numero, ...finaisDaMae.map((f) => f.numero)]
        .map((n) => (p.eventos[n] ?? []).filter((e) => e.evento === 'assigned' && e.atribuido === dono).length)));
    }
    for (const r of p.runs ?? []) {
      if (!noPeriodo(r.criado) || !CONCLUSOES_CI.includes(r.conclusao)) continue;
      execucoesCi += 1;
      if (CONCLUSOES_FALHA.includes(r.conclusao)) falhasCi.push([p.id, `${p.id}#${r.pr ?? r.sha}`]);
    }
    if (p.cfg['ci-externo']) {
      temCi = true;
      // Checks do CI externo no PR final: o estado atual de cada um conta como uma execução.
      for (const pr of p.prs) {
        if (pr.tipo !== 'final' || !(pr.aberto || noPeriodo(pr.mesclado))) continue;
        for (const c of p.checks[pr.numero] ?? []) {
          if (c.app === 'github-actions' || !CONCLUSOES_CI.includes(c.conclusao)) continue;
          execucoesCi += 1;
          if (CONCLUSOES_FALHA.includes(c.conclusao)) falhasCi.push([p.id, `${p.id}#${pr.numero}`]);
        }
      }
      for (const pr of p.prs) {
        if (pr.tipo === 'final' && (pr.aberto || noPeriodo(pr.mesclado))) {
          ciExt.push((p.checks[pr.numero] ?? []).filter((c) => c.app !== 'github-actions').length);
        }
      }
    }
  }

  const idsProjetos = new Set(projetos.map((p) => p.id));
  const notas = notasVault.filter((n) => noPeriodo(n.mesclado) && (projetos.length > 1 || idsProjetos.has(n.arquivo.split('/')[0])));
  const porProjeto = {};
  for (const [id, n] of execProjeto) porProjeto[id] = (porProjeto[id] ?? 0) + n;
  const falhasPorProjeto = {};
  for (const [id] of falhasCi) falhasPorProjeto[id] = (falhasPorProjeto[id] ?? 0) + 1;
  const prsComFalha = new Set(falhasCi.map(([, chave]) => chave)).size;
  const ordenado = (obj) => Object.entries(obj).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));

  return {
    vazao: [
      metrica('prs-tarefa-por-dia', arredondar(tarefasMescladas.length / DIAS_PERIODO, 1), 'média dos 7 dias'),
      metrica('features-por-semana', finaisMesclados.length, 'PRs finais mesclados na semana'),
      metrica('ciclo-tarefa', media(ciclosTarefa, 2), 'da criação da sub-issue ao merge na branch da feature'),
      metrica('ciclo-feature', media(ciclosFeature, 2), 'da criação da issue mãe ao merge na principal'),
    ],
    qualidade: [
      metrica('rodadas-por-pr', media(rodadasPrs), `${rodadasPrs.length} PRs de tarefa com veredito`),
      metrica('aprovados-de-primeira', fracao(rodadasPrs.filter((r) => r === 1).length, rodadasPrs.length)),
      metrica('tarefas-bloqueadas', fracao(bloqueadas, subAtivas), `${bloqueadas} de ${subAtivas} tarefas`,
        ordenado(porMotivo).map(([k, v]) => ({ rotulo: String(k), valor: v }))),
      metrica('falhas-prova-feature', falhas, 'tarefas de correção abertas na semana'),
      metrica('tentativas-correcao', tentativasFechadas, 'tarefas de correção mescladas na semana'),
      metrica('nao-verificados-por-pr', media(naoVerificados), 'itens declarados por PR de tarefa'),
    ],
    planejamento: [
      metrica('conflitos-por-feature', null, 'sem marcador fixo no contrato'),
      metrica('correcoes-depois-do-plano', falhas, 'tarefas de correção (Tentativa N de 2)'),
      metrica('ajustes-revisor-de-plano', ajustes, 'vereditos AJUSTES NECESSÁRIOS na semana'),
    ],
    atencao: [
      metrica('espera-pelo-dono', media(esperas, 2), 'da marcação como responsável ao merge do PR final'),
      metrica('chamadas-por-feature', media(chamadas), 'vezes em que o dono foi marcado como responsável'),
    ],
    saude: [
      metrica('features-paradas', paradas, 'marcadas pela vigia'),
      metrica('ci-externo-por-feature', temCi ? media(ciExt) : null,
        temCi ? 'checks do CI externo no PR final' : 'nenhum projeto declara CI externo'),
      metrica('execucoes-por-feature', media(execFeature), 'linhas Execução: na issue mãe'),
      metrica('execucoes-por-projeto', soma(Object.values(porProjeto)), 'features ativas na semana',
        ordenado(porProjeto).map(([k, v]) => ({ rotulo: k, valor: v }))),
      metrica('execucoes-ci-com-falha', falhasCi.length, 'execuções de CI em PRs que falharam na semana',
        ordenado(falhasPorProjeto).map(([k, v]) => ({ rotulo: k, valor: v }))),
      metrica('taxa-falha-ci', fracao(falhasCi.length, execucoesCi), `${falhasCi.length} de ${execucoesCi} execuções concluídas (Actions e CI externo)`),
      metrica('prs-com-falha-de-ci', prsComFalha, 'PRs com ao menos uma execução de CI que falhou na semana'),
    ],
    conhecimento: [
      metrica('notas-criadas', notas.length, 'notas novas no vault na semana'),
      metrica('skills-criadas', null, 'sem fonte ainda'),
      metrica('skills-promovidas', null, 'sem fonte ainda'),
    ],
  };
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
  const juntar = (acao, titulo, detalhe, link, mae = null) => {
    if (chaves.has(`${acao}|${link}`) || (mae !== null && chaves.has(`${acao}|mae${mae}`))) return;
    if (acao === 'revisar' && links.has(link)) return; // já aparece com uma ação mais específica
    const item = { projeto: p.id, acao, titulo: titulo.slice(0, 140), detalhe: detalhe.slice(0, 140), link };
    suaVez.push(item);
    marcar({ ...item, detalhe: mae !== null ? `Feature #${mae}` : item.detalhe });
    if (mae !== null) maesCobertas.add(mae);
  };

  for (const { mae, estado, finais, refs } of infos) {
    const detalhe = `Feature #${mae.numero}: ${mae.titulo}`;
    if (estado === 'aguardando-merge' && finais.length) juntar('fazer-merge', `Fazer merge do PR final #${finais[0].numero}`, detalhe, finais[0].link, mae.numero);
    if (estado === 'aguardando-plano') juntar('aprovar-plano', `Aprovar o plano da feature #${mae.numero}`, detalhe, mae.link, mae.numero);
    for (const i of abertas) {
      if (refs.includes(i.numero) && eTarefa(i) && i.etiquetas.includes('agente:bloqueada')) juntar('destravar-tarefa', `Destravar a tarefa #${i.numero}`, `${detalhe} · ${i.titulo}`, i.link);
    }
  }
  // Tarefa bloqueada que nenhuma feature em andamento traz.
  for (const i of abertas) {
    if (eTarefa(i) && i.etiquetas.includes('agente:bloqueada')) juntar('destravar-tarefa', `Destravar a tarefa #${i.numero}`, i.titulo, i.link);
  }
  if (dono) {
    for (const pr of prsAbertos) {
      const seu = pr.autor === dono || (pr.atribuidos ?? []).includes(dono);
      const ultimos = new Map();
      for (const r of [...(p.reviews?.[pr.numero] ?? [])].sort((a, b) => a.quando - b.quando)) {
        if (['APPROVED', 'CHANGES_REQUESTED', 'DISMISSED'].includes(r.estado)) ultimos.set(r.usuario, r.estado);
      }
      if (seu && [...ultimos.values()].includes('CHANGES_REQUESTED')) juntar('responder-revisao', `Responder à revisão do PR #${pr.numero}`, pr.titulo, pr.link);
      else if ((pr.revisores ?? []).includes(dono) && !pr.rascunho) juntar('revisar', `Revisar o PR #${pr.numero}`, pr.titulo, pr.link);
      else if ((pr.atribuidos ?? []).includes(dono)) juntar('revisar', `PR #${pr.numero} atribuído a você`, pr.titulo, pr.link);
    }
    for (const i of abertas) {
      const meu = (i.atribuidos ?? []).includes(dono);
      if (meu && !eMae(i) && !i.etiquetas.includes('agente:bloqueada')) juntar('revisar', `Issue #${i.numero} atribuída a você`, i.titulo, i.link);
      if (meu && eMae(i) && !maesCobertas.has(i.numero)) juntar('revisar', `Feature #${i.numero} atribuída a você`, i.titulo, i.link);
    }
  }
  for (const r of p.aguardando ?? []) {
    juntar('aprovar-execucao', `Aprovar a execução "${r.nome}"`, `${r.ramo}${r.pr ? ` · PR #${r.pr}` : ''}`, r.link);
  }
}

export function listasDoProjeto(p, avisos, dono = null) {
  const issues = new Map(p.issues.map((i) => [i.numero, i]));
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
    const finais = prsAbertos.filter((pr) => pr.tipo === 'final' && maeDoFinal(pr, [mae]));
    const tentativas = refs.filter((n) => issues.has(n) && issues.get(n).aberta).map((n) => tentativa(issues.get(n), com)).filter(Boolean);
    const bloqueada = refs.some((n) => issues.has(n) && issues.get(n).etiquetas.includes('agente:bloqueada'));
    let estado;
    let detalhe = null;
    if (tentativas.length) { estado = 'prova-falhou'; detalhe = `Tentativa ${Math.max(...tentativas)} de 2`; }
    else if (bloqueada) estado = 'bloqueada';
    else if (finais.length) { estado = 'aguardando-merge'; detalhe = `PR final #${finais[0].numero}`; }
    else if (!refs.length) estado = 'aguardando-plano';
    else estado = 'em-andamento';
    const f = { projeto: p.id, nome: mae.titulo, issue: mae.numero, link: mae.link, feitas, total: refs.length, estado };
    if (detalhe) f.detalhe = detalhe;
    features.push(f);
    infos.push({ mae, estado, finais, refs });

    for (const linha of corpoVez.split(/\r?\n/)) {
      const texto = semComentarios(linha).trim().replace(/^[-* ]+/, '').trim();
      if (!texto || texto.toLowerCase().includes('nada pendente')) continue;
      const url = /https:\/\/github\.com\/\S+?(?=[)\s]|$)/.exec(texto);
      suaVez.push({ projeto: p.id, acao: classificarAcao(texto),
        titulo: texto.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').slice(0, 140),
        detalhe: `Feature #${mae.numero}: ${mae.titulo}`.slice(0, 140), link: url ? url[0] : mae.link });
    }

    const esperandoVoce = Boolean(corpoVez) && !corpoVez.toLowerCase().includes('nada pendente');
    const esperandoCi = finais.some((fi) => (p.checks[fi.numero] ?? []).some((c) => c.estado !== 'completed'));
    agentes.push({ projeto: p.id, agente: 'orquestrador', alvo: `feature #${mae.numero}`,
      estado: esperandoCi ? 'esperando-ci' : esperandoVoce ? 'esperando-voce' : 'ativo' });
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
      const chk = p.checks[pr.numero] ?? [];
      if (chk.some((c) => ['failure', 'timed_out', 'cancelled', 'action_required'].includes(c.conclusao))) estado = 'prova-falhou';
      else if (chk.some((c) => c.estado !== 'completed')) estado = 'prova-pendente';
      else estado = 'aguardando-merge';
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

// `fim` é um Date (só vale o dia, em UTC). Devolve { doc, avisos }.
export function montar(projetos, notasVault, fim, geradoEm, dono) {
  const avisos = [];
  const fimDia = new Date(Date.UTC(fim.getUTCFullYear(), fim.getUTCMonth(), fim.getUTCDate()));
  const inicioDia = new Date(fimDia.getTime() - (DIAS_PERIODO - 1) * 86_400_000);
  const inicio = inicioDia;
  const fimInstante = new Date(fimDia.getTime() + 86_400_000 - 1);
  const listas = Object.fromEntries(projetos.map((p) => [p.id, listasDoProjeto(p, avisos, dono)]));
  const escopos = {};
  const geral = { quebrou: [], features: [], suaVez: [], agentes: [], prs: [], issues: [] };
  for (const p of projetos) {
    escopos[p.id] = { ...listas[p.id], metricas: calcularMetricas([p], notasVault, inicio, fimInstante, dono) };
    for (const k of Object.keys(geral)) geral[k].push(...listas[p.id][k]);
  }
  escopos.geral = { ...geral, metricas: calcularMetricas(projetos, notasVault, inicio, fimInstante, dono) };
  return {
    doc: {
      esquema: ESQUEMA,
      geradoEm: geradoEm.toISOString().replace(/\.\d{3}Z$/, 'Z'),
      periodo: { inicio: dia(inicioDia), fim: dia(fimDia) },
      projetos: projetos.map((p) => ({ id: p.id, nome: p.id })),
      escopos,
    },
    avisos,
  };
}
