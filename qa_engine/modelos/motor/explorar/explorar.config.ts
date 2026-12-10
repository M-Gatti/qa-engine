// qa-engine: config do Playwright só para o "qa explorar". Copiado por "qa setup"; não editar aqui.
// Não depende do qa.playwright.config.ts do projeto: usa base_url, canal e sessões passados pelo comando qa.
import { defineConfig } from '@playwright/test';
import * as fs from 'fs';
import * as path from 'path';

type PerfilRun = { nome: string; sessao?: string };
const run = JSON.parse(process.env.QA_RUN ?? '{}') as {
  perfis?: PerfilRun[];
  saida?: string;
  base_url?: string;
  canal?: string;
  auth_dir?: string;
};
const opcoes = JSON.parse(process.env.QA_EXPLORAR ?? '{}') as { limite_s?: number; sem_sessao?: boolean };

const saida = run.saida ?? path.join(process.cwd(), 'saida', '_explorar');
const authDir = run.auth_dir ?? path.join(process.cwd(), '.auth');

function sessaoDe(p: PerfilRun) {
  if (opcoes.sem_sessao) return {};
  const arquivo = path.join(authDir, `${p.sessao ?? p.nome}.json`);
  return fs.existsSync(arquivo) ? { storageState: arquivo } : {};
}

export default defineConfig({
  testDir: __dirname,
  testMatch: /explorar\.spec\.ts$/,
  outputDir: path.join(saida, 'test-results'),
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: (opcoes.limite_s ?? 300) * 1000,
  reporter: [['json', { outputFile: path.join(saida, 'relatorio.json') }], ['line']],
  use: {
    baseURL: run.base_url,
    // sem canal: o Chromium completo em modo sem janela (o "qa setup" instala ele; o headless shell nem sempre)
    channel: run.canal || 'chromium',
    viewport: { width: 1366, height: 768 },
    locale: 'pt-BR',
    timezoneId: 'America/Sao_Paulo',
    video: 'off',
    screenshot: 'off',
    trace: 'off',
  },
  projects: (run.perfis ?? []).map((p) => ({
    name: p.nome,
    metadata: { perfil: p.nome, sessao: p.sessao ?? p.nome },
    use: sessaoDe(p),
  })),
});
