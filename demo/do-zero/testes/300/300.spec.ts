import type { Page } from '@playwright/test';
import { test, expect } from '../../.qa/motor/fixtures';
import { clicarVisivel, verNaSecao } from '../../.qa/motor/interacao';
import { credenciais } from '../../.qa/motor/sessao';

const PRODUTO = 'Apple Juice (1000ml)';

/** A cesta fica guardada na conta: esvazia antes, para o caso dar o mesmo resultado em toda execução. */
async function esvaziarCesta(page: Page) {
  const { token, cesta } = await page.evaluate(() => ({
    token: localStorage.getItem('token'), cesta: sessionStorage.getItem('bid'),
  }));
  const headers = { Authorization: `Bearer ${token}` };
  const resp = await page.request.get(`/rest/basket/${cesta}`, { headers });
  expect(resp.ok(), 'leitura da cesta').toBeTruthy();
  for (const p of (await resp.json()).data.Products) {
    const apagou = await page.request.delete(`/api/BasketItems/${p.BasketItem.id}`, { headers });
    expect(apagou.ok(), 'item tirado da cesta').toBeTruthy();
  }
}

test.describe('PBI 300', () => {
  test('CT-01 Menu da conta mostra o e-mail de quem entrou', async ({ page, perfil }) => {
    await page.goto('/#/search');
    await clicarVisivel(page.locator('#navbarAccount'));
    await verNaSecao(page.getByRole('menu'), credenciais(perfil).usuario);
  });

  test('CT-02 Produto adicionado aparece na cesta com quantidade 1', async ({ page }) => {
    await page.goto('/#/search');
    await esvaziarCesta(page);
    const cartao = page.locator('mat-card').filter({ hasText: PRODUTO }).first();
    await clicarVisivel(cartao.getByRole('button', { name: 'Add to Basket' }));
    await expect(page.getByText(`Placed ${PRODUTO} into basket.`)).toBeVisible();
    await page.goto('/#/basket');
    await verNaSecao(page.locator('app-basket'), PRODUTO);
    const item = page.locator('app-basket mat-row, app-basket tr.mat-mdc-row').filter({ hasText: PRODUTO });
    await expect(item.locator('.mat-column-quantity')).toHaveText(/^\s*1\s*$/);
  });

  test('CT-03 Busca mostra o produto procurado', async ({ page }) => {
    await page.goto('/#/search?q=apple');
    await verNaSecao(page.locator('app-search-result'), PRODUTO);
  });

  test('CT-04 Administrador vê as contas cadastradas', async ({ page, perfil }) => {
    await page.goto('/#/administration');
    await verNaSecao(page.locator('app-administration'), credenciais(perfil).usuario);
  });

  test('CT-05 Cliente não entra na administração', async ({ page }) => {
    await page.goto('/#/administration');
    await expect(page.getByText('You are not allowed to access this page!')).toBeVisible();
    await expect(page.locator('app-administration')).toHaveCount(0);
  });
});
