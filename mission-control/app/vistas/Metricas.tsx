// Métricas: seis gráficos por projeto, com os merges das últimas 48 h marcados. Cada gráfico
// começa em carregamento e desenha as linhas à medida que os projetos chegam; a legenda mostra os
// projetos que ainda faltam.
import { Suspense, useEffect } from 'react';
import { formatarValor, type Doc } from '../logica';
import { garantirMerges, usePainel } from '../painel';
import { Esqueleto } from '../componentes/base';
import { CORES, DEFS, Esperar, FaixaDePaginas, TituloVista, metricaDe } from './comum';

const GRAFICOS = [
  { id: 'ciclo-tarefa', titulo: 'CICLO DA TAREFA (p50 e p90)' },
  { id: 'taxa-falha-ci', titulo: 'TAXA DE FALHA DO CI' },
  { id: 'espera-pelo-dono', titulo: 'ESPERA POR VOCÊ (p50 e p90)' },
  { id: 'rodadas-por-pr', titulo: 'RODADAS DE REVISÃO POR PR' },
  { id: 'prs-tarefa-por-dia', titulo: 'PRS DE TAREFA POR DIA' },
  { id: 'aprovados-de-primeira', titulo: 'APROVADOS DE PRIMEIRA' },
];

export function Metricas() {
  const { doc, carga, merges } = usePainel();
  useEffect(() => { if (doc && !merges) garantirMerges(); }, [doc, merges]);
  const p = doc?.periodo;
  return (
    <>
      <TituloVista>MÉTRICAS</TituloVista>
      <FaixaDePaginas compacta />
      <p className="legenda-vista">
        {p ? `${p.dias ?? 7} dias, de ${p.inicio} a ${p.fim}, por projeto. As linhas pontilhadas são merges das últimas 48 h.` : 'Lendo o período…'}
      </p>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(380px,1fr))] max-[900px]:grid-cols-1 gap-3.5">
        {GRAFICOS.map((g) => (
          <Suspense key={g.id} fallback={<Moldura titulo={g.titulo}><Esqueleto className="aspect-[600/220] w-full" rotulo={`lendo ${g.titulo.toLowerCase()}`} /></Moldura>}>
            <Esperar recurso={carga.primeiro}>{() => <Esperar recurso={carga.ids}>{(ids) => <Grafico id={g.id} titulo={g.titulo} ids={ids} />}</Esperar>}</Esperar>
          </Suspense>
        ))}
      </div>
    </>
  );
}

function Moldura({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <figure className="m-0 cartao px-3 py-2.5">
      <figcaption className="font-titulo tracking-[0.06em] text-forte mb-1">{titulo}</figcaption>
      {children}
    </figure>
  );
}

function rotulosDoPeriodo(p: Doc['periodo'], n: number) {
  const inicio = Date.parse(`${p.inicio}T00:00:00Z`);
  const passo = ((p.dias ?? 7) * 86_400_000) / n;
  return Array.from({ length: n }, (_, i) => new Date(inicio + i * passo).toISOString().slice(5, 10).split('-').reverse().join('/'));
}

function Grafico({ id, titulo, ids }: { id: string; titulo: string; ids: string[] }) {
  const { doc, pendentes, merges } = usePainel();
  if (!doc) return <Moldura titulo={titulo}><div className="text-apagado py-8 text-center">sem dados</div></Moldura>;
  const def = DEFS.get(id)!;
  const unidade = def.unidade;
  const cor = (pid: string) => CORES[Math.max(0, ids.indexOf(pid)) % CORES.length];
  type Linha = { nome: string; cor: string; valores: (number | null)[]; p90: (number | null)[] | null };
  // Nas métricas de tempo, cada projeto tem a linha do p50 (cheia) e a do p90 (tracejada).
  const series = doc.projetos.map((pr) => {
    const m = metricaDe(doc.escopos[pr.id], id);
    return { nome: pr.id, cor: cor(pr.id), valores: m?.serie ?? null, p90: Array.isArray(m?.serieP90) ? m.serieP90 : null };
  }).filter((s): s is Linha => Array.isArray(s.valores) && s.valores.some((v) => v !== null));
  const comP90 = series.some((s) => s.p90?.some((v) => v !== null));
  const faltam = pendentes.filter((pid) => ids.includes(pid));
  const p = doc.periodo;
  const inicio = Date.parse(`${p.inicio}T00:00:00Z`);
  const fim = Date.parse(`${p.fim}T00:00:00Z`) + 86_400_000;
  const marcas = (merges?.lista ?? []).map((m) => ({ x: (Date.parse(m.mesclado) - inicio) / (fim - inicio), rotulo: `#${m.numero}`, chave: `${m.projeto}#${m.numero}` }))
    .filter((m) => m.x >= 0 && m.x <= 1);
  const rotulos = rotulosDoPeriodo(p, series[0]?.valores.length ?? 7);

  const legendaPendentes = faltam.map((pid) => (
    <span key={pid} className="inline-flex items-center gap-1.5 text-apagado motion-safe:animate-brilho"><span className="inline-block w-3 h-[3px]" style={{ background: cor(pid) }} />{pid} · lendo</span>
  ));
  if (!series.length) {
    return (
      <Moldura titulo={titulo}>
        {faltam.length ? <Esqueleto className="aspect-[600/220] w-full" rotulo={`lendo ${titulo.toLowerCase()}`} /> : <div className="text-apagado py-8 text-center">sem dados no período</div>}
        {faltam.length > 0 && <div className="flex flex-wrap gap-x-3.5 gap-y-1 text-[11px] mt-1">{legendaPendentes}</div>}
      </Moldura>
    );
  }

  const L = 600; const A = 220; const m = { e: 56, d: 12, t: 22, b: 28 };
  const todos = series.flatMap((s) => [...s.valores, ...(s.p90 ?? [])]).filter((v): v is number => v !== null);
  const max = Math.max(...todos, unidade === 'fracao' ? 0.1 : 1) * 1.1;
  const n = rotulos.length;
  const x = (i: number) => m.e + (n === 1 ? 0 : (i / (n - 1)) * (L - m.e - m.d));
  const y = (v: number) => A - m.b - (v / max) * (A - m.t - m.b);
  const ultimo = (vals: (number | null)[]) => vals.filter((v) => v !== null).at(-1) ?? null;
  const caminho = (vals: (number | null)[]) => {
    let d = '';
    vals.forEach((v, i) => { if (v !== null) d += `${d && vals[i - 1] !== null ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`; });
    return d;
  };
  return (
    <Moldura titulo={titulo}>
      <svg viewBox={`0 0 ${L} ${A}`} role="img" className="w-full h-auto block" aria-label={`${titulo}: ${series.map((s) => `${s.nome} ${comP90 ? 'p50 ' : ''}${formatarValor(unidade, ultimo(s.valores))}${s.p90 ? `, p90 ${formatarValor(unidade, ultimo(s.p90))}` : ''}`).join('; ')}`}>
        {[0, 1, 2, 3, 4].map((k) => {
          const v = (max / 4) * k;
          return (
            <g key={k}>
              <line x1={m.e} x2={L - m.d} y1={y(v)} y2={y(v)} className="stroke-borda" strokeWidth={1} />
              <text x={m.e - 6} y={y(v) + 4} textAnchor="end" className="fill-apagado font-mono text-[10px]">{formatarValor(unidade, v)}</text>
            </g>
          );
        })}
        {rotulos.map((r, i) => (n > 8 && i % 2 ? null : <text key={i} x={x(i)} y={A - 8} textAnchor="middle" className="fill-apagado font-mono text-[10px]">{r}</text>))}
        {marcas.map((mk) => {
          const px = m.e + mk.x * (L - m.e - m.d);
          return (
            <g key={mk.chave}>
              <line x1={px} x2={px} y1={m.t - 6} y2={A - m.b} stroke="#6b7280" strokeDasharray="3 3" strokeWidth={1} />
              <text x={px} y={m.t - 9} textAnchor="middle" className="fill-[#6b7280] font-mono text-[10px]">{mk.rotulo}</text>
            </g>
          );
        })}
        {series.map((s) => (
          <g key={s.nome}>
            {s.p90 && <path d={caminho(s.p90)} fill="none" stroke={s.cor} strokeOpacity={0.6} strokeWidth={1.5} strokeDasharray="5 4" strokeLinejoin="round" />}
            <path d={caminho(s.valores)} fill="none" stroke={s.cor} strokeWidth={2} strokeLinejoin="round" />
            {s.valores.map((v, i) => (v === null ? null : <circle key={i} cx={x(i)} cy={y(v)} r={2.5} fill={s.cor} />))}
          </g>
        ))}
      </svg>
      <div className="flex flex-wrap gap-x-3.5 gap-y-1 text-[11px] mt-1">
        {series.map((s) => (
          <span key={s.nome} className="inline-flex items-center gap-1.5"><span className="inline-block w-3 h-[3px]" style={{ background: s.cor }} />{s.nome} {comP90 ? 'p50 ' : ''}{formatarValor(unidade, ultimo(s.valores))}{s.p90 ? ` · p90 ${formatarValor(unidade, ultimo(s.p90))}` : ''}</span>
        ))}
        {comP90 && <span className="inline-flex items-center gap-1.5 text-apagado"><span className="inline-block w-3 border-t border-dashed border-apagado" />tracejado: p90</span>}
        {legendaPendentes}
      </div>
    </Moldura>
  );
}
