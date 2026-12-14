// Gráfico de fundo de um cartão de métrica: a série da janela em segundo plano, atrás dos números.
// Nas métricas de tempo, a área é o p50 de cada trecho e a linha tracejada, o p90; nas outras, só a
// área com o valor de cada trecho. É decorativo (os números estão no cartão): fica fora da árvore
// de acessibilidade e não recebe clique.
type Serie = (number | null)[] | null | undefined;

const LARGURA = 100;
const ALTURA = 40;

function pontos(serie: (number | null)[], max: number) {
  const n = serie.length;
  return serie.map((v, i) => (v === null ? null : { x: n === 1 ? LARGURA / 2 : (i / (n - 1)) * LARGURA, y: ALTURA - (v / max) * (ALTURA - 2) }));
}

// Um caminho por trecho contínuo (um trecho sem dados interrompe a linha).
function trechos(ps: ({ x: number; y: number } | null)[]) {
  const lista: { x: number; y: number }[][] = [];
  let atual: { x: number; y: number }[] = [];
  for (const p of ps) {
    if (p) atual.push(p);
    else if (atual.length) { lista.push(atual); atual = []; }
  }
  if (atual.length) lista.push(atual);
  return lista;
}

const linha = (t: { x: number; y: number }[]) => t.map((p, i) => `${i ? 'L' : 'M'}${p.x.toFixed(2)},${p.y.toFixed(2)}`).join('');
const area = (t: { x: number; y: number }[]) => `${linha(t)}L${t.at(-1)!.x.toFixed(2)},${ALTURA}L${t[0].x.toFixed(2)},${ALTURA}Z`;

export function GraficoDeFundo({ p50, p90 }: { p50: Serie; p90?: Serie }) {
  const base = Array.isArray(p50) ? p50 : [];
  const alto = Array.isArray(p90) ? p90 : [];
  const valores = [...base, ...alto].filter((v): v is number => v !== null && Number.isFinite(v));
  if (!valores.length) return null;
  const max = Math.max(...valores) * 1.15 || 1; // folga no topo: a linha não encosta nos números
  const t50 = trechos(pontos(base, max));
  const t90 = trechos(pontos(alto, max));
  return (
    <svg aria-hidden="true" focusable="false" viewBox={`0 0 ${LARGURA} ${ALTURA}`} preserveAspectRatio="none"
      className="pointer-events-none absolute inset-x-0 bottom-0 h-[58%] w-full" data-grafico-fundo="">
      {t50.map((t, i) => (
        <g key={`p50-${i}`}>
          {t.length > 1 && <path d={area(t)} className="fill-destaque/10" />}
          <path d={linha(t)} fill="none" className="stroke-destaque/40" strokeWidth={1.5} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
        </g>
      ))}
      {t90.map((t, i) => (
        <path key={`p90-${i}`} d={linha(t)} fill="none" className="stroke-alerta/40" strokeWidth={1.5} strokeDasharray="4 3" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      ))}
    </svg>
  );
}
