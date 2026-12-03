// qa-engine: login Microsoft (Entra ID) genérico, como máquina de estados.
// Olha a tela, faz o passo que couber e repete até o app dizer que chegou (chegou()) ou o tempo acabar.
// Cobre: escolher conta, e-mail, senha, "continuar conectado", pular cadastro do Authenticator,
// "vamos manter sua conta segura". MFA por aprovação no celular: espera a pessoa aprovar (rode com --headed).
// Copiado por "qa setup"; não editar aqui. Passos próprios do app (seletor de perfil, tour) vão em `extras`.
import { type Locator, type Page } from '@playwright/test';

export type PassoExtra = {
  nome: string;
  /** Devolve o elemento que indica que o passo cabe agora (ou null). */
  achar: (page: Page) => Locator | null;
  /** Ação; padrão: clicar no elemento achado. */
  agir?: (alvo: Locator, page: Page) => Promise<void>;
};

export type OpcoesLoginMicrosoft = {
  email: string;
  senha: string;
  /** true quando o app já está logado na conta certa. */
  chegou: (page: Page) => Promise<boolean>;
  extras?: PassoExtra[];
  limiteMs?: number;
  /** Chamado a cada passo, para log sem dado sensível. */
  aoPassar?: (passo: string) => void;
};

const visivel = (l: Locator) => l.isVisible().catch(() => false);

async function clicar(l: Locator): Promise<boolean> {
  try {
    if (!(await visivel(l))) return false;
    await l.click({ timeout: 5_000, noWaitAfter: true });
    return true;
  } catch {
    return false;
  }
}

/** Faz o login e devolve a lista de passos executados. Lança erro com a última ação e a tela, sem a senha. */
export async function entrarMicrosoft(page: Page, o: OpcoesLoginMicrosoft): Promise<string[]> {
  const passos: string[] = [];
  const marcar = (p: string) => { if (passos.at(-1) !== p) { passos.push(p); o.aoPassar?.(p); } };
  let emailEnviado = false;
  let aguardandoMfa = false;
  const fim = Date.now() + (o.limiteMs ?? 120_000);

  while (Date.now() < fim) {
    if (await o.chegou(page)) return passos;

    const extra = o.extras?.map((e) => ({ e, alvo: e.achar(page) })) ?? [];
    let feito = false;
    for (const { e, alvo } of extra) {
      if (alvo && (await visivel(alvo))) {
        marcar(e.nome);
        if (e.agir) await e.agir(alvo, page); else await clicar(alvo);
        feito = true;
        break;
      }
    }
    if (feito) { await page.waitForTimeout(400); continue; }

    const continuar = page.getByRole('heading', { name: /continuar conectado|permanecer conectado|manter conectado|stay signed in/i });
    if (await visivel(continuar)) {
      marcar('continuar conectado');
      if (!(await clicar(page.getByRole('button', { name: /^(sim|yes)$/i })))) await clicar(page.locator('#idSIButton9'));
      await page.waitForTimeout(400);
      continue;
    }

    const pular = page.getByRole('button', { name: /pular a configuração|skip setup/i }).or(page.getByRole('link', { name: /pular a configuração|skip setup/i }));
    if (await visivel(pular.first())) {
      marcar('pular cadastro do autenticador');
      await clicar(pular.first());
      await page.waitForTimeout(400);
      continue;
    }

    if (await visivel(page.getByRole('heading', { name: /vamos manter sua conta segura|let's keep your account secure/i }))) {
      marcar('avançar em conta segura');
      await clicar(page.getByRole('button', { name: /^(avançar|next)$/i }));
      await page.waitForTimeout(400);
      continue;
    }

    if (await visivel(page.getByRole('heading', { name: /escolha uma conta|pick an account/i }))) {
      marcar('escolher a conta');
      const conta = page.getByText(o.email, { exact: false }).first();
      if (!(await clicar(conta))) await clicar(page.getByText(/usar outra conta|use another account/i).first());
      await page.waitForTimeout(400);
      continue;
    }

    const email = page.locator('input[name="loginfmt"]');
    if (!emailEnviado && (await visivel(email))) {
      marcar('e-mail');
      await email.fill(o.email);
      emailEnviado = true;
      await page.locator('#idSIButton9').click({ timeout: 8_000, noWaitAfter: true }).catch(() => undefined);
      await page.waitForTimeout(400);
      continue;
    }

    const senha = page.locator('input[name="passwd"], input[type="password"]').first();
    if (await visivel(senha)) {
      marcar('senha');
      await senha.fill(o.senha, { timeout: 5_000 });
      if (!(await clicar(page.getByRole('button', { name: /^(entrar|sign in)$/i })))) await clicar(page.locator('#idSIButton9'));
      await page.waitForTimeout(400);
      continue;
    }

    const mfa = page.locator('#idRichContext_DisplaySign, #idDiv_SAOTCAS_Title, [data-bind*="displaySign"]').first()
      .or(page.getByText(/aprovar a solicitação|approve (the )?sign.?in request|insira o código|enter code/i).first());
    if (await visivel(mfa)) {
      if (!aguardandoMfa) marcar('aguardando MFA (aprove no celular)');
      aguardandoMfa = true;
      await page.waitForTimeout(1_500);
      await page.waitForTimeout(400);
      continue;
    }

    await page.waitForTimeout(500);
  }

  if (await o.chegou(page)) return passos;
  const titulo = await page.title().catch(() => '');
  throw new Error(`login Microsoft não concluiu em ${(o.limiteMs ?? 120_000) / 1000}s. Tela: ${titulo || '(sem título)'}. Passos: ${passos.join(' > ') || 'nenhum'}`);
}
