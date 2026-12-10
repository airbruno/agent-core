// Markdown seguro para as respostas do agente: vira uma árvore simples que a tela desenha com
// createElement e textContent, nunca innerHTML. Link só para https://github.com/.
// Cobre o que o agente escreve: títulos, parágrafos, listas, tabelas, citações, código e
// os destaques **negrito**, *itálico*, `código` e [link](url).

const RE_TABELA_SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
const celulas = (linha) => linha.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());

// Trechos de uma linha: [{ t: 'texto' | 'forte' | 'enfase' | 'codigo' | 'link', v, href? }]
export function trechos(texto) {
  const saida = [];
  const re = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\[[^\]]+\]\([^)\s]+\))|(\*[^*\s][^*]*\*)/g;
  let pos = 0;
  for (const m of texto.matchAll(re)) {
    if (m.index > pos) saida.push({ t: 'texto', v: texto.slice(pos, m.index) });
    const s = m[0];
    if (m[1]) saida.push({ t: 'codigo', v: s.slice(1, -1) });
    else if (m[2]) saida.push({ t: 'forte', v: s.slice(2, -2) });
    else if (m[3]) {
      const [, rotulo, href] = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(s);
      saida.push(href.startsWith('https://github.com/') ? { t: 'link', v: rotulo, href } : { t: 'texto', v: rotulo });
    } else saida.push({ t: 'enfase', v: s.slice(1, -1) });
    pos = m.index + s.length;
  }
  if (pos < texto.length) saida.push({ t: 'texto', v: texto.slice(pos) });
  return saida;
}

// Blocos: titulo { nivel, trechos } | paragrafo { trechos } | lista { ordenada, itens: [trechos] }
// | tabela { cabecalho: [trechos], linhas: [[trechos]] } | citacao { trechos } | codigo { texto } | regua
export function analisarMarkdown(texto) {
  const linhas = String(texto ?? '').replace(/\r\n/g, '\n').split('\n');
  const blocos = [];
  let i = 0;
  while (i < linhas.length) {
    const l = linhas[i];
    if (/^\s*```/.test(l)) {
      const corpo = [];
      i += 1;
      while (i < linhas.length && !/^\s*```/.test(linhas[i])) { corpo.push(linhas[i]); i += 1; }
      blocos.push({ tipo: 'codigo', texto: corpo.join('\n') });
      i += 1;
      continue;
    }
    if (!l.trim()) { i += 1; continue; }
    const titulo = /^(#{1,4})\s+(.*)$/.exec(l);
    if (titulo) { blocos.push({ tipo: 'titulo', nivel: titulo[1].length, trechos: trechos(titulo[2]) }); i += 1; continue; }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(l)) { blocos.push({ tipo: 'regua' }); i += 1; continue; }
    if (l.includes('|') && i + 1 < linhas.length && RE_TABELA_SEP.test(linhas[i + 1])) {
      const cabecalho = celulas(l).map(trechos);
      const corpo = [];
      i += 2;
      while (i < linhas.length && linhas[i].includes('|') && linhas[i].trim()) { corpo.push(celulas(linhas[i]).map(trechos)); i += 1; }
      blocos.push({ tipo: 'tabela', cabecalho, linhas: corpo });
      continue;
    }
    if (/^\s*>/.test(l)) {
      const corpo = [];
      while (i < linhas.length && /^\s*>/.test(linhas[i])) { corpo.push(linhas[i].replace(/^\s*>\s?/, '')); i += 1; }
      blocos.push({ tipo: 'citacao', trechos: trechos(corpo.join(' ')) });
      continue;
    }
    const item = /^\s*([-*+]|\d+[.)])\s+(.*)$/.exec(l);
    if (item) {
      const ordenada = /\d/.test(item[1]);
      const itens = [];
      while (i < linhas.length) {
        const m = /^\s*([-*+]|\d+[.)])\s+(.*)$/.exec(linhas[i]);
        if (m) { itens.push(m[2]); i += 1; continue; }
        if (linhas[i].trim() && /^\s{2,}/.test(linhas[i]) && itens.length) { itens[itens.length - 1] += ` ${linhas[i].trim()}`; i += 1; continue; }
        break;
      }
      blocos.push({ tipo: 'lista', ordenada, itens: itens.map(trechos) });
      continue;
    }
    const corpo = [l.trim()];
    i += 1;
    while (i < linhas.length && linhas[i].trim() && !/^\s*(```|#{1,4}\s|>|[-*+]\s|\d+[.)]\s)/.test(linhas[i])
      && !(linhas[i].includes('|') && i + 1 < linhas.length && RE_TABELA_SEP.test(linhas[i + 1]))) { corpo.push(linhas[i].trim()); i += 1; }
    blocos.push({ tipo: 'paragrafo', trechos: trechos(corpo.join(' ')) });
  }
  return blocos;
}
