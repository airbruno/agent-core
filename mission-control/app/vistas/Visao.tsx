// Visão geral: páginas abertas, os indicadores, o estado de cada projeto, os agentes rodando agora
// e os incidentes resolvidos. Cada bloco espera só o dado de que precisa: o de um projeto aparece
// quando o projeto chega; os indicadores gerais, quando chega o último.
import { Suspense } from 'react';
import {
  calcularTendencia, estadoDosProjetos, formatarValor, incidentesResolvidos, nomeDoAgente, paginasAbertas, perguntaDoIncidente,
  type Doc, type Incidente, type Sessao,
} from '../logica';
import { usePainel } from '../painel';
import { Cronometro, Esqueleto, LinkGitHub, Pill, Ponto, diaHora, hora, milhares } from '../componentes/base';
import { GraficoDeFundo } from '../componentes/GraficoDeFundo';
import { DEFS, Esperar, FaixaDePaginas, SemDados, TituloVista, metricaDe } from './comum';

const KPIS = [
  { id: 'ciclo-tarefa', rotulo: 'CICLO DA TAREFA' },
  { id: 'espera-pelo-dono', rotulo: 'ESPERA POR VOCÊ' },
  { id: 'taxa-falha-ci', rotulo: 'FALHA DO CI' },
  { id: 'aprovados-de-primeira', rotulo: 'APROVADOS DE 1ª' },
];

export function Visao({ aoPerguntar }: { aoPerguntar: (texto: string) => void }) {
  const { doc, pendentes, carga } = usePainel();
  const paginas = doc ? paginasAbertas(doc) : [];
  const lendo = !doc || pendentes.length > 0;
  return (
    <>
      <TituloVista>
        {paginas.length ? `ON-CALL · ${paginas.length} ${paginas.length === 1 ? 'PÁGINA ABERTA' : 'PÁGINAS ABERTAS'}` : lendo ? 'ON-CALL · LENDO…' : 'ON-CALL · TUDO CALMO'}
      </TituloVista>
      <FaixaDePaginas />

      <div className="grid grid-cols-2 gap-2.5 mt-4 mb-2">
        {KPIS.map((k) => (
          <Suspense key={k.id} fallback={<CartaoKpi rotulo={k.rotulo}><Esqueleto className="h-8 w-28 my-0.5" rotulo={`lendo ${k.rotulo.toLowerCase()}`} /><Esqueleto className="h-3.5 w-20 mt-1" /></CartaoKpi>}>
            <Esperar recurso={carga.geral}>{(geral) => <Kpi doc={geral} id={k.id} rotulo={k.rotulo} />}</Esperar>
          </Suspense>
        ))}
      </div>

      <div className="my-2.5">
        <Suspense fallback={<span className="inline-flex gap-1"><Esqueleto className="h-5 w-24 rounded-full!" /><Esqueleto className="h-5 w-24 rounded-full!" /></span>}>
          <Esperar recurso={carga.ids}>
            {(ids) => ids.map((id) => (
              <Suspense key={id} fallback={<span className="pill text-apagado border-dashed motion-safe:animate-brilho">{id} · lendo</span>}>
                <Esperar recurso={carga.projetos.get(id) ?? carga.geral}>{(d) => <PilulaDoProjeto doc={d} id={id} />}</Esperar>
              </Suspense>
            ))}
          </Esperar>
        </Suspense>
      </div>

      <h2 className="subtitulo">AGENTES AGORA</h2>
      <AgentesAgora />

      <Suspense fallback={<><h2 className="subtitulo">INCIDENTES</h2><Esqueleto className="h-24" rotulo="lendo os incidentes" /></>}>
        <Esperar recurso={carga.geral}>{(geral) => (geral ? <Incidentes doc={geral} aoPerguntar={aoPerguntar} /> : <SemDados doc={geral} />)}</Esperar>
      </Suspense>
    </>
  );
}

function CartaoKpi({ rotulo, children, fundo }: { rotulo: string; children: React.ReactNode; fundo?: React.ReactNode }) {
  return (
    <div className="cartao relative overflow-hidden px-3.5 py-3">
      {fundo}
      <div className="relative">
        <div className="rotulo-kpi">{rotulo}</div>
        {children}
      </div>
    </div>
  );
}

const TOM: Record<string, string> = { ok: 'text-bom', bom: 'text-bom', atencao: 'text-alerta', ruim: 'text-critico', erro: 'text-critico', neutro: 'text-apagado' };

function Kpi({ doc, id, rotulo }: { doc: Doc | null; id: string; rotulo: string }) {
  const m = doc ? metricaDe(doc.escopos.geral, id) : null;
  const def = DEFS.get(id)!;
  const t = m ? calcularTendencia(m.valor, m.anterior, def.melhor, doc?.periodo.dias ?? 7) : null;
  // Métrica de tempo: o valor é o p50, e o p90 vem logo abaixo; a cor de cada um é a da linha no fundo.
  const temP90 = m?.p90 !== undefined && m?.p90 !== null;
  return (
    <CartaoKpi rotulo={rotulo} fundo={m ? <GraficoDeFundo p50={m.serie} p90={temP90 ? m.serieP90 : null} /> : null}>
      <div className="flex items-baseline gap-2">
        <span className="font-titulo text-[26px] max-[900px]:text-[22px] text-forte tabular-nums">{m ? formatarValor(def.unidade, m.valor) : 'sem dados'}</span>
        {temP90 && <span className="text-[11px] text-destaque tracking-[0.08em]">p50</span>}
      </div>
      {temP90 && (
        <div className="text-xs text-alerta tabular-nums">
          <span className="inline-block w-3 border-t border-dashed border-alerta align-middle mr-1.5" aria-hidden="true" />p90 {formatarValor(def.unidade, m!.p90 ?? null)}
        </div>
      )}
      <div className={`text-xs min-h-[18px] ${t ? TOM[t.tom] ?? '' : ''}`}>{t ? `${t.texto}${temP90 ? ' (p50)' : ''}` : ' '}</div>
    </CartaoKpi>
  );
}

function PilulaDoProjeto({ doc, id }: { doc: Doc | null; id: string }) {
  const p = doc ? estadoDosProjetos(doc).find((x) => x.id === id) : null;
  if (!p) return <Pill tom="off" title="não consegui ler este projeto">{id} · sem leitura</Pill>;
  return (
    <Pill tom={p.tom === 'critico' ? 'crit' : p.tom === 'atencao' ? 'warn' : 'ok'} title={p.paginas ? `${p.paginas} página(s) aberta(s)` : 'sem página aberta'}>
      {p.nome}{p.versao ? ` · ${p.versao}` : ''}
    </Pill>
  );
}

// ---------- Agentes agora ----------

const ROTULO_SITUACAO: Record<string, string> = { rodando: 'rodando', 'esperando-voce': 'esperando você', 'sem-sinal': 'sem sinal', ocioso: 'ocioso' };

function AgentesAgora() {
  const { aoVivo, exemplo, doc } = usePainel();
  const ativas = aoVivo.filter((s) => s.situacao !== 'encerrada');
  if (!doc && !ativas.length) return <div className="grid grid-cols-[repeat(auto-fill,minmax(230px,1fr))] gap-2.5"><Esqueleto className="h-[120px]" rotulo="lendo o canal ao vivo" /></div>;
  if (!ativas.length) {
    return (
      <div className="text-apagado border border-dashed border-borda-forte rounded p-3.5">
        {exemplo ? 'Sem sessões de exemplo.' : 'Nenhuma sessão publicando agora. As sessões aparecem aqui quando o projeto tem "ao-vivo: sim" no config.md (canal ao vivo do agent-core).'}
      </div>
    );
  }
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(230px,1fr))] gap-2.5">
      {ativas.slice(0, 9).map((s) => <FaixaDeSessao key={`${s.projeto}-${s.sessao}`} s={s} />)}
    </div>
  );
}

function FaixaDeSessao({ s }: { s: Sessao }) {
  const topo = s.situacao === 'rodando' ? 'border-t-destaque' : s.situacao === 'esperando-voce' ? 'border-t-alerta' : 'border-t-destaque opacity-90';
  const agentes = s.agentes.filter((a) => a.estado === 'rodando');
  const feitos = s.agentes.length - agentes.length;
  const pe = [
    s.ultima ? `última: ${s.ultima.ferramenta}${s.ultima.agente ? ` (${nomeDoAgente(s.ultima.agente)})` : ''} às ${hora(s.ultima.quando)}` : null,
    s.tokens ? `${milhares(s.tokens.saida)} tokens de saída` : null,
    s.falhas ? `${s.falhas} falha(s)` : null,
  ].filter(Boolean).join(' · ');
  return (
    <div className={`cartao border-t-[3px] ${topo} px-3 py-2.5 min-h-[120px]`}>
      <div className="flex flex-wrap justify-between gap-x-2 gap-y-0.5 items-baseline">
        <span className="font-titulo font-bold text-forte tracking-[0.04em] wrap-anywhere">{s.papel === 'orquestrador' ? `ORQUESTRADOR${s.feature ? ` #${s.feature}` : ''}` : 'SESSÃO'}</span>
        <span className="text-apagado text-[11px] text-right">{s.projeto} · {s.sessao.slice(0, 6)} · {s.maquina}</span>
      </div>
      <div className="text-xs text-destaque mt-1 mb-1.5 flex items-center gap-1.5">
        <Ponto estado={s.situacao} />{ROTULO_SITUACAO[s.situacao] ?? s.situacao} · <Cronometro desde={s.inicio} />
      </div>
      {s.motivo && <div className="text-alerta text-xs mb-1">{s.motivo}</div>}
      {agentes.map((a, i) => (
        <div key={i} className="flex items-center gap-1.5 flex-wrap text-xs py-0.5 border-t border-dashed border-borda">
          <Ponto estado="rodando" /><strong className="text-forte">{nomeDoAgente(a.agente)}</strong>
          <span className="text-apagado">{a.descricao ?? a.alvo ?? ''}</span>
          <span className="ml-auto"><Cronometro desde={a.inicio} /></span>
          {a.ultimaFerramenta && <span className="chip text-destaque border-destaque/40">{a.ultimaFerramenta}</span>}
        </div>
      ))}
      <div className="flex flex-wrap gap-1 mt-1.5">
        {s.ferramentas.slice(0, 6).map(([nome, n]) => <span key={nome} className="chip">{nome} {n}</span>)}
        {feitos > 0 && <span className="chip text-apagado">{feitos} agente(s) concluído(s)</span>}
      </div>
      {pe && <div className="text-apagado text-[11px] mt-1.5">{pe}</div>}
    </div>
  );
}

// ---------- Incidentes resolvidos ----------

const VISIVEIS = 6;
const ROTULO_TIPO: Record<string, string> = { 'tarefa-bloqueada': 'BLOQUEIO', 'prova-falhou': 'PROVA' };
const COR_TIPO: Record<string, string> = { 'tarefa-bloqueada': 'text-alerta', 'prova-falhou': 'text-critico' };
const BORDA_TIPO: Record<string, string> = { 'tarefa-bloqueada': 'border-l-alerta', 'prova-falhou': 'border-l-critico' };
const horasLegiveis = (h: number | null) => (h === null ? '–' : formatarValor('horas', h));

function Incidentes({ doc, aoPerguntar }: { doc: Doc; aoPerguntar: (texto: string) => void }) {
  const { itens, resumo } = incidentesResolvidos(doc);
  const linha = (i: Incidente) => (
    <li key={`${i.projeto}-${i.titulo}-${i.fim}`} className={`grid grid-cols-[minmax(0,1fr)_auto] max-[900px]:grid-cols-1 gap-x-3 gap-y-1 items-center cartao border-l-4 ${BORDA_TIPO[i.tipo] ?? 'border-l-apagado'} px-3.5 py-2.5 my-1.5`}>
      <div className="min-w-0">
        <span className={`inline-block text-[10px] font-bold tracking-[0.12em] px-2 py-px rounded-xs mr-2.5 border border-current ${COR_TIPO[i.tipo] ?? 'text-apagado'}`}>{ROTULO_TIPO[i.tipo] ?? i.tipo.toUpperCase()}</span>
        <LinkGitHub href={i.link} className="font-titulo text-sm font-semibold text-forte no-underline hover:underline wrap-anywhere">{i.projeto} · {i.titulo}</LinkGitHub>
      </div>
      <button type="button" className="botao-sec col-start-2 row-span-2 max-[900px]:col-start-1 max-[900px]:row-span-1 max-[900px]:justify-self-start min-h-11" title="Pedir ao Agente SRE a causa raiz deste incidente" onClick={() => aoPerguntar(perguntaDoIncidente(i))}>Causa raiz</button>
      <div className="col-start-1 text-apagado text-xs">{i.detalhe ? `${i.detalhe} · ` : ''}resolvido {diaHora(i.fim)} · durou {horasLegiveis(i.horas)}</div>
    </li>
  );
  return (
    <section aria-labelledby="titulo-incidentes" className="mt-2">
      <h2 id="titulo-incidentes" className="subtitulo">INCIDENTES · {resumo.total} {resumo.total === 1 ? 'RESOLVIDO' : 'RESOLVIDOS'}{resumo.dias ? ` EM ${resumo.dias} DIAS` : ''}</h2>
      {!itens.length ? (
        <div className="border border-borda border-l-[6px] border-l-bom px-4 py-3 rounded text-apagado">Nenhum incidente resolvido no período.</div>
      ) : (
        <>
          <div className="grid grid-cols-3 gap-2.5 mt-4 mb-2">
            {([['RESOLVIDOS', String(resumo.total)], ['MTTR (MEDIANA)', horasLegiveis(resumo.mttrHoras)], ['O MAIS LONGO', horasLegiveis(resumo.maisLongoHoras)]] as const).map(([r, v]) => (
              <CartaoKpi key={r} rotulo={r}><div className="font-titulo text-[26px] max-[900px]:text-xl text-forte tabular-nums">{v}</div></CartaoKpi>
            ))}
          </div>
          <div className="my-2.5">{resumo.porProjeto.map((p) => <Pill key={p.id} tom="off">{p.id} · {p.n}</Pill>)}</div>
          <ul className="list-none mt-2 p-0">{itens.slice(0, VISIVEIS).map(linha)}</ul>
          {itens.length > VISIVEIS && (
            <details>
              <summary className="cursor-pointer text-apagado text-xs py-2 min-h-11 flex items-center">Mais {itens.length - VISIVEIS}</summary>
              <ul className="list-none mt-2 p-0">{itens.slice(VISIVEIS).map(linha)}</ul>
            </details>
          )}
        </>
      )}
    </section>
  );
}
