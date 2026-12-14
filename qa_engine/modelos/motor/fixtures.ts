// qa-engine: use este "test" nos testes da PBI. Ele restaura o sessionStorage do perfil
// e expõe "perfil" (nome do perfil em execução). Copiado por "qa setup"; não editar aqui.
//
// Evidência legível (qa.config.yaml, evidencias: ritmo_ms, pausa_final_ms, legenda), só ao rodar testes:
// - ritmo: cada ação do navegador espera ritmo_ms (slowMo), para o vídeo dar para acompanhar;
// - legenda: faixa no rodapé com PBI, caso e perfil (em shadow DOM fechado: locator nenhum enxerga);
// - estado final: ao terminar o caso, tira um print (vai para o PDF) e segura a tela pausa_final_ms.
import * as fs from 'fs';
import { test as base, expect } from '@playwright/test';
import { perfilAtual, sessionStorageSalvo } from './sessao';

type Evidencia = { ritmo_ms: number; pausa_final_ms: number; legenda: boolean };
const RUN = JSON.parse(process.env.QA_RUN ?? '{}') as { modo?: string; pbi?: string; evidencias?: Partial<Evidencia> };
const EV: Evidencia = { ritmo_ms: 0, pausa_final_ms: 0, legenda: false, ...(RUN.evidencias ?? {}) };
const GRAVANDO = RUN.modo === 'testes';

export const test = base.extend<{ perfil: string }>({
  launchOptions: [
    async ({ launchOptions }, use) => {
      await use(GRAVANDO && EV.ritmo_ms > 0 ? { ...launchOptions, slowMo: EV.ritmo_ms } : launchOptions);
    },
    { scope: 'worker' },
  ] as never,
  perfil: async ({}, use, info) => {
    await use(perfilAtual(info));
  },
  context: async ({ context }, use, info) => {
    const salvo = sessionStorageSalvo(perfilAtual(info));
    for (const { origin, itens } of salvo) {
      await context.addInitScript(
        ({ origin, itens }) => {
          if (location.origin !== origin) return;
          const dados = JSON.parse(itens) as Record<string, string>;
          for (const [k, v] of Object.entries(dados)) {
            if (sessionStorage.getItem(k) === null) sessionStorage.setItem(k, v);
          }
        },
        { origin, itens },
      );
    }
    if (GRAVANDO && EV.legenda) {
      const texto = [RUN.pbi ? `PBI ${RUN.pbi}` : '', info.title, `perfil ${perfilAtual(info)}`].filter(Boolean).join('  ·  ');
      await context.addInitScript((texto: string) => {
        const por = () => {
          if (!document.documentElement || document.getElementById('qa-legenda')) return;
          const host = document.createElement('div');
          host.id = 'qa-legenda';
          host.setAttribute('aria-hidden', 'true');
          host.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:2147483647;pointer-events:none';
          const raiz = host.attachShadow({ mode: 'closed' });
          const faixa = document.createElement('div');
          faixa.textContent = texto;
          faixa.style.cssText = 'background:rgba(20,26,46,.85);color:#fff;font:600 15px/1.4 system-ui,sans-serif;' +
            'padding:6px 14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis';
          raiz.appendChild(faixa);
          document.documentElement.appendChild(host);
        };
        por();
        document.addEventListener('DOMContentLoaded', por);
        setInterval(por, 1000);
      }, texto);
    }
    await use(context);
  },
  page: async ({ page }, use, info) => {
    // o ritmo deixa cada ação mais lenta: dobra o tempo limite do caso para não virar "tempo esgotado"
    if (GRAVANDO && EV.ritmo_ms > 0 && info.timeout > 0) info.setTimeout(info.timeout * 2);
    await use(page);
    // página da fixture sem uso (o caso abriu outro contexto): sem print em branco
    if (!GRAVANDO || EV.pausa_final_ms <= 0 || page.isClosed() || page.url() === 'about:blank') return;
    try {
      const arquivo = info.outputPath('estado-final.png');
      await page.screenshot({ path: arquivo, timeout: 10_000 });
      if (fs.existsSync(arquivo)) await info.attach('estado final', { path: arquivo, contentType: 'image/png' });
    } catch { /* print é bônus: não derruba o caso */ }
    await page.waitForTimeout(EV.pausa_final_ms).catch(() => undefined);
  },
});

export { expect };
