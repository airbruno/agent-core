// Configurações: a chave da Anthropic e os modelos do agente, o token do GitHub e a leitura.
// Os campos que eram só do painel clássico (janela, intervalo, vault, CI externo, bots, GraphQL)
// vieram para cá quando ele saiu.
import { useEffect, useRef, useState } from 'react';
import { MODELOS, MODOS_COMANDANTE, PERIODOS, chaveValida } from '../logica';
import { CHAVES, INTERVALOS, guardado, guardar, esquecer, dono, dias, modoComandante, modeloInvestigador } from '../armazenamento';
import { apagarCache, novaFonte, carregar } from '../painel';
import { apagarChaveESessoes, avisarMudanca } from '../agente';

type Campos = {
  chave: string; modo: string; investigador: string; token: string; dono: string; repos: string;
  dias: string; intervalo: string; vault: string; ciExterno: string; bots: string; graphql: boolean;
};

const lerCampos = (): Campos => ({
  chave: guardado(CHAVES.chave) ?? '', modo: modoComandante(), investigador: modeloInvestigador(), token: guardado(CHAVES.token) ?? '',
  dono: dono(), repos: guardado(CHAVES.repos) ?? '', dias: String(dias()), intervalo: String(INTERVALOS.includes(Number(guardado(CHAVES.intervalo))) ? Number(guardado(CHAVES.intervalo)) : 30),
  vault: guardado(CHAVES.vault) ?? '', ciExterno: guardado(CHAVES.ciExterno) ?? '', bots: guardado(CHAVES.bots) ?? '', graphql: guardado(CHAVES.graphql) === '1',
});

// Mudou algum destes: a leitura recomeça do zero (fonte nova, cache apagado).
const DA_LEITURA: (keyof Campos)[] = ['token', 'dono', 'repos', 'dias', 'vault', 'ciExterno', 'bots', 'graphql'];

export function Configuracoes({ aberto, aoFechar }: { aberto: boolean; aoFechar: () => void }) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [c, setC] = useState<Campos>(lerCampos);
  const [erro, setErro] = useState('');
  useEffect(() => {
    const d = dialogo.current;
    if (!d) return;
    if (aberto && !d.open) { setC(lerCampos()); setErro(''); d.showModal(); }
    if (!aberto && d.open) d.close();
  }, [aberto]);
  const muda = <K extends keyof Campos>(k: K) => (v: Campos[K]) => setC((x) => ({ ...x, [k]: v }));
  const texto = (k: keyof Campos) => ({ value: String(c[k]), onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => muda(k)(e.target.value as never) });

  function salvar(e: React.FormEvent) {
    e.preventDefault();
    const chave = c.chave.trim();
    const token = c.token.trim();
    if (chave && !chaveValida(chave)) { setErro('A chave da Anthropic começa com sk-ant-.'); return; }
    if (token && !token.startsWith('github_pat_')) { setErro('Use um token fine-grained do GitHub (começa com github_pat_), só leitura.'); return; }
    const antes = lerCampos();
    const novo = { ...c, chave, token, dono: c.dono.trim(), repos: c.repos.trim(), vault: c.vault.trim(), ciExterno: c.ciExterno.trim(), bots: c.bots.trim() };
    const leituraMudou = DA_LEITURA.some((k) => String(novo[k]) !== String(antes[k]));
    if (chave) guardar(CHAVES.chave, chave); else esquecer(CHAVES.chave);
    guardar(CHAVES.modo, novo.modo);
    guardar(CHAVES.investigador, novo.investigador);
    if (token) guardar(CHAVES.token, token); else esquecer(CHAVES.token);
    if (novo.dono) guardar(CHAVES.dono, novo.dono);
    guardar(CHAVES.repos, novo.repos);
    guardar(CHAVES.dias, novo.dias);
    guardar(CHAVES.intervalo, novo.intervalo);
    guardar(CHAVES.vault, novo.vault);
    guardar(CHAVES.ciExterno, novo.ciExterno);
    guardar(CHAVES.bots, novo.bots);
    if (novo.graphql) guardar(CHAVES.graphql, '1'); else esquecer(CHAVES.graphql);
    aoFechar();
    if (leituraMudou) { apagarCache(); novaFonte(); carregar({ completo: true }); }
    avisarMudanca();
  }

  async function apagar() {
    await apagarChaveESessoes();
    aoFechar();
  }

  const rotulo = 'text-xs text-apagado mt-1.5';
  const ajuda = 'text-[11px] text-apagado mt-1';
  const grupo = 'border border-borda rounded mb-3 px-3 py-2.5 flex flex-col gap-1';
  return (
    <dialog ref={dialogo} aria-labelledby="titulo-config" onClose={aoFechar}
      className="bg-superficie text-texto border border-borda-forte rounded-md max-w-[min(560px,94vw)] w-full px-5 py-[18px] m-auto">
      <form onSubmit={salvar} noValidate>
        <h2 id="titulo-config" className="mt-0 text-lg mb-3">Configurações</h2>
        <fieldset className={grupo}>
          <legend className="text-forte px-1.5">Agente SRE</legend>
          <label className={rotulo} htmlFor="campo-chave">Chave da API da Anthropic</label>
          <input id="campo-chave" type="password" autoComplete="off" spellCheck={false} placeholder="sk-ant-…" {...texto('chave')} />
          <p className={ajuda}>Fica só neste aparelho (localStorage) e vai só no cabeçalho dos pedidos a api.anthropic.com. Use uma chave de um workspace com limite de gasto.</p>
          <label className={rotulo} htmlFor="campo-modo">Comandante</label>
          <select id="campo-modo" {...texto('modo')}>{Object.entries(MODOS_COMANDANTE).map(([id, m]) => <option key={id} value={id}>{m.nome}</option>)}</select>
          <p className={ajuda}>Opus 5.5 (padrão), Sonnet 5.5 e Haiku 5.5: o comandante é esse modelo sozinho. Sonnet 5.5 com conselheiro Opus 5.5: o Sonnet comanda e pode consultar o Opus uma vez por pedido (ferramenta advisor, em beta), depois de juntar as evidências; o conselho do Opus é criptografado e só o Sonnet o lê. Para comparar os modos, rode <code>node sre/checar.mjs</code>. Vale para as sessões novas.</p>
          <label className={rotulo} htmlFor="campo-investigador">Modelo dos investigadores</label>
          <select id="campo-investigador" {...texto('investigador')}>{Object.entries(MODELOS).map(([m, info]) => <option key={m} value={m}>{info.nome} · US$ {info.entrada}/{info.saida} por mi</option>)}</select>
        </fieldset>

        <fieldset className={grupo}>
          <legend className="text-forte px-1.5">GitHub</legend>
          <label className={rotulo} htmlFor="campo-token">Token fine-grained, só leitura</label>
          <input id="campo-token" type="password" autoComplete="off" spellCheck={false} placeholder="github_pat_…" {...texto('token')} />
          <p className={ajuda}>Permissões de leitura: Issues, Pull requests, Actions e Metadata (Checks, se o GitHub oferecer), com acesso aos repositórios dos projetos e ao vault, e validade curta. Contents: read só é preciso para ler o config.md; sem ela, liste os repositórios. Fica só neste aparelho. Sem token, o console mostra os dados de exemplo.</p>
          <label className={rotulo} htmlFor="campo-dono">Dono dos repositórios</label>
          <input id="campo-dono" type="text" autoComplete="off" spellCheck={false} {...texto('dono')} />
          <label className={rotulo} htmlFor="campo-repos">Repositórios (opcional, separados por vírgula)</label>
          <input id="campo-repos" type="text" autoComplete="off" spellCheck={false} placeholder="logbook, jarvis" {...texto('repos')} />
          <p className={ajuda}>Vazio: o console descobre os repositórios do dono que têm config.md com versao-agent-core (exige Contents: read).</p>
          <div className="flex gap-3 flex-wrap">
            <label className={`${rotulo} flex flex-col gap-1`}>Janela
              <select className="text-[13px]" {...texto('dias')}>{PERIODOS.map((n) => <option key={n} value={n}>{n} dias</option>)}</select>
            </label>
            <label className={`${rotulo} flex flex-col gap-1`}>Atualizar a cada
              <select className="text-[13px]" {...texto('intervalo')}>{INTERVALOS.map((n) => <option key={n} value={n}>{n} segundos</option>)}</select>
            </label>
          </div>
          <details className="mt-2">
            <summary className="cursor-pointer text-apagado py-1">Avançado</summary>
            <div className="flex flex-col gap-1">
              <label className={rotulo} htmlFor="campo-vault">Repositório do vault</label>
              <input id="campo-vault" type="text" autoComplete="off" spellCheck={false} placeholder="knowledge-vault" {...texto('vault')} />
              <p className={ajuda}>Só vale quando o token não lê o config.md.</p>
              <label className={rotulo} htmlFor="campo-ciexterno">Repositórios com CI externo</label>
              <input id="campo-ciexterno" type="text" autoComplete="off" spellCheck={false} placeholder="logbook" {...texto('ciExterno')} />
              <p className={ajuda}>Só vale quando o token não lê o config.md.</p>
              <label className={rotulo} htmlFor="campo-bots">Contas de bot dos agentes</label>
              <input id="campo-bots" type="text" autoComplete="off" spellCheck={false} placeholder="claude[bot]" {...texto('bots')} />
              <p className={ajuda}>Em repositório público, só os marcadores destas contas (e de quem tem papel no repositório) contam. Vazio: qualquer conta [bot].</p>
              <label className="flex gap-2 items-start text-xs mt-2">
                <input type="checkbox" className="min-h-0 mt-0.5" checked={c.graphql} onChange={(e) => muda('graphql')(e.target.checked)} />
                <span>Primeira leitura pela API GraphQL (experimental): mais rápida em conexão lenta quando o aparelho ainda não tem cache. Se falhar, o console volta sozinho para a leitura normal.</span>
              </label>
            </div>
          </details>
        </fieldset>
        <p role="alert" className="text-critico min-h-4">{erro}</p>
        <div className="flex flex-wrap gap-2">
          <button type="submit" className="botao">Salvar</button>
          <button type="button" className="botao-sec" onClick={aoFechar}>Cancelar</button>
          <button type="button" className="botao-perigo" onClick={apagar}>Apagar a chave, as sessões e o caderno</button>
        </div>
      </form>
    </dialog>
  );
}
