// qa-engine: higiene do qa explorar. Tira segredo e dado pessoal ANTES de gravar qualquer coisa em disco.
// As mesmas regras existem em Python (qa_engine/higiene.py), que repassa tudo de novo antes de gerar o mapa.
// Copiado por "qa setup"; não editar aqui.

/** Nome de cabeçalho, parâmetro ou chave que carrega credencial. */
export const NOME_SENSIVEL =
  /(authori[sz]ation|cookie|token|secret|segredo|senha|passw(or)?d|pwd|api[-_]?key|apikey|chave|signature|assinatura|session|sessao|sessão|csrf|xsrf|credential|credencial|bearer|^auth|[-_]auth|auth[-_]|^code$|^state$|nonce|subscription-key|^sig$)/i;

/** Chave de JSON que costuma trazer dado pessoal. */
export const CAMPO_PESSOAL =
  /^(e-?mail|email_?\w*|cpf|rg|cnpj|telefone|phone|celular|fone|whatsapp|nascimento|data_?nascimento|dt_?nascimento|birth_?date|birthday|endereco|endereço|address|logradouro|cep|zip|matricula|matrícula|ra|nome|name|full_?name|display_?name|nome_?completo|nome_?social|first_?name|given_?name|last_?name|surname|family_?name|sobrenome|usuario|usuário|username|user_?name|login|upn|preferred_?username|mae|mãe|nome_?mae|pai|nome_?pai|foto|photo|avatar|ip)$/i;

/** Cabeçalhos do navegador que não interessam para a coleção. */
export const CABECALHO_RUIDO =
  /^(user-agent|sec-|accept-encoding|accept-language|referer|origin|connection|host|content-length|pragma|cache-control|priority|upgrade-insecure-requests|dnt|te|if-none-match|if-modified-since|:)/i;

const MASCARAS: [RegExp, string][] = [
  [/eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*/g, '<jwt>'],
  [/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, '<email>'],
  [/\b\d{3}\.\d{3}\.\d{3}-\d{2}\b/g, '<cpf>'],
  [/\b\d{2}\.\d{3}\.\d{3}\/\d{4}-\d{2}\b/g, '<cnpj>'],
  [/(?<![\w-])\d{11}(?![\w-])/g, '<11 dígitos>'],
  [/\(?\b\d{2}\)?\s?9?\d{4}-\d{4}\b/g, '<telefone>'],
  [/\b(?=[A-Za-z0-9_\-+/=]*\d)(?=[A-Za-z0-9_\-+/=]*[A-Za-z])[A-Za-z0-9_\-+/=]{32,}\b/g, '<token>'],
];

/** Mascara e-mail, CPF, CNPJ, telefone, JWT e token longo dentro de um texto. */
export function mascarar(texto: string): string {
  let t = texto;
  for (const [re, troca] of MASCARAS) t = t.replace(re, troca);
  return t;
}

export function variavel(nome: string): string {
  return nome.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '') || 'valor';
}

/** Cabeçalhos úteis, com credencial trocada por variável do Postman. */
export function limparCabecalhos(h: Record<string, string>): { cabecalhos: Record<string, string>; auth: string[] } {
  const cabecalhos: Record<string, string> = {};
  const auth: string[] = [];
  for (const [nome, valor] of Object.entries(h)) {
    const n = nome.toLowerCase();
    if (n === 'cookie') { auth.push('cookie'); cabecalhos['cookie'] = '{{cookie}}'; continue; }
    if (CABECALHO_RUIDO.test(n)) continue;
    if (n === 'authorization' || n === 'proxy-authorization') {
      const esquema = /^\s*(bearer|basic|negotiate|ntlm|digest)\s/i.exec(valor)?.[1]?.toLowerCase();
      if (esquema === 'bearer') { auth.push('bearer'); cabecalhos[n] = 'Bearer {{token}}'; }
      else if (esquema === 'basic') { auth.push('basic'); cabecalhos[n] = 'Basic {{basic}}'; }
      else { auth.push('authorization'); cabecalhos[n] = `{{${variavel(n)}}}`; }
      continue;
    }
    if (NOME_SENSIVEL.test(n)) { auth.push(n); cabecalhos[n] = `{{${variavel(n)}}}`; continue; }
    cabecalhos[n] = mascarar(String(valor)).slice(0, 200);
  }
  return { cabecalhos, auth };
}

/** URL sem credencial nem dado pessoal: parâmetro sensível vira variável; e-mail/CPF/token mascarados. */
export function limparUrl(bruta: string): string {
  let u: URL;
  try { u = new URL(bruta); } catch { return mascarar(bruta).slice(0, 500); }
  if (!/^https?:$/.test(u.protocol)) return `${u.protocol}${mascarar(bruta.slice(u.protocol.length).split('?')[0])}`.slice(0, 200);
  u.username = '';
  u.password = '';
  u.hash = '';
  const params = new URLSearchParams();
  for (const [k, v] of u.searchParams) {
    if (NOME_SENSIVEL.test(k)) params.append(k, `{{${variavel(k)}}}`);
    else if (CAMPO_PESSOAL.test(k)) params.append(k, `<${variavel(k)}>`);
    else params.append(k, mascarar(v));
  }
  const busca = params.toString().replace(/%7B%7B/g, '{{').replace(/%7D%7D/g, '}}').replace(/%3C/g, '<').replace(/%3E/g, '>');
  const caminho = u.pathname.split('/').map((s) => mascarar(decodeURIComponent(s))).join('/');
  return `${u.origin}${caminho}${busca ? '?' + busca : ''}`.slice(0, 500);
}

type Forma = string | Forma[] | { [k: string]: Forma };

/** Só a forma do JSON (chaves e tipos), sem valores. */
export function formaDe(v: unknown, prof = 0): Forma {
  if (prof > 6) return '…';
  if (v === null) return 'null';
  if (Array.isArray(v)) return v.length ? [formaDe(v[0], prof + 1)] : [];
  if (typeof v === 'object') {
    const o: Record<string, Forma> = {};
    for (const k of Object.keys(v as object).slice(0, 60)) o[k] = formaDe((v as Record<string, unknown>)[k], prof + 1);
    return o;
  }
  return typeof v;
}

/** Exemplo com valores, mascarado: chave sensível ou pessoal vira marcador; texto passa pelas máscaras. */
export function exemploDe(v: unknown, prof = 0, chave = ''): unknown {
  if (chave && NOME_SENSIVEL.test(chave)) return `{{${variavel(chave)}}}`;
  if (chave && CAMPO_PESSOAL.test(chave)) return `<${variavel(chave)}>`;
  if (prof > 6) return '…';
  if (v === null || typeof v === 'number' || typeof v === 'boolean') return v;
  if (typeof v === 'string') return mascarar(v).slice(0, 120);
  if (Array.isArray(v)) return v.slice(0, 2).map((x) => exemploDe(x, prof + 1));
  if (typeof v === 'object') {
    const o: Record<string, unknown> = {};
    for (const k of Object.keys(v as object).slice(0, 60)) o[k] = exemploDe((v as Record<string, unknown>)[k], prof + 1, k);
    return o;
  }
  return String(v);
}

/** Corpo de requisição: JSON (forma e, se pedido, exemplo), formulário (só nomes) ou texto (tamanho). */
export function limparCorpo(corpo: string | null, tipo: string, comValores: boolean): Record<string, unknown> | undefined {
  if (!corpo) return undefined;
  if (/json/i.test(tipo) || /^\s*[[{]/.test(corpo)) {
    try {
      const j = JSON.parse(corpo);
      return { tipo: 'json', forma: formaDe(j), ...(comValores ? { exemplo: exemploDe(j) } : {}) };
    } catch { /* não é JSON */ }
  }
  if (/x-www-form-urlencoded/i.test(tipo)) {
    const campos = [...new URLSearchParams(corpo).keys()];
    return { tipo: 'formulario', campos };
  }
  return { tipo: 'texto', bytes: corpo.length };
}
