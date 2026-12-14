// Memória: o vault da equipe (só leitura, do GitHub) e o caderno do agente (neste aparelho).
import { useEffect, useState } from 'react';
import { notaDoVault, notasDoVault } from '../logica';
import { usePainel } from '../painel';
import { useAgente } from '../agente';
import { caderno, vault } from '../armazenamento';
import { Esqueleto, Markdown, diaHora } from '../componentes/base';
import { FaixaDePaginas, TituloVista } from './comum';

type EstadoVault = { notas: { caminho: string; bytes: number }[]; erro: string | null } | null;

export function Memoria() {
  const { gh } = usePainel();
  const { cadernoVersao } = useAgente();
  const [lido, setLido] = useState<EstadoVault>(null);
  const [rodada, setRodada] = useState(0);
  useEffect(() => {
    if (!gh) return;
    let vivo = true;
    setLido(null);
    notasDoVault(gh, vault())
      .then((notas) => { if (vivo) setLido({ notas: notas ?? [], erro: notas ? null : 'Vault fora do alcance do token.' }); })
      .catch((e: Error) => { if (vivo) setLido({ notas: [], erro: e.message }); });
    return () => { vivo = false; };
  }, [gh, rodada]);

  const notas = caderno.listar();
  const versoes = caderno.dados().versoes;
  void cadernoVersao; // redesenha quando o agente grava no caderno

  return (
    <>
      <TituloVista>MEMÓRIA</TituloVista>
      <FaixaDePaginas compacta />
      <button type="button" className="botao-sec" onClick={() => setRodada((r) => r + 1)}>Atualizar</button>

      <h2 className="subtitulo">MEMÓRIA DA EQUIPE · VAULT</h2>
      <p className="legenda-vista">{vault()} · só leitura · o agente lê antes de investigar.</p>
      {!gh ? <p className="legenda-vista">Sem token do GitHub: o vault aparece quando o painel estiver ao vivo.</p>
        : !lido ? <div className="flex flex-col gap-1.5">{[0, 1, 2].map((i) => <Esqueleto key={i} className="h-9" rotulo="lendo o vault" />)}</div>
        : lido.erro ? <p className="legenda-vista text-critico">{lido.erro}</p>
        : !lido.notas.length ? <p className="legenda-vista">vazio</p>
        : lido.notas.slice(0, 200).map((n) => <NotaDoVault key={n.caminho} caminho={n.caminho} bytes={n.bytes} />)}

      <h2 className="subtitulo">CADERNO DO AGENTE</h2>
      <p className="legenda-vista">Leitura e escrita · fica só neste aparelho · o agente anota aqui quando uma investigação termina.</p>
      {!notas.length && <p className="legenda-vista">vazio</p>}
      {notas.map((n) => (
        <details key={n.caminho} className="cartao my-1.5">
          <summary className="px-3 py-2 cursor-pointer min-h-9">{n.caminho} · {n.conteudo.length} caracteres · {diaHora(n.atualizada)}</summary>
          <Markdown texto={n.conteudo} className="px-3.5 pb-3 pt-1" />
        </details>
      ))}
      {versoes.length > 0 && (
        <details className="cartao my-1.5">
          <summary className="px-3 py-2 cursor-pointer min-h-9">histórico de versões · {versoes.length}</summary>
          <table className="border-collapse w-full text-xs">
            <thead><tr>{['quando', 'operação', 'caminho', 'sessão'].map((c) => <th key={c} className="text-left px-2 py-1 border-b border-borda text-apagado font-medium">{c}</th>)}</tr></thead>
            <tbody>
              {versoes.map((v, i) => (
                <tr key={i}>{[diaHora(v.quando), v.operacao, v.caminho, (v.sessao ?? '').slice(-6)].map((c, k) => <td key={k} className="text-left px-2 py-1 border-b border-borda">{c}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </>
  );
}

// A nota só é lida quando aberta.
function NotaDoVault({ caminho, bytes }: { caminho: string; bytes: number }) {
  const { gh } = usePainel();
  const [aberta, setAberta] = useState(false);
  const [texto, setTexto] = useState<string | null>(null);
  useEffect(() => {
    if (!aberta || texto !== null) return;
    let vivo = true;
    notaDoVault(gh, vault(), caminho).then((t) => { if (vivo) setTexto(t ?? '(nota não encontrada)'); }).catch((e: Error) => { if (vivo) setTexto(e.message); });
    return () => { vivo = false; };
  }, [aberta, texto, gh, caminho]);
  return (
    <details className="cartao my-1.5" onToggle={(e) => setAberta((e.target as HTMLDetailsElement).open)}>
      <summary className="px-3 py-2 cursor-pointer min-h-9">{caminho} · {bytes} bytes</summary>
      {aberta && (texto === null ? <Esqueleto className="h-16 mx-3.5 mb-3" rotulo="lendo a nota" /> : <Markdown texto={texto} className="px-3.5 pb-3 pt-1" />)}
    </details>
  );
}
