// Merges das últimas 48 h, de todos os projetos, e o diff do PR escolhido.
import { Suspense, useEffect, useState } from 'react';
import { diffDoPr, executarFerramenta, repoDoProjeto, type Doc, type Merge } from '../logica';
import { garantirMerges, usePainel } from '../painel';
import { contextoAvulso } from '../agente';
import { dono } from '../armazenamento';
import { Esqueleto, LinkGitHub, diaHora } from '../componentes/base';
import { Esperar, FaixaDePaginas, SemDados, TituloVista } from './comum';

export function Merges() {
  const { carga, gh } = usePainel();
  return (
    <>
      <TituloVista>MERGES</TituloVista>
      <FaixaDePaginas compacta />
      <p className="legenda-vista">últimas 48 h · todos os projetos{gh ? '' : ' · dados de exemplo'}</p>
      <Suspense fallback={<EsqueletoLista />}>
        <Esperar recurso={carga.geral}>{(geral) => (geral ? <ListaDeMerges /> : <SemDados doc={geral} />)}</Esperar>
      </Suspense>
    </>
  );
}

const EsqueletoLista = () => <div className="flex flex-col gap-2">{[0, 1, 2].map((i) => <Esqueleto key={i} className="h-7" rotulo="lendo os merges" />)}</div>;

function ListaDeMerges() {
  const { merges, doc } = usePainel();
  const [escolhido, setEscolhido] = useState<string | null>(null);
  useEffect(() => { if (!merges) garantirMerges(); }, [merges]);
  if (!merges) return <EsqueletoLista />;
  const lista = merges.lista;
  if (!lista.length) return <p className="legenda-vista">Nenhum merge nas últimas 48 h.</p>;
  const valor = escolhido && lista.some((m) => `${m.projeto}#${m.numero}` === escolhido) ? escolhido : `${lista[0].projeto}#${lista[0].numero}`;
  return (
    <>
      {lista.map((m) => (
        <div key={`${m.projeto}#${m.numero}`} className="py-1.5 border-b border-borda">
          <span className="text-apagado">{diaHora(m.mesclado)}</span> · <b>{m.projeto}</b> · <LinkGitHub href={m.link} className="text-alerta">#{m.numero}</LinkGitHub> · {m.autor} · <span>{m.titulo}</span>
        </div>
      ))}
      <hr />
      <label className="flex flex-col gap-1 text-[11px] text-apagado max-w-full">
        inspecionar PR
        <select value={valor} onChange={(e) => setEscolhido(e.target.value)}>
          {lista.map((m) => <option key={`${m.projeto}#${m.numero}`} value={`${m.projeto}#${m.numero}`}>{m.projeto} #{m.numero} · {m.titulo.slice(0, 70)}</option>)}
        </select>
      </label>
      <Diff chave={valor} doc={doc as Doc} lista={lista} />
    </>
  );
}

const COR_LINHA = (l: string) => (l.startsWith('+') ? 'text-bom' : l.startsWith('-') ? 'text-critico' : l.startsWith('@@') ? 'text-destaque' : l.startsWith('diff') ? 'text-forte font-semibold' : '');

function Diff({ chave, doc, lista }: { chave: string; doc: Doc; lista: Merge[] }) {
  const { gh } = usePainel();
  const [texto, setTexto] = useState<{ chave: string; texto: string } | null>(null);
  useEffect(() => {
    let vivo = true;
    const [projeto, numero] = chave.split('#');
    const pronto = (t: string) => { if (vivo) setTexto({ chave, texto: t }); };
    if (!gh) executarFerramenta('obter_diff', { projeto, numero: Number(numero) }, contextoAvulso()).then(pronto);
    else diffDoPr(gh, repoDoProjeto(doc, projeto, dono()), Number(numero)).then((t) => pronto(t ?? 'diff não disponível para este PR')).catch((e: Error) => pronto(`Não consegui ler o diff: ${e.message}`));
    return () => { vivo = false; };
  }, [chave, gh, doc, lista]);
  if (!texto || texto.chave !== chave) return <Esqueleto className="h-40 mt-2" rotulo="lendo o diff" />;
  return (
    <pre className="bloco-codigo mt-2">
      {texto.texto.split('\n').map((l, i) => <span key={i} className={`block ${COR_LINHA(l)}`}>{l || ' '}</span>)}
    </pre>
  );
}
