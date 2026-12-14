// O que várias vistas usam: a faixa de páginas (alertas) e as metas de cada métrica.
import { use, type ReactNode } from 'react';
import { GRUPOS, paginasAbertas, type Doc, type DefMetrica, type Metrica, type Escopo } from '../logica';
import { usePainel, type Recurso } from '../painel';
import { Esqueleto, LinkGitHub, diaHora } from '../componentes/base';

export const DEFS = new Map<string, DefMetrica>(GRUPOS.flatMap((g) => g.metricas.map((m) => [m.id, m] as const)));
export const metricaDe = (escopo: Escopo | undefined, id: string): Metrica | null =>
  Object.values(escopo?.metricas ?? {}).flat().find((m) => m.id === id) ?? null;

export const CORES = ['#ff5c5c', '#7fd962', '#39bae6', '#ffb454', '#c792ea', '#5ccfe6', '#f29e74', '#a6accd'];

// Lê um recurso com o `use` do React: suspende até ele resolver.
export function Esperar<T>({ recurso, children }: { recurso: Recurso<T>; children: (valor: T) => ReactNode }) {
  return children(use(recurso as Promise<T>));
}

export function TituloVista({ children }: { children: ReactNode }) {
  return <h1 className="titulo-vista">{children}</h1>;
}

// Os alertas abertos. Durante a primeira leitura, aparecem os dos projetos que já chegaram e uma
// linha em carregamento para cada projeto que falta.
export function FaixaDePaginas({ compacta = false }: { compacta?: boolean }) {
  const { doc, pendentes } = usePainel();
  const paginas = doc ? paginasAbertas(doc) : [];
  return (
    <>
      {doc && !paginas.length && !pendentes.length && (
        <div className="border border-bom border-l-[6px] px-4 py-3 rounded text-bom">Nenhuma página aberta. Tudo calmo.</div>
      )}
      {paginas.map((p) => <Alerta key={p.id} pagina={p} compacta={compacta} />)}
      {(doc ? pendentes : ['']).map((id) => (
        <div key={id || 'tudo'} className="flex items-center gap-3 my-2">
          <Esqueleto className={compacta ? 'h-7 flex-1' : 'h-14 flex-1'} rotulo={id ? `lendo os alertas de ${id}` : 'lendo os alertas'} />
          {id && <span className="text-apagado text-[11px] shrink-0">lendo {id}…</span>}
        </div>
      ))}
    </>
  );
}

function Alerta({ pagina: p, compacta }: { pagina: ReturnType<typeof paginasAbertas>[number]; compacta: boolean }) {
  const critica = p.severidade === 'critica';
  const cor = critica
    ? 'border-critico bg-linear-to-r from-critico/12 to-critico/2'
    : 'border-alerta bg-linear-to-r from-alerta/10 to-alerta/2';
  return (
    <div className={`border border-l-[6px] rounded ${cor} ${compacta ? 'px-3 py-1.5 my-1' : 'px-[18px] py-3.5 my-2 max-[900px]:px-3 max-[900px]:py-2.5'} ${critica && !compacta ? 'motion-safe:animate-pulso' : ''}`}>
      <span className={`inline-block text-fundo font-bold text-[11px] px-2.5 py-0.5 rounded-xs tracking-[0.12em] mr-3 ${critica ? 'bg-critico' : 'bg-alerta'}`}>{critica ? 'CRÍTICO' : 'ALTO'}</span>
      <LinkGitHub href={p.link} className={`font-titulo font-semibold text-white tracking-[0.02em] no-underline hover:underline ${compacta ? 'text-[13px]' : 'text-base max-[900px]:text-sm'}`}>{p.id} · {p.titulo}</LinkGitHub>
      <div className={`text-apagado ${compacta ? 'inline ml-2.5 text-[11px]' : 'text-xs mt-1.5'}`}>
        {p.desde ? `disparou ${diaHora(p.desde)}` : 'agora'} · {p.sinal}{p.detalhe ? ` · ${p.detalhe}` : ''}
      </div>
    </div>
  );
}

// Sem documento depois da leitura: o erro no lugar dos dados.
export function SemDados({ doc }: { doc: Doc | null }) {
  const { erro } = usePainel();
  if (doc) return null;
  return <p className="text-critico my-3">{erro ? `Sem leitura: ${erro}` : 'Sem dados.'}</p>;
}
