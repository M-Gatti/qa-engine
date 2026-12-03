// Login de um perfil. ADAPTE os passos ao sistema (é o único arquivo de login do projeto).
// Regras: credenciais só por credenciais(perfil); termine sempre com salvarSessao(page, perfil).
// Se houver MFA, rode "qa login --headed" e conclua o MFA na janela; o script espera a URL final.
import { test, expect } from '@playwright/test';
import { credenciais, perfilAtual, salvarSessao } from '../.qa/motor/sessao';

test('login', async ({ page }, info) => {
  const perfil = perfilAtual(info);
  const { usuario, senha } = credenciais(perfil);

  await page.goto('/login');
  await page.getByLabel('Usuário').fill(usuario);
  await page.getByLabel('Senha').fill(senha);
  await page.getByRole('button', { name: 'Entrar' }).click();

  // Ponto de chegada depois do login (ajuste). Timeout longo para dar tempo do MFA.
  await expect(page).toHaveURL(/\/inicio/, { timeout: 120_000 });

  await salvarSessao(page, perfil);
});
