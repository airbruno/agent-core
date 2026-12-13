// Peças pequenas da tela. Segurança: texto de fora só entra como texto (o React escapa), nunca como
// HTML; link só para https://github.com/.
import { useEffect, useState, useSyncExternalStore, type ReactNode } from 'react';
import { analisarMarkdown, formatarDecorrido, type Trecho } from '../logica';

export const hora = (iso: string | number | null | undefined) => { if (iso == null) return ''; const d = new Date(iso); return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }); };
export const diaHora = (iso: string | number | null | undefined) => { if (iso == null) return ''; const d = new Date(iso); return Number.isNaN(d.getTime()) ? '' : d.toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }); };
export const dolares = (v: number) => `US$ ${v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: v < 1 ? 3 : 2 })}`;
export const milhares = (n: number) => (n >= 1e6 ? `${(n / 1e6).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} mi` : n >= 1e3 ? `${Math.round(n / 1e3)} mil` : String(n));

export function LinkGitHub({ href, children, className }: { href?: string | null; children: ReactNode; className?: string }) {
  if (typeof href === 'string' && href.startsWith('https://github.com/')) {
    return <a href={href} target="_blank" rel="noopener noreferrer" className={className}>{children}</a>;
  }
  return <span className={className}>{children}</span>;
}

// Um relógio só para todos os cronômetros: anda a cada segundo, sem pedir nada à rede.
const relogio = (() => {
  let agora = Date.now();
  const ouvintes = new Set<() => void>();
  let intervalo: ReturnType<typeof setInterval> | null = null;
  return {
    assinar(o: () => void) {
      ouvintes.add(o);
      intervalo ??= setInterval(() => { agora = Date.now(); for (const x of ouvintes) x(); }, 1000);
      return () => { ouvintes.delete(o); if (!ouvintes.size && intervalo) { clearInterval(intervalo); intervalo = null; } };
    },
    ler: () => agora,
  };
})();
export const useAgora = () => useSyncExternalStore(relogio.assinar, relogio.ler);

export function Cronometro({ desde }: { desde: string | number }) {
  const agora = useAgora();
  const t = typeof desde === 'number' ? desde : Date.parse(desde);
  return <span className="tabular-nums text-forte">{Number.isFinite(t) ? formatarDecorrido(agora - t) : ''}</span>;
}

const COR_PONTO: Record<string, string> = {
  rodando: 'bg-destaque motion-safe:animate-pisca', 'esperando-voce': 'bg-alerta', 'sem-sinal': 'bg-critico', falhou: 'bg-critico', ok: 'bg-bom',
};
export const Ponto = ({ estado }: { estado: string }) => <span aria-hidden="true" className={`dot ${COR_PONTO[estado] ?? ''}`} />;

const TOM_PILL: Record<string, string> = { ok: 'text-bom', warn: 'text-alerta', crit: 'text-critico', off: 'text-apagado' };
export const Pill = ({ tom, children, title }: { tom: 'ok' | 'warn' | 'crit' | 'off'; children: ReactNode; title?: string }) => (
  <span className={`pill ${TOM_PILL[tom]}`} title={title}>{children}</span>
);

// O contêiner em carregamento (fallback do Suspense).
export function Esqueleto({ className = '', rotulo = 'carregando' }: { className?: string; rotulo?: string }) {
  return <div role="status" aria-label={rotulo} className={`esqueleto ${className}`} />;
}

// ---------- Markdown (árvore de sre/src/markdown.mjs, desenhada só com texto) ----------

function Trechos({ trechos }: { trechos: Trecho[] }) {
  return trechos.map((t, i) => {
    if (t.t === 'forte') return <strong key={i}>{t.v}</strong>;
    if (t.t === 'enfase') return <em key={i}>{t.v}</em>;
    if (t.t === 'codigo') return <code key={i} className="bg-superficie-2 px-1 rounded-[3px]">{t.v}</code>;
    if (t.t === 'link') return <LinkGitHub key={i} href={t.href}>{t.v}</LinkGitHub>;
    return <span key={i}>{t.v}</span>;
  });
}

const TITULOS = ['h3', 'h4', 'h5', 'h6'] as const;
export function Markdown({ texto, className = '' }: { texto: string; className?: string }) {
  const blocos = analisarMarkdown(texto);
  return (
    <div className={className}>
      {blocos.map((b, i) => {
        switch (b.tipo) {
          case 'titulo': { const H = TITULOS[Math.min(b.nivel - 1, 3)] ?? 'h6'; return <H key={i} className="text-[13px] mt-2.5 mb-1"><Trechos trechos={b.trechos} /></H>; }
          case 'paragrafo': return <p key={i} className="my-1.5"><Trechos trechos={b.trechos} /></p>;
          case 'citacao': return <blockquote key={i} className="my-2 px-2.5 py-1.5 border-l-[3px] border-bom bg-bom/5 text-forte"><Trechos trechos={b.trechos} /></blockquote>;
          case 'codigo': return <pre key={i} className="bloco-codigo">{b.texto}</pre>;
          case 'regua': return <hr key={i} />;
          case 'lista': {
            const L = b.ordenada ? 'ol' : 'ul';
            return <L key={i} className={`my-1.5 pl-5 ${b.ordenada ? 'list-decimal' : 'list-disc'}`}>{b.itens.map((item, k) => <li key={k}><Trechos trechos={item} /></li>)}</L>;
          }
          case 'tabela': return (
            <div key={i} className="overflow-auto">
              <table className="border-collapse text-xs my-1.5">
                <thead><tr>{b.cabecalho.map((c, k) => <th key={k} className="border border-borda-forte px-2 py-1 text-left align-top bg-superficie-2"><Trechos trechos={c} /></th>)}</tr></thead>
                <tbody>{b.linhas.map((l, k) => <tr key={k}>{l.map((c, j) => <td key={j} className="border border-borda-forte px-2 py-1 text-left align-top"><Trechos trechos={c} /></td>)}</tr>)}</tbody>
              </table>
            </div>
          );
          default: return null;
        }
      })}
    </div>
  );
}

// Um link de download de um texto (relatório do agente), com o endereço do blob liberado ao sair.
export function Download({ nome, texto }: { nome: string; texto: string }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const u = URL.createObjectURL(new Blob([texto], { type: 'text/markdown;charset=utf-8' }));
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [texto]);
  if (!url) return null;
  return <a href={url} download={nome} className="block text-center bg-destaque text-fundo rounded p-2 no-underline font-semibold">⤓ {nome} · {Math.max(1, Math.round(texto.length / 1024))} KB</a>;
}
