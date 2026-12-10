// qa-engine: sessão por perfil (storageState + sessionStorage). Copiado por "qa setup"; não editar aqui.
import { type Page, type TestInfo } from '@playwright/test';
import * as fs from 'fs';
import * as path from 'path';

type Run = {
  perfis?: { nome: string; sessao?: string; usuario_env?: string; senha_env?: string }[];
  auth_dir?: string;
};

function run(): Run {
  return JSON.parse(process.env.QA_RUN ?? '{}');
}

/** Perfil do projeto atual do Playwright (nome definido no qa.config.yaml). */
export function perfilAtual(info: TestInfo): string {
  const perfil = (info.project.metadata as { perfil?: string }).perfil;
  if (!perfil) throw new Error('Projeto sem perfil: rode pelo comando qa');
  return perfil;
}

/** Usuário e senha do perfil, lidos das variáveis do .env. Nunca logar o retorno. */
export function credenciais(perfil: string): { usuario: string; senha: string } {
  const p = (run().perfis ?? []).find((x) => x.nome === perfil);
  if (!p?.usuario_env || !p?.senha_env) throw new Error(`Perfil ${perfil} sem usuario_env/senha_env no qa.config.yaml`);
  const usuario = process.env[p.usuario_env];
  const senha = process.env[p.senha_env];
  if (!usuario || !senha) throw new Error(`Variáveis ${p.usuario_env}/${p.senha_env} vazias no .env`);
  return { usuario, senha };
}

export function arquivoSessao(perfil: string): string {
  const p = (run().perfis ?? []).find((x) => x.nome === perfil);
  return path.join(run().auth_dir ?? path.join(process.cwd(), '.auth'), `${p?.sessao ?? perfil}.json`);
}

/** Salva cookies, localStorage e o sessionStorage da origem atual da página.
 *  expiraEm (opcional): validade real da sessão, em epoch ms ou segundos (exp do token); o qa login usa no lugar da idade do arquivo. */
export async function salvarSessao(page: Page, perfil: string, expiraEm?: number): Promise<string> {
  const arquivo = arquivoSessao(perfil);
  fs.mkdirSync(path.dirname(arquivo), { recursive: true });
  const estado = (await page.context().storageState()) as Record<string, unknown>;
  const origem = new URL(page.url()).origin;
  const itens = await page.evaluate(() => JSON.stringify(sessionStorage));
  estado.sessionStorage = [{ origin: origem, itens }];
  if (expiraEm) estado.qa_expira_em = expiraEm;
  fs.writeFileSync(arquivo, JSON.stringify(estado, null, 2), 'utf-8');
  return arquivo;
}

/** Lê o sessionStorage salvo para o perfil (vazio se não houver). */
export function sessionStorageSalvo(perfil: string): { origin: string; itens: string }[] {
  const arquivo = arquivoSessao(perfil);
  if (!fs.existsSync(arquivo)) return [];
  const estado = JSON.parse(fs.readFileSync(arquivo, 'utf-8'));
  return estado.sessionStorage ?? [];
}
