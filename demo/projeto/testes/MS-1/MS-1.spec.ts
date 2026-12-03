// MS-1: o login Microsoft genérico do qa-engine numa tela fictícia (e-mail, senha, autenticador, continuar conectado).
import { test, expect } from '../../.qa/motor/fixtures';
import { entrarMicrosoft } from '../../.qa/motor/login-microsoft';

test('CT-01 Login Microsoft genérico chega ao app', async ({ page }) => {
  await page.goto('/ms-login.html');
  const passos = await entrarMicrosoft(page, {
    email: 'aluno@exemplo.org',
    senha: 'demo-aluno',
    chegou: async (p) => /\/inicio\.html/.test(p.url()) && (await p.getByRole('heading', { name: /Olá/ }).isVisible().catch(() => false)),
    limiteMs: 30_000,
  });
  expect(passos).toEqual(['e-mail', 'senha', 'pular cadastro do autenticador', 'continuar conectado']);
  await expect(page.getByRole('heading', { name: 'Olá, Aluno' })).toBeVisible();
});
