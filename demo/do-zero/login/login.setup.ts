import { test, expect } from '@playwright/test';
import { credenciais, perfilAtual, salvarSessao } from '../.qa/motor/sessao';

test('login', async ({ page, context, baseURL }, info) => {
  const perfil = perfilAtual(info);
  const { usuario, senha } = credenciais(perfil);
  // banners já dispensados: os cookies vão junto na sessão salva
  await context.addCookies(['welcomebanner_status', 'cookieconsent_status'].map((name) => ({
    name, value: 'dismiss', domain: new URL(baseURL!).hostname, path: '/',
  })));
  await page.goto('/#/login');
  await page.locator('#email').fill(usuario);
  await page.locator('#password').fill(senha);
  await page.locator('#loginButton').click();
  await expect(page).toHaveURL(/#\/search/);
  await salvarSessao(page, perfil);
});
