// PBI DEMO-1: agenda do dia por perfil (site de demonstração).
import { test, expect } from '../../.qa/motor/fixtures';
import { clicarVisivel, verNaSecao, pausaFinal } from '../../.qa/motor/interacao';

const nomePerfil: Record<string, string> = { aluno: 'Aluno', docente: 'Docente' };

test.describe('PBI DEMO-1', () => {
  test('CT-01 Exibe a saudação do perfil logado', async ({ page, perfil }) => {
    await page.goto('/inicio.html');
    await expect(page.getByRole('heading', { name: `Olá, ${nomePerfil[perfil]}` })).toBeVisible();
    await pausaFinal(page);
  });

  test('CT-02 Agenda mostra a aula de hoje', async ({ page }) => {
    await page.goto('/inicio.html');
    await clicarVisivel(page.getByRole('link', { name: 'Agenda' }));
    await verNaSecao(page.getByRole('region', { name: 'Hoje' }), 'Aula de Cálculo I');
    await pausaFinal(page);
  });

  test('CT-03 Reunião de colegiado só para docente', async ({ page, perfil }) => {
    await page.goto('/agenda.html');
    const hoje = page.getByRole('region', { name: 'Hoje' });
    if (perfil === 'docente') {
      await verNaSecao(hoje, 'Reunião de colegiado');
    } else {
      await expect(hoje.getByText('Reunião de colegiado')).toHaveCount(0);
    }
    await pausaFinal(page);
  });
});
