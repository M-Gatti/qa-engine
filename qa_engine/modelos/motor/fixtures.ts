// qa-engine: use este "test" nos testes da PBI. Ele restaura o sessionStorage do perfil
// e expõe "perfil" (nome do perfil em execução). Copiado por "qa setup"; não editar aqui.
import { test as base, expect } from '@playwright/test';
import { perfilAtual, sessionStorageSalvo } from './sessao';

export const test = base.extend<{ perfil: string }>({
  perfil: async ({}, use, info) => {
    await use(perfilAtual(info));
  },
  context: async ({ context }, use, info) => {
    const salvo = sessionStorageSalvo(perfilAtual(info));
    for (const { origin, itens } of salvo) {
      await context.addInitScript(
        ({ origin, itens }) => {
          if (location.origin !== origin) return;
          const dados = JSON.parse(itens) as Record<string, string>;
          for (const [k, v] of Object.entries(dados)) {
            if (sessionStorage.getItem(k) === null) sessionStorage.setItem(k, v);
          }
        },
        { origin, itens },
      );
    }
    await use(context);
  },
});

export { expect };
