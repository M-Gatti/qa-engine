// Gerado por "qa setup" (qa-engine) como qa.playwright.config.ts, ao lado do config do projeto. Quem decide perfis, pasta e saída é o comando qa,
// pela variável QA_RUN. Para rodar sem o CLI: qa executar <pbi>.
import { defineConfig } from '@playwright/test';
import * as path from 'path';

import * as fs from 'fs';

type PerfilRun = { nome: string; sessao?: string };
const run = JSON.parse(process.env.QA_RUN ?? '{}') as {
  modo?: 'login' | 'testes';
  pbi?: string;
  perfis?: PerfilRun[];
  saida?: string;
  base_url?: string;
  canal?: string;
  pasta_testes?: string;
  auth_dir?: string;
  tentativas?: number;
};

const saida = run.saida ?? path.join(__dirname, 'saida', '_avulso');
const perfis = run.perfis ?? [];
const authDir = run.auth_dir ?? path.join(__dirname, '.auth');

const projetos =
  run.modo === 'login'
    ? perfis.map((p) => ({
        name: `login-${p.nome}`,
        testDir: path.join(__dirname, 'login'),
        testMatch: /.*\.setup\.ts/,
        metadata: { perfil: p.nome },
        use: { video: 'off' as const },
      }))
    : perfis.map((p) => ({
        name: p.nome,
        testDir: path.join(__dirname, run.pasta_testes ?? 'testes', run.pbi ?? ''),
        metadata: { perfil: p.nome, sessao: p.sessao ?? p.nome },
        use: sessaoDe(p),
      }));

// sessão do perfil, se já existir (o teste pode trocar com test.use)
function sessaoDe(p: PerfilRun) {
  const arquivo = path.join(authDir, `${p.sessao ?? p.nome}.json`);
  return fs.existsSync(arquivo) ? { storageState: arquivo } : {};
}

export default defineConfig({
  outputDir: path.join(saida, 'test-results'),
  fullyParallel: false,
  workers: 1, // ordem estável: um vídeo por perfil na ordem dos testes
  retries: run.tentativas ?? 0,
  timeout: 60_000,
  reporter: [
    ['json', { outputFile: path.join(saida, 'relatorio.json') }],
    ['junit', { outputFile: path.join(saida, 'junit.xml') }],
    ['html', { outputFolder: path.join(saida, 'html'), open: 'never' }],
    ['line'],
  ],
  use: {
    baseURL: run.base_url,
    channel: run.canal || undefined,
    video: { mode: 'on', size: { width: 1366, height: 768 } },
    screenshot: 'on',
    trace: 'retain-on-failure',
    viewport: { width: 1366, height: 768 },
    locale: 'pt-BR',
    timezoneId: 'America/Sao_Paulo',
  },
  projects: projetos,
});
