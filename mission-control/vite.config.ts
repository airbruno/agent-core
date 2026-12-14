// Build do Mission Control (Console SRE): Vite + React + TypeScript + Tailwind.
// O plugin `missionControl` faz o que a página estática fazia à mão:
// - põe a CSP (com Trusted Types) no index.html publicado (no `vite dev` ela ficaria no caminho do recarregamento);
// - copia o documento de exemplo, que os testes também leem em exemplo/;
// - gera o sw.js com a lista dos arquivos do build e uma versão por publicação.
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

const CSP = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self'",
  "font-src 'self'",
  "img-src 'self' data: blob:",
  "connect-src 'self' https://api.github.com https://api.anthropic.com",
  "manifest-src 'self'",
  "worker-src 'self'",
  "base-uri 'none'",
  "form-action 'none'",
  "object-src 'none'",
  "require-trusted-types-for 'script'",
  'trusted-types mc',
].join('; ');

// Arquivos de public/ que o service worker guarda (os de sre/ são só o redirecionamento antigo).
const PUBLICOS = ['manifest.webmanifest', 'fontes/space-grotesk.woff2', 'icones/icone.svg', 'icones/icone-180.png', 'icones/icone-192.png'];

function missionControl(): Plugin {
  return {
    name: 'mission-control',
    apply: 'build',
    transformIndexHtml: {
      order: 'pre',
      handler: (html) => html.replace('<meta charset="utf-8">', `<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="${CSP}">`),
    },
    generateBundle(_opcoes, pacote) {
      this.emitFile({ type: 'asset', fileName: 'exemplo/metricas.json', source: readFileSync(new URL('./exemplo/metricas.json', import.meta.url)) });
      const doBuild = Object.keys(pacote).filter((f) => !f.endsWith('.map')).sort();
      const arquivos = ['./', ...doBuild.filter((f) => f !== 'index.html'), 'index.html', ...PUBLICOS];
      const resumo = createHash('sha256').update(doBuild.join('\n')).digest('hex').slice(0, 12);
      const versao = `mc-${(process.env.GITHUB_SHA ?? '').slice(0, 12) || resumo}`;
      const modelo = readFileSync(new URL('./app/sw.modelo.js', import.meta.url), 'utf8');
      this.emitFile({ type: 'asset', fileName: 'sw.js', source: modelo.replace("'__VERSAO__'", JSON.stringify(versao)).replace('[/* __ARQUIVOS__ */]', JSON.stringify(arquivos, null, 1)) });
    },
  };
}

export default defineConfig({
  base: './',
  plugins: [react(), tailwindcss(), missionControl()],
  build: { target: 'es2022', sourcemap: false, assetsInlineLimit: 0 },
});
