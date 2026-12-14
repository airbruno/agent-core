// Eventos: o registro do painel, do canal ao vivo e dos merges, com filtros.
import { Suspense, useEffect, useState } from 'react';
import { eventosDoPainel, filtrarEventos, linhaDeEvento, NIVEIS_EVENTO, type Doc } from '../logica';
import { garantirMerges, usePainel } from '../painel';
import { Esqueleto, LinkGitHub } from '../componentes/base';
import { Esperar, FaixaDePaginas, SemDados, TituloVista } from './comum';

const COR_NIVEL: Record<string, string> = { error: 'text-critico', warn: 'text-alerta', info: 'text-texto', debug: 'text-apagado' };

export function Eventos() {
  const { carga } = usePainel();
  return (
    <>
      <TituloVista>EVENTOS</TituloVista>
      <FaixaDePaginas compacta />
      <Suspense fallback={<><Esqueleto className="h-14 my-2" rotulo="lendo os filtros" /><Esqueleto className="h-[50vh]" rotulo="lendo os eventos" /></>}>
        <Esperar recurso={carga.geral}>{(geral) => (geral ? <Registro /> : <SemDados doc={geral} />)}</Esperar>
      </Suspense>
    </>
  );
}

function Campo({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  return <label className="flex flex-col gap-1 text-[11px] text-apagado">{rotulo}{children}</label>;
}

function Registro() {
  const { doc, aoVivo, merges } = usePainel();
  const [f, setF] = useState({ projeto: '', nivel: '', contem: '', limite: 300 });
  const [busca, setBusca] = useState('');
  useEffect(() => { if (!merges) garantirMerges(); }, [merges]);
  const d = doc as Doc;
  const todos = eventosDoPainel(d, { sessoes: aoVivo, merges: merges?.lista ?? [] });
  const lista = filtrarEventos(todos, { projeto: f.projeto || null, nivel: f.nivel || null, contem: f.contem || null, limite: f.limite });
  return (
    <>
      <div className="flex flex-wrap gap-2.5 items-end mb-2">
        <Campo rotulo="projeto">
          <select value={f.projeto} onChange={(e) => setF({ ...f, projeto: e.target.value })}>
            <option value="">todos</option>
            {d.projetos.map((p) => <option key={p.id} value={p.id}>{p.id}</option>)}
          </select>
        </Campo>
        <Campo rotulo="nível mínimo">
          <select value={f.nivel} onChange={(e) => setF({ ...f, nivel: e.target.value })}>
            <option value="">todos</option>
            {NIVEIS_EVENTO.map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </Campo>
        <Campo rotulo="texto">
          <input type="search" placeholder="contém…" value={busca} onChange={(e) => setBusca(e.target.value)}
            onBlur={() => setF({ ...f, contem: busca.trim() })} onKeyDown={(e) => { if (e.key === 'Enter') setF({ ...f, contem: busca.trim() }); }} />
        </Campo>
        <Campo rotulo="linhas">
          <input type="number" min={20} max={2000} step={20} defaultValue={f.limite}
            onChange={(e) => setF({ ...f, limite: Math.min(Math.max(Number(e.target.value) || 300, 20), 2000) })} />
        </Campo>
      </div>
      <p className="legenda-vista">{lista.length} de {todos.length} eventos · painel, canal ao vivo e merges · do mais novo para o mais velho{merges ? '' : ' · lendo os merges…'}</p>
      <pre className="bloco-codigo max-h-[70vh]">
        {!lista.length && '— nenhum evento com esses filtros —'}
        {lista.map((e, i) => (
          <span key={i} className={`block ${COR_NIVEL[e.nivel.toLowerCase()] ?? ''}`}>
            {e.link ? <LinkGitHub href={e.link} className="text-inherit no-underline hover:underline">{linhaDeEvento(e)}</LinkGitHub> : linhaDeEvento(e)}
          </span>
        ))}
      </pre>
    </>
  );
}
