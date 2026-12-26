"""Higiene dos dados do qa explorar: segunda passada (a primeira é no navegador, higiene.ts).
Nada de credencial ou dado pessoal chega ao mapa, ao Postman nem ao terminal."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qsl, quote, urlsplit

NOME_SENSIVEL = re.compile(
    r"(authori[sz]ation|cookie|token|secret|segredo|senha|passw(or)?d|pwd|api[-_]?key|apikey|chave|signature|assinatura|"
    r"session|sessao|sessão|csrf|xsrf|credential|credencial|bearer|^auth|[-_]auth|auth[-_]|^code$|^state$|nonce|"
    r"subscription-key|^sig$)", re.I)
CAMPO_PESSOAL = re.compile(
    r"^(e-?mail|email_?\w*|cpf|rg|cnpj|telefone|phone|celular|fone|whatsapp|nascimento|data_?nascimento|dt_?nascimento|"
    r"birth_?date|birthday|endereco|endereço|address|logradouro|cep|zip|matricula|matrícula|ra|nome|name|full_?name|"
    r"display_?name|nome_?completo|nome_?social|first_?name|given_?name|last_?name|surname|family_?name|sobrenome|usuario|"
    r"usuário|username|user_?name|login|upn|preferred_?username|mae|mãe|nome_?mae|pai|nome_?pai|foto|photo|avatar|ip)$", re.I)

MASCARAS = [
    (re.compile(r"eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*"), "<jwt>"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "<email>"),
    (re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"), "<cpf>"),
    (re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b"), "<cnpj>"),
    (re.compile(r"(?<![\w-])\d{11}(?![\w-])"), "<11 dígitos>"),
    (re.compile(r"\(?\b\d{2}\)?\s?9?\d{4}-\d{4}\b"), "<telefone>"),
    (re.compile(r"\b(?=[A-Za-z0-9_\-+/=]*\d)(?=[A-Za-z0-9_\-+/=]*[A-Za-z])[A-Za-z0-9_\-+/=]{32,}\b"), "<token>"),
]
_VARIAVEL = re.compile(r"^\{\{[a-z0-9_]+\}\}$|^(Bearer|Basic) \{\{[a-z0-9_]+\}\}$")


def mascarar(texto: str) -> str:
    for re_, troca in MASCARAS:
        texto = re_.sub(troca, texto)
    return texto


def variavel(nome: str) -> str:
    v = re.sub(r"[^a-z0-9]+", "_", nome.lower()).strip("_")
    return v or "valor"


def limpar_cabecalho(nome: str, valor: str) -> str:
    """Valor de cabeçalho já limpo continua igual; qualquer credencial que tenha escapado vira variável."""
    n = nome.lower()
    if _VARIAVEL.match(valor or ""):
        return valor
    if n in ("authorization", "proxy-authorization"):
        esquema = (valor or "").split(" ", 1)[0].lower()
        return {"bearer": "Bearer {{token}}", "basic": "Basic {{basic}}"}.get(esquema, "{{" + variavel(n) + "}}")
    if n == "cookie":
        return "{{cookie}}"
    if NOME_SENSIVEL.search(n):
        return "{{" + variavel(n) + "}}"
    return mascarar(str(valor))[:200]


def limpar_url(url: str) -> str:
    try:
        p = urlsplit(url)
    except ValueError:
        return mascarar(url)[:500]
    if not p.scheme:
        return mascarar(url)[:500]
    if p.scheme not in ("http", "https"):
        return f"{p.scheme}:{mascarar(url[len(p.scheme) + 1:].split('?')[0])}"[:200]
    partes = []
    for k, v in parse_qsl(p.query, keep_blank_values=True):
        if re.fullmatch(r"\{\{[a-z0-9_]+\}\}|<[^>]+>", v):
            partes.append(f"{quote(k)}={v}")
        elif NOME_SENSIVEL.search(k):
            partes.append(f"{quote(k)}={{{{{variavel(k)}}}}}")
        elif CAMPO_PESSOAL.match(k):
            partes.append(f"{quote(k)}=<{variavel(k)}>")
        else:
            partes.append(f"{quote(k)}={quote(mascarar(v), safe='<>{} ')}")
    host = p.hostname or ""
    if p.port:
        host += f":{p.port}"
    caminho = "/".join(mascarar(s) for s in p.path.split("/"))
    return f"{p.scheme}://{host}{caminho}{'?' + '&'.join(partes) if partes else ''}"[:500]


def limpar_exemplo(v: Any, chave: str = "", prof: int = 0) -> Any:
    if chave and NOME_SENSIVEL.search(chave):
        return "{{" + variavel(chave) + "}}" if not (isinstance(v, str) and _VARIAVEL.match(v)) else v
    if chave and CAMPO_PESSOAL.match(chave):
        return v if isinstance(v, str) and re.fullmatch(r"<[^>]+>", v) else f"<{variavel(chave)}>"
    if prof > 8:
        return "…"
    if isinstance(v, str):
        return mascarar(v)[:120]
    if isinstance(v, list):
        return [limpar_exemplo(x, "", prof + 1) for x in v[:2]]
    if isinstance(v, dict):
        return {k: limpar_exemplo(x, k, prof + 1) for k, x in list(v.items())[:60]}
    return v


def limpar_bruto(bruto: dict) -> dict:
    """Repassa todo o bruto.json do navegador: URLs, cabeçalhos, exemplos e textos."""
    for c in bruto.get("chamadas", []):
        c["url"] = limpar_url(c.get("url", ""))
        c["cabecalhos"] = {k: limpar_cabecalho(k, v) for k, v in (c.get("cabecalhos") or {}).items()}
        for lado in (c.get("corpo"), c.get("resposta")):
            if isinstance(lado, dict) and "exemplo" in lado:
                lado["exemplo"] = limpar_exemplo(lado["exemplo"])
    for e in bruto.get("elementos", []):
        for k in ("nome", "texto", "rotulo", "placeholder", "vizinho"):
            if e.get(k):
                e[k] = mascarar(e[k])
        if e.get("href"):
            e["href"] = limpar_url(e["href"]) if "://" in e["href"] else mascarar(e["href"])
    for er in bruto.get("erros", []):
        er["texto"] = mascarar(er.get("texto", ""))
    for lk in bruto.get("links_visitados", []):
        for k in ("href", "final"):
            if lk.get(k):
                lk[k] = limpar_url(lk[k]) if "://" in lk[k] else mascarar(lk[k])
        if lk.get("titulo"):
            lk["titulo"] = mascarar(lk["titulo"])
    bruto["url_final"] = limpar_url(bruto.get("url_final", ""))
    bruto["navegacoes"] = [limpar_url(u) for u in bruto.get("navegacoes", [])]
    bruto["titulo"] = mascarar(bruto.get("titulo", ""))
    return bruto
