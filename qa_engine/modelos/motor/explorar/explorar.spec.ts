// qa-engine: explorador de tela ("qa explorar <tela>"). Copiado por "qa setup"; não editar aqui.
// Só observa: abre a rota com a sessão do perfil, rola até o fim, lista elementos (com locator conferido),
// grava as chamadas de API e os erros. Clica SÓ no que está em "fechar" (tour, onboarding) e nos estados
// declarados no qa.config.yaml. Nunca envia formulário e nunca abre link de sair/logout.
// Tudo passa pela higiene (higiene.ts) antes de ir para o disco.
import { test, type Locator, type Page, type Request } from '@playwright/test';
import * as fs from 'fs';
import * as path from 'path';
import { sessionStorageSalvo } from '../sessao';
import { exemploDe, formaDe, limparCabecalhos, limparCorpo, limparUrl, mascarar } from './higiene';

type EstadoDeclarado = { nome: string; clicar: string };
type Opcoes = {
  tela: string;
  rota: string;
  fechar: string[];
  estados: EstadoDeclarado[];
  visitar_links: boolean;
  com_valores: boolean;
  sem_sessao: boolean;
  max_rolagens: number;
  max_elementos: number;
  max_links: number;
  espera_sobreposicao_ms: number;
  /** Falha forçada só neste navegador (o servidor não é tocado): status fixo ou resposta sem alguns campos. */
  simular: { metodo: string; contem: string; status?: number; remover?: string[] }[];
};

const op: Opcoes = {
  tela: 'tela', rota: '/', fechar: [], estados: [], visitar_links: false, com_valores: false, sem_sessao: false,
  max_rolagens: 40, max_elementos: 400, max_links: 30, espera_sobreposicao_ms: 4000, simular: [],
  ...JSON.parse(process.env.QA_EXPLORAR ?? '{}'),
};
const run = JSON.parse(process.env.QA_RUN ?? '{}') as { saida?: string; base_url?: string };
const SAIDA = run.saida ?? path.join(process.cwd(), 'saida', '_explorar');
const MARCA = 'data-qa-x';
const NAO_VISITAR = /\b(sair|logout|log-out|log out|signout|sign-out|sign out|desconectar|encerrar sess|excluir|apagar|delete|remover)\b/i;

const log = (msg: string) => console.log(`explorar › ${msg}`);
const aspas = (s: string) => `'${s.replace(/\\/g, '\\\\').replace(/'/g, "\\'")}'`;
const escRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

// ---------------------------------------------------------------- rede

type Chamada = {
  n: number; estado: string; metodo: string; url: string; tipo: string; status?: number; falha?: string; ms?: number;
  cabecalhos: Record<string, string>; auth: string[]; corpo?: Record<string, unknown>;
  resposta?: { tipo: string; bytes?: number; forma?: unknown; exemplo?: unknown };
};
const chamadas: Chamada[] = [];
const porReq = new Map<Request, Chamada>();
const pendentes: Promise<void>[] = [];
let emVoo = 0;
let estadoAtual = 'inicial';
let ultimoMovimento = Date.now();
const erros: { tipo: string; texto: string; estado: string }[] = [];
const navegacoes: string[] = [];

function ouvir(page: Page) {
  page.on('request', (r) => {
    emVoo++; ultimoMovimento = Date.now();
    if (!['fetch', 'xhr'].includes(r.resourceType()) || estadoAtual === 'links') return; // visita de link não é desta tela
    const { cabecalhos, auth } = limparCabecalhos(r.headers());
    const c: Chamada = {
      n: chamadas.length + 1, estado: estadoAtual, metodo: r.method(), url: limparUrl(r.url()), tipo: r.resourceType(),
      cabecalhos, auth, corpo: limparCorpo(r.postData(), r.headers()['content-type'] ?? '', op.com_valores),
    };
    chamadas.push(c);
    porReq.set(r, c);
  });
  const fim = () => { emVoo = Math.max(0, emVoo - 1); ultimoMovimento = Date.now(); };
  page.on('requestfailed', (r) => {
    fim();
    const c = porReq.get(r);
    if (c) c.falha = r.failure()?.errorText ?? 'falha de rede';
  });
  page.on('requestfinished', (r) => {
    fim();
    const c = porReq.get(r);
    if (!c) return;
    pendentes.push((async () => {
      const resp = await r.response().catch(() => null);
      if (!resp) return;
      c.status = resp.status();
      const t = r.timing();
      if (t.responseEnd > 0) c.ms = Math.round(t.responseEnd);
      const tipo = (await resp.allHeaders().catch(() => ({} as Record<string, string>)))['content-type'] ?? '';
      c.resposta = { tipo: tipo.split(';')[0] };
      // cookie de sessão devolvido pelo servidor: só o fato, nunca o valor
      if (/json/i.test(tipo)) {
        const corpo = await resp.body().catch(() => null);
        if (corpo && corpo.length < 2_000_000) {
          c.resposta.bytes = corpo.length;
          try {
            const j = JSON.parse(corpo.toString('utf-8'));
            c.resposta.forma = formaDe(j);
            if (op.com_valores) c.resposta.exemplo = exemploDe(j);
          } catch { /* corpo não é JSON válido */ }
        }
      }
    })());
  });
  page.on('console', (m) => {
    if (estadoAtual !== 'links' && ['error', 'warning'].includes(m.type()) && erros.length < 80)
      erros.push({ tipo: m.type() === 'error' ? 'console' : 'aviso', texto: mascarar(m.text()).slice(0, 300), estado: estadoAtual });
  });
  page.on('pageerror', (e) => {
    if (estadoAtual !== 'links' && erros.length < 80) erros.push({ tipo: 'exceção', texto: mascarar(String(e.message)).slice(0, 300), estado: estadoAtual });
  });
  page.on('framenavigated', (f) => { if (f === page.mainFrame()) navegacoes.push(limparUrl(f.url())); });
}

/** Espera a rede ficar quieta (nada em voo por 500 ms) ou o tempo acabar. Não confia em "networkidle". */
async function esperarRede(page: Page, limiteMs = 8000) {
  const fim = Date.now() + limiteMs;
  while (Date.now() < fim) {
    if (emVoo === 0 && Date.now() - ultimoMovimento > 500) return;
    await page.waitForTimeout(150);
  }
}

// ---------------------------------------------------------------- elementos

type Elemento = {
  id: string; tag: string; papel: string; nome: string; texto: string; secao: string; href?: string; alvo?: string;
  tipo?: string; testid?: string; testidAttr?: string; htmlId?: string; rotulo?: string; placeholder?: string;
  visivel: boolean; desabilitado: boolean; sem_papel?: boolean; dentro_dialogo?: string; vizinho?: string; y: number; css: string;
  locator?: string; unico?: boolean; ocorrencias?: number; estados: string[];
};
type Estrutura = { titulos: { nivel: number; texto: string }[]; regioes: { tipo: string; nome: string }[]; imagens_sem_alt: number; dialogos: string[]; alertas: string[] };

/** Roda dentro da página: marca elementos novos e devolve os dados deles + a estrutura da tela. */
function coletarNaPagina(arg: { marca: string; inicio: number }) {
  const { marca } = arg;
  let prox = arg.inicio;
  const limpa = (s: string | null | undefined, max = 120) => (s ?? '').replace(/\s+/g, ' ').trim().slice(0, max);
  const SEL = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=tab],[role=menuitem],' +
    '[role=menuitemcheckbox],[role=menuitemradio],[role=checkbox],[role=radio],[role=switch],[role=option],[role=combobox],' +
    '[role=textbox],[role=searchbox],[role=slider],[role=spinbutton],[role=treeitem],[onclick],[tabindex]:not([tabindex="-1"]),' +
    '[contenteditable=""],[contenteditable=true]';
  const LANDMARK = 'main,nav,header,footer,aside,section,article,form,[role=region],[role=navigation],[role=main],[role=banner],' +
    '[role=contentinfo],[role=complementary],[role=dialog],[role=alertdialog],[role=tabpanel],[role=form],[aria-modal=true]';
  const TESTID = ['data-testid', 'data-test-id', 'data-test', 'data-cy', 'data-qa', 'data-automation-id'];
  const visivel = (el: Element) => {
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) return false;
    const s = getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0.01;
  };
  const textoDe = (ids: string) => ids.split(/\s+/).map((i) => document.getElementById(i)?.textContent ?? '').join(' ');
  const papel = (el: Element): string => {
    const r = el.getAttribute('role');
    if (r) return r.split(/\s+/)[0];
    const t = el.tagName.toLowerCase();
    if (t === 'a') return el.hasAttribute('href') ? 'link' : '';
    if (t === 'button' || t === 'summary') return 'button';
    if (t === 'select') return ((el as HTMLSelectElement).multiple || (el as HTMLSelectElement).size > 1) ? 'listbox' : 'combobox';
    if (t === 'textarea') return 'textbox';
    if (t === 'input') {
      const ty = ((el as HTMLInputElement).type || 'text').toLowerCase();
      const m: Record<string, string> = { checkbox: 'checkbox', radio: 'radio', range: 'slider', number: 'spinbutton', search: 'searchbox',
        button: 'button', submit: 'button', reset: 'button', image: 'button', email: 'textbox', tel: 'textbox', text: 'textbox', url: 'textbox' };
      return m[ty] ?? (ty === 'password' ? '' : 'textbox');
    }
    if (/^h[1-6]$/.test(t)) return 'heading';
    return '';
  };
  const rotuloCampo = (el: Element): string => {
    const id = el.getAttribute('id');
    if (id) { const l = document.querySelector(`label[for="${CSS.escape(id)}"]`); if (l) return limpa(l.textContent); }
    const w = el.closest('label');
    return w ? limpa(w.textContent) : '';
  };
  const nome = (el: Element): string => {
    const lb = el.getAttribute('aria-labelledby');
    if (lb) { const t = limpa(textoDe(lb)); if (t) return t; }
    const al = limpa(el.getAttribute('aria-label'));
    if (al) return al;
    if (el.matches('input,select,textarea')) {
      const r = rotuloCampo(el);
      if (r) return r;
      const inp = el as HTMLInputElement;
      if (['button', 'submit', 'reset'].includes(inp.type)) return limpa(inp.value);
      return limpa(el.getAttribute('title') || el.getAttribute('placeholder'));
    }
    if (el.tagName === 'IMG') return limpa((el as HTMLImageElement).alt);
    const txt = limpa((el as HTMLElement).innerText || el.textContent);
    if (txt) return txt;
    const img = el.querySelector('img[alt]') as HTMLImageElement | null;
    if (img && limpa(img.alt)) return limpa(img.alt);
    const svg = el.querySelector('svg title');
    if (svg) return limpa(svg.textContent);
    return limpa(el.getAttribute('title'));
  };
  const titulos = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading]')];
  const PADRAO: Record<string, string> = { nav: 'navegação', header: 'cabeçalho', footer: 'rodapé', aside: 'lateral' };
  const rotuloRegiao = (c: Element): string => {
    const lb = c.getAttribute('aria-labelledby');
    if (lb) { const t = limpa(textoDe(lb), 80); if (t) return t; }
    const al = limpa(c.getAttribute('aria-label'), 80);
    if (al) return al;
    const h = c.querySelector('h1,h2,h3,h4,h5,h6,[role=heading]');
    if (h) return limpa(h.textContent, 80);
    return PADRAO[c.tagName.toLowerCase()] ?? '';
  };
  const secao = (el: Element): string => {
    let c = el.parentElement?.closest(LANDMARK) ?? null;
    while (c) {
      const n = rotuloRegiao(c);
      if (n) return n;
      c = c.parentElement?.closest(LANDMARK) ?? null;
    }
    let ant = '';
    for (const h of titulos) {
      if (h === el) break;
      if (h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) ant = limpa(h.textContent, 80);
    }
    return ant || '(sem seção)';
  };
  const idEstavel = (id: string) => /^[A-Za-z][\w-]*$/.test(id) && !/\d{3,}/.test(id) && !/^(ember|react|mui|radix|headlessui|rc-|r\d)/i.test(id);
  const css = (el: Element): string => {
    const partes: string[] = [];
    let e: Element | null = el;
    while (e && e !== document.body && partes.length < 6) {
      const id = e.getAttribute('id');
      if (id && idEstavel(id)) { partes.unshift(`#${CSS.escape(id)}`); break; }
      const t = e.tagName.toLowerCase();
      const irmaos = e.parentElement ? [...e.parentElement.children].filter((x) => x.tagName === e!.tagName) : [];
      partes.unshift(irmaos.length > 1 ? `${t}:nth-of-type(${irmaos.indexOf(e) + 1})` : t);
      e = e.parentElement;
    }
    return partes.join(' > ');
  };
  const dialogo = (el: Element): string | undefined => {
    const d = el.closest('[role=dialog],[role=alertdialog],[aria-modal=true],dialog');
    return d ? (rotuloRegiao(d) || 'diálogo') : undefined;
  };

  // candidatos: os interativos + o que tem cursor de clique sem papel (cartão clicável de SPA)
  const candidatos = new Set<Element>(document.querySelectorAll(SEL));
  for (const el of document.querySelectorAll('body *')) {
    if (candidatos.has(el) || el.closest(SEL)) continue;
    const s = getComputedStyle(el);
    if (s.cursor !== 'pointer') continue;
    const pai = el.parentElement;
    if (pai && getComputedStyle(pai).cursor === 'pointer') continue;
    if (!limpa((el as HTMLElement).innerText) && !el.querySelector('img,svg')) continue;
    candidatos.add(el);
  }

  const novos: unknown[] = [];
  for (const el of candidatos) {
    if (el.hasAttribute(marca)) continue;
    if (el.closest('[aria-hidden=true]') && !visivel(el)) continue;
    const id = String(prox++);
    el.setAttribute(marca, id);
    const p = papel(el);
    const tid = TESTID.find((a) => el.getAttribute(a));
    const href = el.getAttribute('href');
    const r = el.getBoundingClientRect();
    novos.push({
      id, tag: el.tagName.toLowerCase(), papel: p, nome: nome(el),
      texto: el.matches('input,select,textarea') ? '' : limpa((el as HTMLElement).innerText, 80),
      secao: secao(el), href: href ? (el as HTMLAnchorElement).href || href : undefined,
      alvo: el.getAttribute('target') || undefined,
      tipo: el.tagName === 'INPUT' ? (el as HTMLInputElement).type : undefined,
      testid: tid ? el.getAttribute(tid)! : undefined, testidAttr: tid,
      htmlId: el.getAttribute('id') && idEstavel(el.getAttribute('id')!) ? el.getAttribute('id')! : undefined,
      rotulo: el.matches('input,select,textarea') ? rotuloCampo(el) : undefined,
      placeholder: el.getAttribute('placeholder') || undefined,
      visivel: visivel(el),
      desabilitado: (el as HTMLButtonElement).disabled === true || el.getAttribute('aria-disabled') === 'true',
      sem_papel: !p && !el.matches(SEL) ? true : undefined,
      dentro_dialogo: dialogo(el),
      // o que está escrito em volta: ajuda o qa sugerir a reconhecer o elemento que mudou de nome
      vizinho: limpa((el.parentElement?.innerText ?? '').replace((el as HTMLElement).innerText || '\u0000', ' '), 80) || undefined,
      y: Math.round(r.top + window.scrollY), css: css(el),
    });
  }
  const estrutura = {
    titulos: titulos.filter(visivel).map((h) => ({
      nivel: Number(h.getAttribute('aria-level') || h.tagName.slice(1)) || 2, texto: limpa(h.textContent, 100),
    })).filter((h) => h.texto),
    regioes: [...document.querySelectorAll(LANDMARK)].filter(visivel).map((c) => ({
      tipo: c.getAttribute('role') || c.tagName.toLowerCase(), nome: rotuloRegiao(c),
    })),
    imagens_sem_alt: [...document.querySelectorAll('img:not([alt])')].filter(visivel).length,
    // mensagens de status/erro visíveis (toast, aviso, "indisponível"): é o que a simulação de falha quer ver
    alertas: [...document.querySelectorAll('[role=alert],[role=status],[aria-live=assertive],[aria-live=polite],output')]
      .filter(visivel).map((a) => limpa((a as HTMLElement).innerText, 200)).filter(Boolean),
    dialogos: [...document.querySelectorAll('[role=dialog],[role=alertdialog],[aria-modal=true],dialog[open]')].filter(visivel)
      .map((d) => rotuloRegiao(d) || 'diálogo'),
  };
  return { novos, estrutura, proximo: prox };
}

const elementos = new Map<string, Elemento>();
const indice = new Map<string, string>();
const chaveEl = (e: Elemento) => [e.papel || e.tag, e.nome, e.secao, e.href ?? '', e.css].join('|');
let proximoId = 1;

/** Locator sugerido, conferido no navegador: tem que apontar para exatamente aquele elemento. */
async function escolherLocator(page: Page, e: Elemento) {
  const cands: [string, Locator][] = [];
  if (e.testid) {
    if (e.testidAttr === 'data-testid') cands.push([`page.getByTestId(${aspas(e.testid)})`, page.getByTestId(e.testid)]);
    else cands.push([`page.locator(${aspas(`[${e.testidAttr}="${e.testid}"]`)})`, page.locator(`[${e.testidAttr}="${e.testid}"]`)]);
  }
  if (e.papel && e.nome) {
    const papel = e.papel as Parameters<Page['getByRole']>[0];
    cands.push([`page.getByRole(${aspas(e.papel)}, { name: ${aspas(e.nome)}, exact: true })`, page.getByRole(papel, { name: e.nome, exact: true })]);
    cands.push([`page.getByRole(${aspas(e.papel)}, { name: ${aspas(e.nome)} })`, page.getByRole(papel, { name: e.nome })]);
  }
  if (e.rotulo) cands.push([`page.getByLabel(${aspas(e.rotulo)}, { exact: true })`, page.getByLabel(e.rotulo, { exact: true })]);
  if (e.placeholder) cands.push([`page.getByPlaceholder(${aspas(e.placeholder)})`, page.getByPlaceholder(e.placeholder)]);
  if (e.texto && e.texto.length <= 60) cands.push([`page.getByText(${aspas(e.texto)}, { exact: true })`, page.getByText(e.texto, { exact: true })]);
  if (e.htmlId) cands.push([`page.locator(${aspas('#' + e.htmlId)})`, page.locator(`#${e.htmlId}`)]);
  cands.push([`page.locator(${aspas(e.css)})`, page.locator(e.css)]);

  let ambiguo: { codigo: string; n: number } | undefined;
  for (const [codigo, loc] of cands) {
    const n = await loc.count().catch(() => 0);
    if (n === 1) {
      if ((await loc.getAttribute(MARCA, { timeout: 2000 }).catch(() => null)) === e.id) {
        e.locator = codigo; e.unico = true; e.ocorrencias = 1;
        return;
      }
    } else if (n > 1 && !ambiguo) {
      const k = await loc.evaluateAll((els, args) => els.findIndex((x) => x.getAttribute(args.m) === args.id), { m: MARCA, id: e.id }).catch(() => -1);
      if (k >= 0) ambiguo = { codigo: `${codigo}.nth(${k})`, n };
    }
  }
  e.locator = ambiguo?.codigo ?? `page.locator(${aspas(e.css)})`;
  e.unico = false;
  e.ocorrencias = ambiguo?.n ?? 0;
}

let estrutura: Estrutura = { titulos: [], regioes: [], imagens_sem_alt: 0, dialogos: [], alertas: [] };
const avisos: string[] = [];

/** Junta os elementos da tela no estado atual; resolve o locator dos novos. Devolve os ids vistos agora. */
async function coletar(page: Page): Promise<string[]> {
  const r = await page.evaluate(coletarNaPagina, { marca: MARCA, inicio: proximoId });
  proximoId = r.proximo;
  estrutura = mesclarEstrutura(estrutura, r.estrutura);
  // mesma tela recarregada (estado declarado): o elemento já conhecido volta com o id antigo
  const presentes = new Set<string>(await page.evaluate((m) => [...document.querySelectorAll(`[${m}]`)].map((x) => x.getAttribute(m)!), MARCA));
  const remapear: [string, string][] = [];
  for (const bruto of r.novos as Elemento[]) {
    const k = chaveEl(bruto);
    const velho = indice.get(k);
    if (velho && !presentes.has(velho)) { remapear.push([bruto.id, velho]); presentes.add(velho); continue; }
    if (elementos.size >= op.max_elementos) {
      if (!avisos.some((a) => a.startsWith('limite de elementos'))) avisos.push(`limite de elementos (${op.max_elementos}) atingido`);
      break;
    }
    const e: Elemento = { ...bruto, nome: mascarar(bruto.nome), texto: mascarar(bruto.texto), estados: [estadoAtual] };
    if (e.href) e.href = limparUrl(e.href);
    await escolherLocator(page, e);
    elementos.set(e.id, e);
    indice.set(k, e.id);
  }
  if (remapear.length) {
    await page.evaluate(({ m, pares }) => {
      for (const [novo, velho] of pares) document.querySelector(`[${m}="${novo}"]`)?.setAttribute(m, velho);
    }, { m: MARCA, pares: remapear });
  }
  // presente no estado = visível agora (escondido no DOM não conta)
  const vistos: string[] = await page.evaluate((m) => [...document.querySelectorAll(`[${m}]`)].filter((el) => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return (r.width > 0 || r.height > 0) && s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0.01;
  }).map((x) => x.getAttribute(m)!), MARCA);
  for (const id of vistos) {
    const e = elementos.get(id);
    if (e && !e.estados.includes(estadoAtual)) e.estados.push(estadoAtual);
  }
  return vistos;
}

function mesclarEstrutura(a: Estrutura, b: Estrutura): Estrutura {
  const chave = (x: object) => JSON.stringify(x);
  const uniq = <T extends object>(xs: T[]) => [...new Map(xs.map((x) => [chave(x), x])).values()];
  return {
    titulos: uniq([...a.titulos, ...b.titulos.map((t) => ({ ...t, texto: mascarar(t.texto) }))]),
    regioes: uniq([...a.regioes, ...b.regioes.map((r) => ({ ...r, nome: mascarar(r.nome) }))]),
    imagens_sem_alt: Math.max(a.imagens_sem_alt, b.imagens_sem_alt),
    dialogos: [...new Set([...a.dialogos, ...b.dialogos])],
    alertas: [...new Set([...a.alertas, ...b.alertas.map((t) => mascarar(t))])].slice(0, 30),
  };
}

// ---------------------------------------------------------------- rolagem e prints

let printN = 0;
async function print(page: Page, nome: string, inteira = false): Promise<string> {
  const arq = path.join('telas', `${String(++printN).padStart(2, '0')}-${nome.replace(/[^\w-]+/g, '-').slice(0, 40)}.png`);
  await page.screenshot({ path: path.join(SAIDA, arq), fullPage: inteira, timeout: 20_000 }).catch(() => avisos.push(`print ${nome} falhou`));
  return arq.replace(/\\/g, '/');
}

/** Rola a página (ou o contêiner com rolagem própria) até o fim, juntando elementos e prints por trecho. */
async function rolar(page: Page): Promise<{ modo: string; passos: number; altura: number; prints: string[] }> {
  const modo = await page.evaluate(() => {
    const doc = document.scrollingElement ?? document.documentElement;
    if (doc.scrollHeight > doc.clientHeight + 10) return 'página';
    let melhor: Element | null = null;
    let area = 0;
    for (const el of document.querySelectorAll('body *')) {
      const s = getComputedStyle(el);
      if (!/(auto|scroll|overlay)/.test(s.overflowY) || el.scrollHeight <= el.clientHeight + 10) continue;
      const r = el.getBoundingClientRect();
      if (r.width * r.height > area) { area = r.width * r.height; melhor = el; }
    }
    if (melhor) { melhor.setAttribute('data-qa-rolagem', '1'); return 'contêiner'; }
    return 'sem rolagem';
  });
  const prints: string[] = [];
  const medir = () => page.evaluate(() => {
    const el = document.querySelector('[data-qa-rolagem]') ?? document.scrollingElement ?? document.documentElement;
    return { topo: el.scrollTop, altura: el.scrollHeight, cliente: el.clientHeight };
  });
  let passos = 0;
  let m = await medir();
  for (; passos < op.max_rolagens; passos++) {
    await coletar(page);
    prints.push(await print(page, `rolagem-${passos + 1}`));
    if (m.topo + m.cliente >= m.altura - 2) {
      await esperarRede(page, 2500);
      const m2 = await medir();
      if (m2.altura <= m.altura) break; // fim de verdade (nada carregou depois)
      m = m2;
    }
    await page.evaluate(() => {
      const el = document.querySelector('[data-qa-rolagem]') ?? document.scrollingElement ?? document.documentElement;
      el.scrollBy({ top: Math.round(el.clientHeight * 0.8), behavior: 'instant' as ScrollBehavior });
    });
    await page.waitForTimeout(350);
    await esperarRede(page, 3000);
    m = await medir();
    console.log(`  rolagem ${passos + 1}: ${m.topo + m.cliente}/${m.altura}px, ${elementos.size} elementos`);
  }
  if (passos >= op.max_rolagens) avisos.push(`rolagem parou no limite de ${op.max_rolagens} trechos`);
  await coletar(page);
  await page.evaluate(() => (document.querySelector('[data-qa-rolagem]') ?? document.scrollingElement ?? document.documentElement).scrollTo(0, 0));
  await page.waitForTimeout(300);
  return { modo, passos: passos + 1, altura: m.altura, prints };
}

// ---------------------------------------------------------------- sobreposições e estados

function alvoPorNome(page: Page, nome: string, exato: boolean): Locator {
  const re = exato ? new RegExp(`^\\s*${escRe(nome)}\\s*$`, 'i') : new RegExp(escRe(nome), 'i');
  return page.getByRole('button', { name: re }).or(page.getByRole('link', { name: re })).or(page.getByRole('tab', { name: re }))
    .or(page.getByRole('menuitem', { name: re })).or(page.getByText(re));
}

async function primeiroVisivel(l: Locator): Promise<Locator | null> {
  const n = await l.count().catch(() => 0);
  for (let i = 0; i < Math.min(n, 10); i++) if (await l.nth(i).isVisible().catch(() => false)) return l.nth(i);
  return null;
}

async function acharFechar(page: Page): Promise<{ nome: string; alvo: Locator } | null> {
  for (const nome of op.fechar) {
    const alvo = await primeiroVisivel(alvoPorNome(page, nome, true));
    if (alvo) return { nome, alvo };
  }
  return null;
}

type EstadoMapa = { nome: string; acao: string; url: string; prints: string[]; elementos: string[]; aria?: string; dialogos: string[]; aviso?: string };
const estados: EstadoMapa[] = [];
const fechados: { nome: string; cliques: number }[] = [];

/** Espera a sobreposição aparecer (tour costuma vir atrasado), registra como estado e fecha. */
async function fecharSobreposicoes(page: Page, registrar: boolean) {
  if (!op.fechar.length) return;
  const fim = Date.now() + op.espera_sobreposicao_ms;
  let achado = await acharFechar(page);
  while (!achado && Date.now() < fim) { await page.waitForTimeout(250); achado = await acharFechar(page); }
  let cliques = 0;
  while (achado && cliques < 8) {
    if (registrar && cliques === 0) {
      estadoAtual = 'sobreposição';
      const ids = await coletar(page);
      estados.push({ nome: 'sobreposição', acao: `apareceu sozinha; fechada com "${achado.nome}"`, url: limparUrl(page.url()),
        prints: [await print(page, 'sobreposicao')], elementos: ids, aria: await aria(page, true), dialogos: estrutura.dialogos.slice() });
    }
    await achado.alvo.click({ timeout: 5000 }).catch(() => undefined);
    cliques++;
    await page.waitForTimeout(400);
    await esperarRede(page, 3000);
    const reg = fechados.find((f) => f.nome === achado!.nome);
    if (reg) reg.cliques++; else if (registrar) fechados.push({ nome: achado.nome, cliques: 1 });
    achado = await acharFechar(page);
  }
  if (achado) avisos.push(`sobreposição continuou aberta depois de ${cliques} cliques em "${achado.nome}"`);
  estadoAtual = 'inicial';
}

async function aria(page: Page, soDialogo = false): Promise<string | undefined> {
  try {
    let alvo = page.locator('body');
    if (soDialogo) {
      const d = await primeiroVisivel(page.locator('[role=dialog],[role=alertdialog],[aria-modal=true],dialog[open]'));
      if (d) alvo = d;
    }
    return mascarar(await alvo.ariaSnapshot({ timeout: 10_000 }));
  } catch {
    if (!avisos.includes('snapshot de acessibilidade indisponível (Playwright < 1.49?)'))
      avisos.push('snapshot de acessibilidade indisponível (Playwright < 1.49?)');
    return undefined;
  }
}

async function abrir(page: Page) {
  await page.goto(op.rota, { waitUntil: 'domcontentloaded', timeout: 60_000 });
  await page.waitForLoadState('load', { timeout: 15_000 }).catch(() => undefined);
  await esperarRede(page, 10_000);
}

function saiuDoSite(page: Page): string | null {
  try {
    const esperado = new URL(run.base_url ?? page.url()).host;
    const atual = new URL(page.url()).host;
    return atual && atual !== esperado ? atual : null;
  } catch { return null; }
}

async function estadoDeclarado(page: Page, ed: EstadoDeclarado) {
  estadoAtual = 'inicial';
  await abrir(page);
  await fecharSobreposicoes(page, false);
  const urlAntes = page.url();
  estadoAtual = ed.nome;
  const alvo = (await primeiroVisivel(alvoPorNome(page, ed.clicar, true))) ?? (await primeiroVisivel(alvoPorNome(page, ed.clicar, false)));
  if (!alvo) {
    estados.push({ nome: ed.nome, acao: `clicar "${ed.clicar}"`, url: limparUrl(page.url()), prints: [], elementos: [], dialogos: [],
      aviso: `não achei "${ed.clicar}" visível na tela` });
    estadoAtual = 'inicial';
    return;
  }
  await alvo.click({ timeout: 8000 }).catch((e) => avisos.push(`estado ${ed.nome}: clique falhou (${String(e.message).split('\n')[0].slice(0, 80)})`));
  await page.waitForTimeout(600);
  await esperarRede(page, 6000);
  const ids = await coletar(page);
  const navegou = page.url() !== urlAntes;
  estados.push({
    nome: ed.nome, acao: `clicar "${ed.clicar}"${navegou ? ' (navegou)' : ''}`, url: limparUrl(page.url()),
    prints: [await print(page, `estado-${ed.nome}`)], elementos: ids, aria: await aria(page, true),
    dialogos: [...(await page.evaluate(() => [...document.querySelectorAll('[role=dialog],[role=alertdialog],[aria-modal=true],dialog[open]')]
      .filter((d) => (d as HTMLElement).offsetParent !== null || getComputedStyle(d).position === 'fixed')
      .map((d) => (d.getAttribute('aria-label') || d.querySelector('h1,h2,h3')?.textContent || 'diálogo').trim().slice(0, 80))))],
  });
  await page.keyboard.press('Escape').catch(() => undefined);
  estadoAtual = 'inicial';
}

// ---------------------------------------------------------------- links

type LinkVisitado = { href: string; status?: number; final?: string; titulo?: string; erro?: string };
async function visitarLinks(page: Page): Promise<LinkVisitado[]> {
  const base = new URL(run.base_url ?? page.url());
  const vistos = new Set<string>();
  const fila: string[] = [];
  for (const e of elementos.values()) {
    if (!e.href || e.papel !== 'link' || NAO_VISITAR.test(e.nome) || NAO_VISITAR.test(e.href)) continue;
    let u: URL;
    try { u = new URL(e.href.replace(/\{\{[^}]*\}\}|<[^>]*>/g, 'x')); } catch { continue; }
    if (u.host !== base.host || !/^https?:$/.test(u.protocol)) continue;
    const chave = u.pathname + u.search;
    if (vistos.has(chave)) continue;
    vistos.add(chave);
    fila.push(chave);
  }
  const res: LinkVisitado[] = [];
  estadoAtual = 'links';
  for (const destino of fila.slice(0, op.max_links)) {
    try {
      const resp = await page.goto(destino, { waitUntil: 'domcontentloaded', timeout: 20_000 });
      await esperarRede(page, 3000);
      const fora = saiuDoSite(page);
      res.push({ href: limparUrl(new URL(destino, base).href), status: resp?.status(),
        final: fora ? `${fora} (fora do site)` : limparUrl(page.url()), titulo: mascarar(await page.title()).slice(0, 100) });
    } catch (e) {
      res.push({ href: limparUrl(new URL(destino, base).href), erro: String((e as Error).message).split('\n')[0].slice(0, 120) });
    }
  }
  if (fila.length > op.max_links) avisos.push(`links internos: visitei ${op.max_links} de ${fila.length}`);
  estadoAtual = 'inicial';
  return res;
}

// ---------------------------------------------------------------- simulação de falha

const simulacoes = op.simular.map((s) => ({ ...s, vezes: 0 }));

function removerChaves(v: unknown, chaves: string[]): void {
  if (Array.isArray(v)) { v.forEach((x) => removerChaves(x, chaves)); return; }
  if (v && typeof v === 'object') {
    for (const k of Object.keys(v as object)) {
      if (chaves.includes(k)) delete (v as Record<string, unknown>)[k];
      else removerChaves((v as Record<string, unknown>)[k], chaves);
    }
  }
}

async function simular(page: Page) {
  if (!simulacoes.length) return;
  await page.route('**/*', async (route) => {
    const req = route.request();
    const s = simulacoes.find((x) => (x.metodo === '*' || x.metodo === req.method()) && req.url().includes(x.contem));
    if (!s) return route.fallback();
    s.vezes++;
    if (s.status) {
      return route.fulfill({ status: s.status, contentType: 'application/json',
        body: JSON.stringify({ erro: 'falha simulada pelo qa explorar' }) });
    }
    const resp = await route.fetch();
    try {
      const json = await resp.json();
      removerChaves(json, s.remover ?? []);
      return route.fulfill({ response: resp, json });
    } catch {
      return route.fulfill({ response: resp });
    }
  });
}

// ---------------------------------------------------------------- execução

test('explorar', async ({ page, context }, info) => {
  const perfil = (info.project.metadata as { perfil?: string }).perfil ?? info.project.name;
  fs.mkdirSync(path.join(SAIDA, 'telas'), { recursive: true });
  const t0 = Date.now();
  if (!op.sem_sessao) {
    for (const { origin, itens } of sessionStorageSalvo(perfil)) {
      await context.addInitScript(({ origin, itens }) => {
        if (location.origin !== origin) return;
        const dados = JSON.parse(itens) as Record<string, string>;
        for (const [k, v] of Object.entries(dados)) if (sessionStorage.getItem(k) === null) sessionStorage.setItem(k, v);
      }, { origin, itens });
    }
  }
  ouvir(page);
  await simular(page);
  let tituloTela = '';
  let urlTela = '';
  const gravar = async (extra: Record<string, unknown>) => {
    await Promise.allSettled(pendentes);
    const dados = {
      versao: 1, tela: op.tela, perfil, rota: op.rota, quando: new Date().toISOString(), duracao_s: Math.round((Date.now() - t0) / 1000),
      titulo: tituloTela, url_final: urlTela || limparUrl(page.url()),
      opcoes: { fechar: op.fechar, estados: op.estados.map((e) => e.nome), visitar_links: op.visitar_links, com_valores: op.com_valores },
      sobreposicoes_fechadas: fechados, simulacoes, estrutura, elementos: [...elementos.values()], estados, chamadas, erros,
      navegacoes: navegacoes.slice(0, 50), avisos, ...extra,
    };
    fs.writeFileSync(path.join(SAIDA, 'bruto.json'), JSON.stringify(dados, null, 1), 'utf-8');
  };

  try {
    log(`abrindo ${op.rota} como ${perfil}`);
    await abrir(page);
    const fora = saiuDoSite(page);
    if (fora) {
      await gravar({ erro: `saiu do site: ${fora}` });
      throw new Error(`saiu do site: ${fora} (sessão vencida? rode qa login --perfil ${perfil})`);
    }
    tituloTela = mascarar(await page.title().catch(() => '')).slice(0, 120);
    urlTela = limparUrl(page.url());
    await fecharSobreposicoes(page, true);

    estadoAtual = 'inicial';
    const rolagem = await rolar(page);
    const inteira = rolagem.modo === 'página' ? await print(page, 'pagina-inteira', true) : undefined;
    const ariaTela = await aria(page);
    if (ariaTela) fs.writeFileSync(path.join(SAIDA, 'aria.yml'), ariaTela, 'utf-8');
    estados.unshift({ nome: 'inicial', acao: 'abrir a rota', url: limparUrl(page.url()), prints: inteira ? [inteira, ...rolagem.prints] : rolagem.prints,
      elementos: [...elementos.values()].filter((e) => e.estados.includes('inicial')).map((e) => e.id), dialogos: [] });
    log(`tela inicial: ${elementos.size} elementos, ${chamadas.length} chamadas de API`);

    for (const ed of op.estados) {
      log(`estado ${ed.nome}: clicar "${ed.clicar}"`);
      await estadoDeclarado(page, ed);
    }
    for (const est of estados) if (est.aria && est.nome !== 'inicial') {
      fs.writeFileSync(path.join(SAIDA, `aria-${est.nome.replace(/[^\w-]+/g, '-')}.yml`), est.aria, 'utf-8');
      delete est.aria;
    }

    const links = op.visitar_links ? await visitarLinks(page) : [];
    if (op.visitar_links) log(`links visitados: ${links.length}`);
    await gravar({ rolagem: { modo: rolagem.modo, trechos: rolagem.passos, altura: rolagem.altura }, links_visitados: links });
  } catch (e) {
    if (!fs.existsSync(path.join(SAIDA, 'bruto.json'))) {
      const msg = mascarar(String((e as Error).message ?? e).split('\n')[0]).slice(0, 200);
      await gravar({ erro: `parou: ${msg}` }).catch(() => undefined);
    }
    throw e;
  }
  log(`pronto em ${Math.round((Date.now() - t0) / 1000)}s`);
});
