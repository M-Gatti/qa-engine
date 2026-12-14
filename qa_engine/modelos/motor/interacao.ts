// qa-engine: ajudas para o vídeo de evidência ficar legível (rolar, destacar, clicar visível).
// Copiado por "qa setup"; não editar aqui.
import { expect, test, type Locator, type Page } from '@playwright/test';

const ESTILO = '3px solid #e4572e';
const GRAVANDO = JSON.parse(process.env.QA_RUN ?? '{}').modo === 'testes';
const MAX_PRINTS = 4;

/** Ao gravar evidência, cada destaque vira um print com o contorno (é o que entra no PDF). */
async function printDestacado(page: Page): Promise<void> {
  if (!GRAVANDO) return;
  try {
    const info = test.info();
    const n = info.attachments.filter((a) => a.name.startsWith('evidencia-')).length + 1;
    if (n > MAX_PRINTS) return;
    const arquivo = info.outputPath(`evidencia-${n}.png`);
    await page.screenshot({ path: arquivo, timeout: 5_000 });
    await info.attach(`evidencia-${n}`, { path: arquivo, contentType: 'image/png' });
  } catch { /* print é bônus */ }
}

/** Rola até o elemento e o contorna por um instante, para aparecer no vídeo. */
// Destaque é só para o vídeo: nunca derruba nem trava o caso. Espera o elemento no máximo 10 s
// (quem prova é o expect, que vem antes ou depois); elemento que re-renderiza no meio é tentado de novo.
export async function destacar(alvo: Locator, ms = 600): Promise<void> {
  const el = alvo.first();
  for (let tentativa = 0; tentativa < 2; tentativa++) {
    try {
      await el.waitFor({ state: 'visible', timeout: 10_000 });
      await el.scrollIntoViewIfNeeded({ timeout: 3_000 });
      await el.evaluate(
        (no, { estilo, ms }) => {
          const h = no as HTMLElement;
          const antes = h.style.outline;
          h.style.outline = estilo;
          setTimeout(() => (h.style.outline = antes), ms);
        },
        { estilo: ESTILO, ms },
        { timeout: 3_000 },
      );
      await printDestacado(el.page());
      break;
    } catch {
      /* re-renderizou ou não apareceu: tenta mais uma vez e segue sem destaque */
    }
  }
  await alvo.page().waitForTimeout(ms).catch(() => undefined);
}

/** Espera ficar visível, destaca e clica. */
export async function clicarVisivel(alvo: Locator): Promise<void> {
  await expect(alvo).toBeVisible();
  await destacar(alvo, 400);
  await alvo.click();
}

/** Confere um texto dentro de uma seção (região, cabeçalho ou bloco), não na página inteira. */
export async function verNaSecao(secao: Locator, texto: string | RegExp): Promise<Locator> {
  await expect(secao).toBeVisible();
  const alvo = secao.getByText(texto).first();
  await expect(alvo).toBeVisible();
  await destacar(alvo);
  return alvo;
}

/** Pausa curta para o vídeo mostrar o estado final da tela. */
export async function pausaFinal(page: Page, ms = 800): Promise<void> {
  await page.waitForTimeout(ms);
}
