// Entrada do Mission Control (Console SRE).
// Segurança: a página não abre dentro de outra (clickjacking); a CSP do index.html publicado exige
// Trusted Types, e a única política ("mc") só aceita o endereço do service worker.
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import './estilo.css';

if (window.top !== window.self) {
  document.documentElement.hidden = true;
  throw new Error('O Mission Control não abre dentro de outra página.');
}

type PoliticaTT = { createScriptURL: (u: string) => unknown };
declare global { interface Window { trustedTypes?: { createPolicy: (nome: string, regras: { createScriptURL: (u: string) => string }) => PoliticaTT } } }

function registrarServiceWorker() {
  if (!('serviceWorker' in navigator) || import.meta.env.DEV) return;
  let endereco: unknown = 'sw.js';
  try {
    const politica = window.trustedTypes?.createPolicy('mc', { createScriptURL: (u: string) => { if (u !== 'sw.js') throw new TypeError('script não permitido'); return u; } });
    if (politica) endereco = politica.createScriptURL('sw.js');
  } catch { /* sem Trusted Types */ }
  navigator.serviceWorker.register(endereco as string, { scope: './' }).catch(() => { /* sem service worker: o app funciona sem cache offline */ });
}

createRoot(document.getElementById('raiz')!).render(<StrictMode><App /></StrictMode>);
registrarServiceWorker();
