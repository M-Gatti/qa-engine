// TODO-1: lista de tarefas (site público de prática). Roda todo dia na rotina do qa-engine.
import { test, expect } from '../../.qa/motor/fixtures';
import { clicarVisivel, verNaSecao, pausaFinal } from '../../.qa/motor/interacao';

test.describe('TODO-1 Lista de tarefas', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/todomvc/');
  });

  test('CT-01 Adiciona tarefas e mostra o contador', async ({ page }) => {
    const nova = page.getByPlaceholder('What needs to be done?');
    for (const t of ['Revisar casos da sprint', 'Rodar a regressão']) {
      await nova.fill(t);
      await nova.press('Enter');
    }
    await verNaSecao(page.locator('ul.todo-list'), 'Rodar a regressão');
    await expect(page.getByTestId('todo-count')).toHaveText(/2 items? left/);
    await pausaFinal(page);
  });

  test('CT-02 Conclui uma tarefa e filtra as concluídas', async ({ page }) => {
    const nova = page.getByPlaceholder('What needs to be done?');
    await nova.fill('Anexar evidências');
    await nova.press('Enter');
    await nova.fill('Fechar a PBI');
    await nova.press('Enter');
    await page.getByTestId('todo-item').filter({ hasText: 'Anexar evidências' }).getByRole('checkbox').check();
    await clicarVisivel(page.getByRole('link', { name: 'Completed' }));
    await expect(page.getByTestId('todo-item')).toHaveCount(1);
    await verNaSecao(page.locator('ul.todo-list'), 'Anexar evidências');
    await pausaFinal(page);
  });

  test('CT-03 Não cria tarefa vazia', async ({ page }) => {
    const nova = page.getByPlaceholder('What needs to be done?');
    await nova.fill('   ');
    await nova.press('Enter');
    await expect(page.getByTestId('todo-item')).toHaveCount(0);
    await pausaFinal(page);
  });
});
