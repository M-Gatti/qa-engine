// LOJA-1: loja de demonstração (OWASP Juice Shop, licença MIT) numa cópia local subida pela própria Action.
// Fluxo de cliente de ponta a ponta. A massa é criada pelo próprio teste: uma conta nova por caso, sem dado real.
import type { APIRequestContext, BrowserContext, Page } from '@playwright/test';
import { test, expect } from '../../.qa/motor/fixtures';
import { clicarVisivel, verNaSecao, pausaFinal } from '../../.qa/motor/interacao';

type Conta = { email: string; senha: string; token: string; cesta: number };
const PRODUTO = 'Apple Juice (1000ml)';

/** Cria uma conta nova pela API e devolve o token de sessão e o id da cesta. */
async function criarConta(request: APIRequestContext): Promise<Conta> {
  const email = `qa.${Date.now()}.${Math.floor(Math.random() * 1e6)}@exemplo.test`;
  const senha = 'Qa-engine.2026';
  const cadastro = await request.post('/api/Users', {
    data: {
      email, password: senha, passwordRepeat: senha,
      securityQuestion: { id: 1 }, securityAnswer: 'qa-engine',
    },
  });
  expect(cadastro.status(), 'cadastro pela API').toBe(201);
  const login = await request.post('/rest/user/login', { data: { email, password: senha } });
  expect(login.ok(), 'login pela API').toBeTruthy();
  const { authentication } = await login.json();
  return { email, senha, token: authentication.token, cesta: authentication.bid };
}

/** Banners de boas-vindas e de cookies já dispensados, para o vídeo mostrar só o fluxo. */
async function semBanners(context: BrowserContext) {
  const url = new URL(test.info().project.use.baseURL ?? 'http://127.0.0.1:3000');
  await context.addCookies(['welcomebanner_status', 'cookieconsent_status'].map((name) => ({
    name, value: 'dismiss', domain: url.hostname, path: '/',
  })));
}

/** Login pela tela, como o cliente faz. */
async function entrar(page: Page, conta: Conta) {
  await page.goto('/#/login');
  await page.locator('#email').fill(conta.email);
  await page.locator('#password').fill(conta.senha);
  await clicarVisivel(page.locator('#loginButton'));
  await expect(page).toHaveURL(/#\/search/);
}

/** Linha de tabela do Angular Material (mat-table vira <tr>, mat-row continua mat-row). */
function linha(page: Page, texto?: string) {
  const l = page.locator('tr.mat-mdc-row, mat-row');
  return texto ? l.filter({ hasText: texto }) : l;
}

function autorizado(conta: Conta) {
  return { headers: { Authorization: `Bearer ${conta.token}` } };
}

test.describe('LOJA-1 Loja de ponta a ponta', () => {
  test.beforeEach(async ({ context }) => {
    await semBanners(context);
  });

  test('CT-01 Cliente novo entra e vê a própria conta', async ({ page, request }) => {
    const conta = await criarConta(request);
    await entrar(page, conta);
    await clicarVisivel(page.locator('#navbarAccount'));
    await verNaSecao(page.getByRole('menu'), conta.email);
    await pausaFinal(page);
  });

  test('CT-02 Senha errada não entra e avisa', async ({ page, request }) => {
    const conta = await criarConta(request);
    await page.goto('/#/login');
    await page.locator('#email').fill(conta.email);
    await page.locator('#password').fill('senha-errada');
    await clicarVisivel(page.locator('#loginButton'));
    await expect(page.locator('.error')).toContainText('Invalid email or password');
    await expect(page).toHaveURL(/#\/login/);
    await pausaFinal(page);
  });

  test('CT-03 Busca mostra o produto e avisa quando não acha nada', async ({ page }) => {
    await page.goto('/#/search');
    await clicarVisivel(page.locator('#searchQuery'));
    await page.locator('#searchQuery input').fill('apple');
    await page.locator('#searchQuery input').press('Enter');
    await expect(page).toHaveURL(/q=apple/);
    await verNaSecao(page.locator('app-search-result'), PRODUTO);
    await page.goto('/#/search?q=produto-que-nao-existe');
    await expect(page.locator('app-search-result')).toContainText('No results found');
    await pausaFinal(page);
  });

  test('CT-04 Adicionar ao carrinho atualiza a cesta', async ({ page, request }) => {
    const conta = await criarConta(request);
    await entrar(page, conta);
    const cartao = page.locator('mat-card').filter({ hasText: PRODUTO }).first();
    await clicarVisivel(cartao.getByRole('button', { name: 'Add to Basket' }));
    await expect(page.getByText(`Placed ${PRODUTO} into basket.`)).toBeVisible();
    const cesta = await request.get(`/rest/basket/${conta.cesta}`, autorizado(conta));
    const itens = (await cesta.json()).data.Products as { name: string }[];
    expect(itens.map((p) => p.name)).toContain(PRODUTO);
    await page.goto('/#/basket');
    await verNaSecao(page.locator('app-basket'), PRODUTO);
    await pausaFinal(page);
  });

  test('CT-05 Checkout até a confirmação do pedido', async ({ page, request }) => {
    const conta = await criarConta(request);
    // massa pela API: endereço, cartão de teste e um item na cesta
    const endereco = await request.post('/api/Addresss', {
      ...autorizado(conta),
      data: { country: 'Brasil', fullName: 'Cliente QA', mobileNum: 3199999999, zipCode: '30130',
              streetAddress: 'Rua de Teste, 100', city: 'Belo Horizonte', state: 'MG' },
    });
    expect(endereco.status(), 'endereço pela API').toBe(201);
    const cartao = await request.post('/api/Cards', {
      ...autorizado(conta),
      data: { fullName: 'Cliente QA', cardNum: 4111111111111111, expMonth: 12, expYear: 2090 },
    });
    expect(cartao.status(), 'cartão de teste pela API').toBe(201);
    const item = await request.post('/api/BasketItems', {
      ...autorizado(conta), data: { ProductId: 1, BasketId: String(conta.cesta), quantity: 1 },
    });
    expect(item.ok(), 'item na cesta pela API').toBeTruthy();

    await entrar(page, conta);
    await page.goto('/#/basket');
    await verNaSecao(page.locator('app-basket'), PRODUTO);
    await clicarVisivel(page.locator('#checkoutButton'));
    await expect(page).toHaveURL(/#\/address\/select/);
    await clicarVisivel(linha(page, 'Cliente QA').locator('mat-radio-button'));
    await clicarVisivel(page.getByRole('button', { name: /Proceed to payment selection|Continue/ }));
    await expect(page).toHaveURL(/#\/delivery-method/);
    await clicarVisivel(linha(page).first().locator('mat-radio-button'));
    await clicarVisivel(page.getByRole('button', { name: 'Proceed to delivery method selection' }));
    await expect(page).toHaveURL(/#\/payment\/shop/);
    await clicarVisivel(linha(page, '1111').locator('mat-radio-button'));
    await clicarVisivel(page.getByRole('button', { name: 'Proceed to review' }));
    await expect(page).toHaveURL(/#\/order-summary/);
    await clicarVisivel(page.locator('#checkoutButton'));
    await expect(page).toHaveURL(/#\/order-completion\//);
    await verNaSecao(page.locator('app-order-completion'), 'Thank you for your purchase!');
    await pausaFinal(page);
  });

  test('CT-06 API de produtos responde com nome e preço', async ({ request }) => {
    const resp = await request.get('/api/Products');
    expect(resp.status()).toBe(200);
    const corpo = await resp.json();
    expect(corpo.status).toBe('success');
    expect(corpo.data.length).toBeGreaterThan(10);
    for (const p of corpo.data.slice(0, 5)) {
      expect(typeof p.name).toBe('string');
      expect(p.price).toBeGreaterThan(0);
    }
    const busca = await request.get('/rest/products/search', { params: { q: 'apple' } });
    expect(busca.ok()).toBeTruthy();
    expect(((await busca.json()).data as { name: string }[]).map((p) => p.name)).toContain(PRODUTO);
  });
});
