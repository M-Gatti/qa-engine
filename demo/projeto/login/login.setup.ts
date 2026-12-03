// Login do site de demonstração (modelo para adaptar em projetos reais).
import { test, expect } from '@playwright/test';
import { credenciais, perfilAtual, salvarSessao } from '../.qa/motor/sessao';

test('login', async ({ page }, info) => {
  const perfil = perfilAtual(info);
  const { usuario, senha } = credenciais(perfil);
  await page.goto('/login.html');
  await page.getByLabel('Usuário').fill(usuario);
  await page.getByLabel('Senha').fill(senha);
  await page.getByRole('button', { name: 'Entrar' }).click();
  await expect(page).toHaveURL(/\/inicio\.html/, { timeout: 120_000 });
  await salvarSessao(page, perfil);
});
