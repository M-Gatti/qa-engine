// qa-engine: ajudas para o vídeo de evidência ficar legível (rolar, destacar, clicar visível).
// Copiado por "qa setup"; não editar aqui.
import { expect, type Locator, type Page } from '@playwright/test';

const ESTILO = '3px solid #e4572e';

/** Rola até o elemento e o contorna por um instante, para aparecer no vídeo. */
export async function destacar(alvo: Locator, ms = 600): Promise<void> {
  await alvo.scrollIntoViewIfNeeded();
  await alvo.evaluate(
    (el, { estilo, ms }) => {
      const h = el as HTMLElement;
      const antes = h.style.outline;
      h.style.outline = estilo;
      setTimeout(() => (h.style.outline = antes), ms);
    },
    { estilo: ESTILO, ms },
  );
  await alvo.page().waitForTimeout(ms);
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
