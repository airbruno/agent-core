// A página: topo com as abas, a vista escolhida (pelo #hash) e o Agente SRE ao lado.
import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { chaveValida, paginasAbertas } from './logica';
import { atualizarTudo, ligarCiclo, usePainel } from './painel';
import { carregarSessoes, perguntar, useAgente } from './agente';
import { CHAVES, guardado } from './armazenamento';
import { hora } from './componentes/base';
import { Agente } from './componentes/Agente';
import { Configuracoes } from './componentes/Configuracoes';
import { Visao } from './vistas/Visao';
import { Metricas } from './vistas/Metricas';
import { Eventos } from './vistas/Eventos';
import { Merges } from './vistas/Merges';
import { Memoria } from './vistas/Memoria';

const VISTAS = ['visao', 'agente', 'metricas', 'eventos', 'merges', 'memoria'] as const;
type Vista = (typeof VISTAS)[number];
const ROTULOS: Record<Vista, string> = { visao: 'Visão geral', agente: 'Agente', metricas: 'Métricas', eventos: 'Eventos', merges: 'Merges', memoria: 'Memória' };

const vistaDoHash = (): Vista => { const v = location.hash.replace(/^#/, ''); return (VISTAS as readonly string[]).includes(v) ? (v as Vista) : 'visao'; };
const assinarHash = (o: () => void) => { window.addEventListener('hashchange', o); return () => window.removeEventListener('hashchange', o); };
const estreito = () => matchMedia('(max-width: 900px)').matches;

export function App() {
  const vista = useSyncExternalStore(assinarHash, vistaDoHash);
  const painel = usePainel();
  const ag = useAgente();
  const [config, setConfig] = useState(false);
  const [texto, setTexto] = useState('');
  const campo = useRef<HTMLTextAreaElement>(null);

  useEffect(() => { const parar = ligarCiclo(); carregarSessoes(); return parar; }, []);

  const paginas = painel.doc ? paginasAbertas(painel.doc) : [];
  const criticas = paginas.filter((p) => p.severidade === 'critica').length;
  useEffect(() => {
    document.title = paginas.length ? `On-call · ${paginas.length} ${paginas.length === 1 ? 'página aberta' : 'páginas abertas'}` : painel.doc ? 'On-call · tudo calmo' : 'On-call · Mission Control';
  }, [paginas.length, painel.doc]);

  // "Causa raiz" de um incidente: sem chave, abre as configurações; com o agente ocupado, só preenche a pergunta.
  function aoPerguntar(t: string) {
    if (estreito()) location.hash = '#agente';
    if (!chaveValida(guardado(CHAVES.chave))) { setTexto(t); setConfig(true); return; }
    if (ag.rodando) { setTexto(t); campo.current?.focus(); return; }
    perguntar(t);
  }

  const situacao = painel.erro ? { tom: 'text-critico', texto: `Sem leitura: ${painel.erro}` }
    : painel.exemplo ? { tom: 'text-alerta', texto: 'EXEMPLO · sem token do GitHub' }
    : painel.pendentes.length ? { tom: 'text-destaque', texto: `LENDO · faltam ${painel.pendentes.length} projeto(s)` }
    : painel.lidoEm ? { tom: 'text-bom', texto: `AO VIVO · ${hora(painel.lidoEm)}` }
    : { tom: 'text-destaque', texto: 'LENDO…' };
  const larguras = vista === 'visao' ? 'min-[901px]:grid-cols-[minmax(0,3fr)_minmax(380px,5fr)]' : 'min-[901px]:grid-cols-[minmax(0,5fr)_minmax(340px,3fr)]';

  return (
    <>
      <a href="#conteudo" className="absolute -left-[999px] focus:left-2 focus:top-2 focus:z-10 bg-superficie p-2">Pular para o conteúdo</a>
      <header className="sticky top-0 z-5 flex flex-wrap items-center gap-x-[18px] gap-y-2.5 px-[18px] pb-2.5 pt-[calc(10px+env(safe-area-inset-top))] bg-fundo/95 border-b border-borda backdrop-blur-sm
        max-[900px]:grid max-[900px]:grid-cols-[auto_1fr] max-[900px]:gap-x-2.5 max-[900px]:gap-y-1.5 max-[900px]:px-3">
        <div className="flex items-center gap-2 font-titulo tracking-[0.08em]">
          <span aria-hidden="true" className={`size-2.5 rounded-full ${criticas ? 'bg-critico shadow-[0_0_10px_var(--color-critico)]' : paginas.length ? 'bg-alerta' : 'bg-bom'}`} />
          <strong>MISSION CONTROL</strong>
          <span className="text-apagado text-[11px] max-[900px]:hidden">CONSOLE SRE</span>
        </div>
        <nav aria-label="Seções" className="flex gap-0.5 flex-wrap max-[900px]:col-span-2 max-[900px]:row-start-2 max-[900px]:overflow-x-auto max-[900px]:flex-nowrap">
          {VISTAS.map((v) => (
            <a key={v} href={`#${v}`} aria-current={vista === v ? 'page' : undefined}
              className={`text-apagado no-underline px-2.5 py-2 rounded min-h-9 max-[900px]:min-h-11 whitespace-nowrap items-center hover:text-forte hover:bg-superficie
                aria-[current=page]:text-forte aria-[current=page]:bg-superficie-2 aria-[current=page]:shadow-[inset_0_-2px_0_var(--color-destaque)] ${v === 'agente' ? 'hidden max-[900px]:inline-flex' : 'inline-flex'}`}>
              {ROTULOS[v]}
            </a>
          ))}
        </nav>
        <div className="flex items-center gap-2 ml-auto flex-wrap max-[900px]:ml-0 max-[900px]:justify-end max-[900px]:flex-nowrap max-[900px]:gap-1.5 max-[900px]:row-start-1 max-[900px]:col-start-2">
          <span role="status" className={`text-[11px] tracking-[0.08em] max-[900px]:hidden ${situacao.tom}`}>{situacao.texto}</span>
          <button type="button" className="botao-sec max-[900px]:hidden" onClick={atualizarTudo} disabled={painel.lendo && !painel.doc}>Atualizar</button>
          <button type="button" className="botao-sec max-[900px]:px-2 max-[900px]:text-xs" onClick={() => setConfig(true)}>Configurações</button>
        </div>
      </header>

      {painel.avisos.length > 0 && !painel.exemplo && (
        <details className="relative z-2 mx-[18px] mt-3 text-alerta text-xs max-[900px]:mx-3">
          <summary className="cursor-pointer">{painel.avisos.length} aviso(s) da leitura</summary>
          <ul className="list-disc pl-5 mt-1">{painel.avisos.map((a, i) => <li key={i}>{a}</li>)}</ul>
        </details>
      )}

      <main className={`grid ${larguras} grid-cols-1 gap-7 p-[18px] max-[900px]:p-3 relative z-2`}>
        <section id="conteudo" tabIndex={-1} aria-live="polite" aria-busy={painel.pendentes.length > 0 || !painel.doc} className={`min-w-0 focus:outline-none ${vista === 'agente' ? 'max-[900px]:hidden' : ''}`}>
          {vista === 'metricas' ? <Metricas /> : vista === 'eventos' ? <Eventos /> : vista === 'merges' ? <Merges /> : vista === 'memoria' ? <Memoria /> : <Visao aoPerguntar={aoPerguntar} />}
        </section>
        <aside aria-label="Agente SRE" className={`min-[901px]:sticky min-[901px]:top-[70px] self-start min-[901px]:max-h-[calc(100vh-86px)] overflow-auto min-[901px]:border-l border-borda min-[901px]:pl-[22px] ${vista === 'agente' ? '' : 'max-[900px]:hidden'}`}>
          <Agente texto={texto} setTexto={setTexto} aoConfigurar={() => setConfig(true)} campoRef={campo} />
        </aside>
      </main>

      <Configuracoes aberto={config} aoFechar={() => setConfig(false)} />
    </>
  );
}
