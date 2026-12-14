// O painel do Agente SRE: sessões, conversa em streaming, investigadores em paralelo e o custo.
import { useLayoutEffect, useRef } from 'react';
import { MODELOS, MODOS_COMANDANTE, SUGESTOES, chaveValida, custo, formatarDecorrido, paginasAbertas } from '../logica';
import { usePainel } from '../painel';
import { useAgente, criarSessao, apagarSessao, escolherSessao, perguntar, parar } from '../agente';
import { CHAVES, guardado, dono, modeloInvestigador, modoComandante, type Mensagem, type Parte, type SessaoAgente } from '../armazenamento';
import { Cronometro, Download, Markdown, Pill, Ponto, milhares, dolares, useAgora } from './base';

const rotuloDaSessao = (s: SessaoAgente) =>
  `${new Date(s.criadaEm).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' })} · ${s.estado} · ${s.titulo ? s.titulo.slice(0, 40) : s.id.slice(-6)}`;

export function Agente({ texto, setTexto, aoConfigurar, campoRef }: {
  texto: string; setTexto: (t: string) => void; aoConfigurar: () => void; campoRef: React.RefObject<HTMLTextAreaElement | null>;
}) {
  const ag = useAgente();
  const { exemplo } = usePainel();
  const chave = guardado(CHAVES.chave);
  const online = chaveValida(chave);
  const s = ag.sessao;
  const rodando = Boolean(ag.rodando);

  return (
    <>
      <div className="flex flex-wrap gap-1.5 items-center mb-2.5">
        <span className="font-titulo font-bold tracking-[0.12em] text-forte mr-1.5">AGENTE SRE</span>
        <Pill tom="ok">multiagente</Pill><Pill tom="ok">memória</Pill><Pill tom="ok">relatório</Pill>
      </div>

      {!online ? (
        <div className="border border-dashed border-borda-forte rounded p-[18px]">
          <div className="text-apagado tracking-[0.14em] flex items-center gap-2"><span className="inline-block size-[9px] rounded-full bg-apagado" aria-hidden="true" />AGENTE OFFLINE</div>
          <p className="text-apagado">O agente roda no seu navegador, com a sua chave da API da Anthropic, e lê os mesmos dados deste painel. A chave fica só neste aparelho e vai só para api.anthropic.com.</p>
          <button type="button" className="botao" onClick={aoConfigurar}>Configurar a chave</button>
        </div>
      ) : (
        <div>
          <div className="flex gap-1.5">
            <label className="sr-only" htmlFor="sessao">Sessão</label>
            <select id="sessao" className="flex-1 min-w-0" value={s?.id ?? ''} disabled={!ag.sessoes.length || rodando} onChange={(e) => escolherSessao(e.target.value)}>
              {ag.sessoes.length ? ag.sessoes.map((x) => <option key={x.id} value={x.id}>{rotuloDaSessao(x)}</option>) : <option value="">sem sessões</option>}
            </select>
            <button type="button" className="botao-sec" title="Nova sessão" aria-label="Nova sessão" disabled={rodando} onClick={async () => { await criarSessao(); campoRef.current?.focus(); }}>+</button>
            <button type="button" className="botao-sec" title="Apagar sessão" aria-label="Apagar sessão" disabled={!s || rodando} onClick={() => apagarSessao()}>Apagar</button>
          </div>
          <details className="my-2 text-apagado">
            <summary className="cursor-pointer py-1">recursos · modelos e sessão</summary>
            <Recursos sessao={s} chave={chave ?? ''} exemplo={exemplo} />
          </details>
          <div className="flex flex-col gap-1.5">{(s?.saidas ?? []).map((x) => <Download key={x.nome} nome={x.nome} texto={x.texto} />)}</div>
          <Conversa sessao={s} versao={ag.versao} aoSugerir={(t) => { setTexto(t); campoRef.current?.focus(); }} />
          <form className="flex gap-1.5 items-stretch" onSubmit={(e) => {
            e.preventDefault();
            if (rodando) { parar(); return; }
            const t = texto;
            setTexto('');
            perguntar(t);
          }}>
            <label className="sr-only" htmlFor="texto">Pergunta ao agente</label>
            <textarea id="texto" ref={campoRef} rows={2} placeholder="pergunte ao agente…" maxLength={8000} className="flex-1 resize-y min-h-11" value={texto} disabled={rodando}
              onChange={(e) => setTexto(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
            <button type="submit" className={`botao ${rodando ? 'bg-critico! border-critico!' : ''}`}>{rodando ? 'Parar' : 'Enviar'}</button>
          </form>
          <UsoDaSessao sessao={s} />
          <Investigadores sessao={s} rodando={rodando} />
        </div>
      )}
    </>
  );
}

function Recursos({ sessao: s, chave, exemplo }: { sessao: SessaoAgente | null; chave: string; exemplo: boolean }) {
  const modo = MODOS_COMANDANTE[modoComandante()];
  const comandante = s ? `${MODELOS[s.modeloComandante]?.nome ?? s.modeloComandante}${s.conselheiro ? ` com conselheiro ${MODELOS[s.conselheiro]?.nome}` : ''}` : modo.nome;
  const linhas: [string, string][] = [
    ['comandante', comandante], ['investigadores', MODELOS[s?.modeloInvestigador ?? modeloInvestigador()]?.nome ?? ''],
    ['chave', `${chave.slice(0, 10)}…${chave.slice(-4)}`], ['dados', exemplo ? 'exemplo' : `${dono()} · ao vivo`], ['sessão', s?.id ?? '—'],
  ];
  return (
    <div>
      {linhas.map(([k, v]) => <div key={k} className="flex gap-2 text-[11.5px] py-0.5"><span className="w-[110px] text-apagado flex-none">{k}</span><code>{v}</code></div>)}
      <p className="legenda-vista">As sessões ficam neste navegador (IndexedDB). A chave vai só para api.anthropic.com.</p>
    </div>
  );
}

function Conversa({ sessao: s, versao, aoSugerir }: { sessao: SessaoAgente | null; versao: number; aoSugerir: (t: string) => void }) {
  const caixa = useRef<HTMLDivElement>(null);
  const perto = useRef(true);
  // Segue o fim da conversa durante o streaming, a menos que o dono tenha rolado para cima.
  useLayoutEffect(() => {
    const c = caixa.current;
    if (c && perto.current) c.scrollTop = c.scrollHeight;
  }, [versao, s?.id]);
  return (
    <div ref={caixa} role="log" aria-live="polite" aria-label="Conversa com o agente"
      onScroll={(e) => { const c = e.currentTarget; perto.current = c.scrollHeight - c.scrollTop - c.clientHeight < 80; }}
      className="min-h-[180px] max-h-[52vh] max-[900px]:max-h-[60vh] overflow-auto px-0.5 py-1.5 my-2 border-y border-borda">
      {!s || !s.historico.length ? (
        <div className="text-apagado">
          <p>{s ? 'Sessão nova. Tente:' : 'Nenhuma sessão. Escreva uma pergunta para começar uma, ou toque em +.'}</p>
          {SUGESTOES.map((sug) => (
            <button key={sug} type="button" className="block w-full text-left text-texto bg-superficie border border-borda rounded px-2.5 py-2 my-1.5 cursor-pointer min-h-9 hover:border-destaque" onClick={() => aoSugerir(sug)}>{sug}</button>
          ))}
        </div>
      ) : s.historico.map((m, i) => <MensagemDaConversa key={i} msg={m} />)}
    </div>
  );
}

function MensagemDaConversa({ msg }: { msg: Mensagem }) {
  if (msg.papel === 'usuario') return <div className="my-2.5"><div className="bg-superficie-2 rounded px-2.5 py-2 text-forte whitespace-pre-wrap">{msg.texto}</div></div>;
  return (
    <div className="my-2.5 pl-2.5 border-l-2 border-destaque">
      {msg.partes.map((p, i) => <ParteDaResposta key={p.tipo === 'ferramenta' ? p.id : i} p={p} />)}
      {msg.rodando && <div className="text-destaque">…</div>}
    </div>
  );
}

function ParteDaResposta({ p }: { p: Parte }) {
  if (p.tipo === 'texto') return p.texto.trim() ? <Markdown texto={p.texto} /> : null;
  if (p.tipo === 'progresso') return p.texto.trim() ? <div className="text-apagado italic text-xs my-1">{p.texto.trim()}</div> : null;
  if (p.tipo === 'aviso') return <div className="text-alerta text-xs my-1">{p.texto}</div>;
  if (p.tipo === 'conselheiro') return <div className="text-apagado text-xs my-1">◆ {p.texto}</div>;
  if (p.tipo !== 'ferramenta') return null;
  const entrada = p.entrada === undefined ? null : JSON.stringify(p.entrada, null, 1);
  return (
    <details className="my-1 cartao">
      <summary className="cursor-pointer px-2 py-1 text-xs flex items-center gap-1 min-h-8">
        <Ponto estado={p.estado === 'rodando' ? 'rodando' : p.estado === 'erro' ? 'falhou' : 'ok'} /> {p.nome === 'delegar_investigacoes' ? 'multiagente' : 'local'} · {p.nome}
      </summary>
      {entrada !== null && <><div className="text-[10.5px] text-apagado px-2 py-0.5 tracking-[0.08em]">entrada</div><pre className="bloco-codigo mx-2 mb-2 max-h-60 whitespace-pre-wrap break-words">{entrada === '{}' ? '(nenhuma)' : entrada}</pre></>}
      {p.resultado !== undefined && <><div className="text-[10.5px] text-apagado px-2 py-0.5 tracking-[0.08em]">resultado</div><pre className="bloco-codigo mx-2 mb-2 max-h-60 whitespace-pre-wrap break-words">{String(p.resultado).slice(0, 1500) || '(vazio)'}</pre></>}
    </details>
  );
}

function UsoDaSessao({ sessao: s }: { sessao: SessaoAgente | null }) {
  if (!s || !Object.keys(s.uso).length) return <div className="text-apagado text-[11px] my-1.5" />;
  let total = 0;
  const partes = Object.entries(s.uso).map(([modelo, u]) => {
    total += custo(modelo, u);
    return `${MODELOS[modelo]?.nome ?? modelo}: ${milhares(u.entrada + u.cacheLeitura + u.cacheEscrita)} entrada (${milhares(u.cacheLeitura)} do cache), ${milhares(u.saida)} saída`;
  });
  return <div className="text-apagado text-[11px] my-1.5" aria-live="off">{partes.join(' · ')} · ≈ {dolares(total)}</div>;
}

function causaRaiz(relatorio: string) {
  const plano = String(relatorio ?? '').replace(/[*`>#]/g, '');
  const m = /causa raiz\s*:?\s*(.+)/i.exec(plano);
  const linha = (m ? m[1] : plano).trim().split('\n')[0] ?? '';
  return linha.length > 170 ? `${linha.slice(0, 169)}…` : linha;
}

const COR_CHIP: Record<string, string> = { metric: 'text-destaque border-destaque/40', diff: 'text-alerta border-alerta/40', deploy: 'text-bom border-bom/40' };

function Investigadores({ sessao: s, rodando: agenteRodando }: { sessao: SessaoAgente | null; rodando: boolean }) {
  const { doc } = usePainel();
  const linhas = s?.linhas ?? [];
  const agora = useAgora();
  if (!s || !linhas.length) return null;
  const rodando = linhas.some((l) => l.estado === 'rodando');
  const paginas = doc ? paginasAbertas(doc) : [];
  const decorrido = (l: (typeof linhas)[number]) => formatarDecorrido((l.fim ?? agora) - l.inicio);
  return (
    <div>
      <div className="text-[11px] tracking-[0.12em] text-apagado mt-4 mb-2">{linhas.length} INVESTIGADORES · {rodando ? 'trabalhando em paralelo' : 'rodaram em paralelo'}</div>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-2.5">
        {linhas.map((l) => {
          const pagina = paginas.find((p) => p.id === l.pagina);
          const vistos = [...new Set(l.chamadas.map((c) => `${c.tipo}|${c.rotulo}`))];
          return (
            <div key={l.id} className={`cartao border-t-[3px] ${pagina?.severidade === 'critica' ? 'border-t-critico' : 'border-t-alerta'} px-3 py-2.5 min-h-[120px] ${l.estado === 'rodando' ? '' : 'opacity-90'}`}>
              <div className="flex flex-wrap justify-between gap-x-2 items-baseline">
                <span className="font-titulo font-bold text-forte tracking-[0.04em] wrap-anywhere">{l.pagina}</span>
                <span className="text-apagado text-[11px] text-right">{pagina?.sinal ?? MODELOS[l.modelo]?.nome ?? ''}</span>
              </div>
              <div className={`text-xs mt-1 mb-1.5 flex items-center gap-1.5 ${l.estado === 'rodando' ? 'text-destaque' : 'text-bom'}`}>
                {l.estado === 'rodando'
                  ? <><Ponto estado="rodando" />investigando · <Cronometro desde={l.inicio} /></>
                  : `${l.estado === 'concluiu' ? '✓ reportou' : l.estado === 'recusou' ? '✕ recusou' : '✕ falhou'} · ${decorrido(l)}`}
              </div>
              <div className="flex flex-wrap gap-1 mt-1.5">
                {vistos.slice(0, 9).map((c) => { const [tipo, rotulo] = c.split('|'); return <span key={c} className={`chip ${COR_CHIP[tipo] ?? ''}`}>{rotulo}</span>; })}
                {vistos.length > 9 && <span className="chip text-apagado">+{vistos.length - 9}</span>}
                {!vistos.length && <span className="text-apagado text-[11px]">briefing recebido, começando…</span>}
              </div>
              {l.estado !== 'rodando' ? (
                <>
                  <div className="text-xs mt-2 text-forte"><span className="block text-[10px] tracking-[0.12em] text-bom">CAUSA RAIZ</span>{causaRaiz(l.relatorio)}</div>
                  <div className="text-apagado text-[11px] mt-1.5">{l.chamadas.length} consultas{l.uso ? ` · ${milhares(l.uso.saida)} tokens de saída` : ''}</div>
                </>
              ) : <div className="text-apagado text-[11px] mt-1.5">no próprio contexto, com as mesmas ferramentas</div>}
            </div>
          );
        })}
      </div>
      {!rodando && (
        <details className="mt-2.5">
          <summary className="cursor-pointer text-apagado py-1">relatórios completos dos investigadores</summary>
          {linhas.map((l) => <div key={l.id}><h4>{l.pagina}</h4><Markdown texto={l.relatorio || '_sem relatório_'} /></div>)}
        </details>
      )}
      <details className="mt-2.5">
        <summary className="cursor-pointer text-apagado py-1">threads · {linhas.length + 1} · agente, modelo, tempo, tokens</summary>
        <table className="border-collapse w-full text-xs">
          <thead><tr>{['thread', 'agente', 'modelo', 'situação', 'tempo', 'tokens de saída'].map((c) => <th key={c} className="text-left px-2 py-1 border-b border-borda text-apagado font-medium">{c}</th>)}</tr></thead>
          <tbody>
            <tr>{['principal', 'comandante', MODELOS[s.modeloComandante]?.nome ?? '', agenteRodando ? 'rodando' : 'ociosa', '—', s.uso[s.modeloComandante] ? milhares(s.uso[s.modeloComandante].saida) : '—'].map((c, k) => <td key={k} className="px-2 py-1 border-b border-borda">{c}</td>)}</tr>
            {linhas.map((l) => (
              <tr key={l.id}>{[l.id.slice(-6), 'investigador', MODELOS[l.modelo]?.nome ?? l.modelo ?? '', l.estado, decorrido(l), l.uso ? milhares(l.uso.saida) : '—'].map((c, k) => <td key={k} className="px-2 py-1 border-b border-borda">{c}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
