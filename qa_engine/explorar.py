"""qa explorar <tela>: mapa da tela por perfil (elementos com locator conferido, links, estados, APIs, erros)
e coleção do Postman. Sem IA. O navegador só observa; a higiene roda no navegador e de novo aqui."""
from __future__ import annotations

import json
import shutil
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__
from . import executar as ex
from . import higiene as hg
from . import postman as pm
from .config import Config, ErroConfig, Perfil

CONFIG_TS = Path(".qa") / "motor" / "explorar" / "explorar.config.ts"
PONTEIRO = "ultima.txt"
INDICE = "MAPA.md"


# ---------------------------------------------------------------- opções

def ler_simulacao(texto: str) -> dict:
    """"GET profiles/inventory=500" ou "GET profiles/inventory=remover:label,name" (método opcional)."""
    if "=" not in texto:
        raise ErroConfig(f"--simular '{texto}': use \"MÉTODO trecho-da-url=500\" ou \"MÉTODO trecho=remover:campo1,campo2\"")
    alvo, acao = texto.rsplit("=", 1)
    partes = alvo.strip().split(None, 1)
    metodo, contem = (partes[0].upper(), partes[1]) if len(partes) == 2 else ("*", partes[0] if partes else "")
    if not contem.strip() or contem.strip().upper() in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"):
        raise ErroConfig(f"--simular '{texto}': falta o trecho da URL")
    acao = acao.strip()
    if acao.isdigit() and 100 <= int(acao) <= 599:
        return {"metodo": metodo, "contem": contem.strip(), "status": int(acao)}
    if acao.lower().startswith("remover:") and acao[8:].strip():
        return {"metodo": metodo, "contem": contem.strip(), "remover": [c.strip() for c in acao[8:].split(",") if c.strip()]}
    raise ErroConfig(f"--simular '{texto}': depois do = vem um status (500) ou remover:campo1,campo2")


def opcoes(cfg: Config, tela: str, rota: str | None = None, fechar: list[str] | None = None,
           visitar_links: bool = False, com_valores: bool = False, sem_sessao: bool = False,
           simular: list[str] | None = None) -> dict:
    exp = cfg.explorar or {}
    telas = exp.get("telas") or {}
    if tela and not all(c.isalnum() or c in "-_" for c in tela):
        raise ErroConfig(f"nome de tela inválido: '{tela}' (use letras, números, - e _)")
    dt = telas.get(tela) or {}
    if not isinstance(dt, dict):
        raise ErroConfig(f"explorar.telas.{tela} precisa ser um mapa (rota, estados)")
    rota_final = rota or dt.get("rota")
    if not rota_final:
        conhecidas = ", ".join(telas) or "nenhuma"
        raise ErroConfig(f"tela '{tela}' sem rota: informe --rota /caminho ou defina explorar.telas.{tela}.rota "
                         f"no qa.config.yaml (telas definidas: {conhecidas})")
    estados = []
    for i, e in enumerate(dt.get("estados") or []):
        if not isinstance(e, dict) or not e.get("nome") or not e.get("clicar"):
            raise ErroConfig(f"explorar.telas.{tela}.estados[{i}] precisa de nome e clicar")
        estados.append({"nome": str(e["nome"]), "clicar": str(e["clicar"])})
    lista_fechar = list(fechar) if fechar else [str(x) for x in (dt.get("fechar") or exp.get("fechar") or [])]
    return {
        "tela": tela, "rota": str(rota_final), "fechar": lista_fechar, "estados": estados,
        "visitar_links": bool(visitar_links or dt.get("visitar_links") or exp.get("visitar_links")),
        "com_valores": bool(com_valores), "sem_sessao": bool(sem_sessao),
        "limite_s": float(exp.get("limite_s", 300)),
        "max_rolagens": int(exp.get("max_rolagens", 40)),
        "max_elementos": int(exp.get("max_elementos", 400)),
        "max_links": int(exp.get("max_links", 30)),
        "espera_sobreposicao_ms": int(exp.get("espera_sobreposicao_ms", 4000)),
        "simular": [ler_simulacao(s) for s in (simular or [])],
    }


def pasta_tela(cfg: Config, tela: str) -> Path:
    return cfg.raiz / str((cfg.explorar or {}).get("pasta", "mapa")) / tela


# ---------------------------------------------------------------- processamento

def _tipo_link(href: str, base: str) -> str:
    if href.startswith("mailto:"):
        return "e-mail"
    if href.startswith("tel:"):
        return "telefone"
    if href.startswith("javascript:"):
        return "javascript"
    try:
        u, b = urlsplit(href), urlsplit(base)
    except ValueError:
        return "outro"
    if not u.scheme:
        return "interno"
    if u.netloc == b.netloc:
        return "âncora" if u.fragment and not u.path.strip("/") else "interno"
    return "externo"


def _caminho(url: str) -> str:
    u = urlsplit(url)
    return (u.path or "/") + (f"?{u.query}" if u.query else "")


def processar(bruto: dict, cfg: Config) -> dict:
    """bruto.json do navegador -> mapa (dados prontos para mapa.md, MAPA.md e Postman)."""
    bruto = hg.limpar_bruto(bruto)
    els = sorted(bruto.get("elementos", []), key=lambda e: (e.get("y", 0), int(e.get("id", 0))))
    visitados = {lk.get("href"): lk for lk in bruto.get("links_visitados", [])}
    links = []
    for e in els:
        if e.get("papel") != "link" or not e.get("href"):
            continue
        lk = {"nome": e.get("nome", ""), "href": e["href"], "tipo": _tipo_link(e["href"], cfg.base_url),
              "nova_aba": e.get("alvo") == "_blank", "secao": e.get("secao", "")}
        v = visitados.get(e["href"])
        if v:
            lk.update({k: v.get(k) for k in ("status", "final", "titulo", "erro") if v.get(k) is not None})
        links.append(lk)
    eps = pm.endpoints(bruto.get("chamadas", []))
    hosts_app = [str(h) for h in ((cfg.explorar or {}).get("hosts_app") or [])]
    for e in eps:
        e["terceiro"] = not pm.do_app(e["host"], cfg.base_url, hosts_app)
    erros = bruto.get("erros", [])
    achados = []
    for e in eps:
        if e["com_erro"] and not e["terceiro"]:
            st = ", ".join(map(str, e["status"])) or "; ".join(sorted(set(e["falhas"])))[:80]
            achados.append(f"API {e['metodo']} {e['caminho']} respondeu {st}")
    # console da própria tela (visitas de links ficam fora); repetidos viram um só, com contagem
    vistos: dict[str, int] = {}
    recursos = 0
    for er in erros:
        if er["tipo"] not in ("console", "exceção") or er.get("estado") == "links":
            continue
        if er["texto"].startswith("Failed to load resource"):
            recursos += 1
            continue
        k = f"{er['tipo']}: {er['texto'][:140]}"
        vistos[k] = vistos.get(k, 0) + 1
    achados += [k + (f" ({n}x)" if n > 1 else "") for k, n in vistos.items()]
    if recursos:
        achados.append(f"console: {recursos} recurso(s) que não carregaram (veja APIs e links com erro)")
    quebrados: dict[str, str] = {}
    for lk in links:
        if (lk.get("status") or 0) >= 400 or lk.get("erro"):
            quebrados.setdefault(f"link \"{lk['nome']}\" ({_caminho(lk['href'])})", str(lk.get("status") or lk.get("erro")))
    achados += [f"{k} -> {v}" for k, v in quebrados.items()]
    sem_papel = [e for e in els if e.get("sem_papel") and e.get("visivel")]
    if sem_papel:
        achados.append(f"{len(sem_papel)} elemento(s) clicável(is) sem papel acessível (div/span com clique): "
                       + ", ".join(f"\"{e['nome'][:40]}\"" for e in sem_papel[:4]))
    sem_nome = [e for e in els if e.get("papel") and not e.get("nome") and e.get("visivel")]
    if sem_nome:
        achados.append(f"{len(sem_nome)} elemento(s) sem nome acessível ({', '.join(sorted({e['papel'] for e in sem_nome}))})")
    est = bruto.get("estrutura") or {}
    for s in bruto.get("simulacoes", []):
        if not s.get("vezes"):
            achados.append(f"simulação {s['metodo']} {s['contem']} não casou com nenhuma requisição (confira o trecho da URL)")
    if est.get("imagens_sem_alt"):
        achados.append(f"{est['imagens_sem_alt']} imagem(ns) visível(is) sem alt")
    ambiguos = [e for e in els if not e.get("unico")]
    terceiros_erro = [e for e in eps if e["terceiro"] and e["com_erro"]]
    if terceiros_erro:
        achados.append(f"terceiros com erro (não é do app): " + ", ".join(
            f"{urlsplit(e['host']).hostname}{e['caminho']}" for e in terceiros_erro[:3]))
    app = [e for e in eps if not e["terceiro"]]
    resumo = {
        "elementos": len(els), "unicos": len(els) - len(ambiguos), "ambiguos": len(ambiguos),
        "links": len(links), "endpoints": len(app), "terceiros": len(eps) - len(app),
        "endpoints_com_erro": sum(e["com_erro"] for e in app),
        "chamadas": len(bruto.get("chamadas", [])), "erros_console": sum(er["tipo"] == "console" for er in erros),
        "excecoes": sum(er["tipo"] == "exceção" for er in erros), "sem_papel": len(sem_papel),
    }
    eps_saida = [{k: v for k, v in e.items() if k not in ("exemplo", "query")} for e in eps]
    return {
        "versao": 1, "qa_engine": __version__, "tela": bruto.get("tela"), "perfil": bruto.get("perfil"),
        "quando": bruto.get("quando"), "duracao_s": bruto.get("duracao_s"), "rota": bruto.get("rota"),
        "titulo": bruto.get("titulo"), "url_final": bruto.get("url_final"),
        "sobreposicoes_fechadas": bruto.get("sobreposicoes_fechadas", []), "rolagem": bruto.get("rolagem") or {},
        "simulacoes": bruto.get("simulacoes", []),
        "estrutura": est, "estados": bruto.get("estados", []), "elementos": els, "links": links,
        "endpoints": eps_saida, "erros": erros, "achados": achados, "avisos": bruto.get("avisos", []),
        "opcoes": bruto.get("opcoes", {}), "resumo": resumo, "_endpoints": eps, "_chamadas": bruto.get("chamadas", []),
    }


def chave_elemento(e: dict) -> str:
    return f"{e.get('papel') or e.get('tag')}|{e.get('nome', '')}|{e.get('secao', '')}"


def chave_endpoint(e: dict) -> str:
    return f"{e['metodo']} {e['caminho']}"


# ---------------------------------------------------------------- escrita

def _md_cel(s) -> str:
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ")


def mapa_md(m: dict) -> str:
    r = m["resumo"]
    L = [f"# Mapa: {m['tela']} · perfil {m['perfil']}", "",
         f"Rota `{m['rota']}` · título \"{m['titulo']}\" · {m['quando'][:16].replace('T', ' ')} UTC · {m['duracao_s']}s · qa-engine {m['qa_engine']}",
         f"Resumo: {r['elementos']} elementos ({r['unicos']} com locator único) · {r['links']} links · "
         f"{r['endpoints']} endpoints do app ({r.get('terceiros', 0)} de terceiros, {r['chamadas']} chamadas) · {r['erros_console']} erro(s) no console"]
    if m["sobreposicoes_fechadas"]:
        L.append("Sobreposições fechadas: " + ", ".join(f"\"{f['nome']}\" ({f['cliques']} clique(s))" for f in m["sobreposicoes_fechadas"]))
    rg = m["rolagem"]
    if rg:
        L.append(f"Rolagem: {rg.get('modo')}, {rg.get('trechos')} trecho(s), altura {rg.get('altura')}px")
    if m.get("simulacoes"):
        L += ["", "## Falha simulada (só neste navegador; o servidor não foi tocado)"]
        for s in m["simulacoes"]:
            acao = f"respondeu {s['status']}" if s.get("status") else f"respondeu sem os campos {', '.join(s.get('remover', []))}"
            L.append(f"- {s['metodo']} …{s['contem']}… {acao}: {s.get('vezes', 0)} vez(es)")
        L.append("- Como a tela reagiu: veja \"Mensagens na tela\", os prints e o aria.yml (texto de tudo que está visível).")
    alertas = (m["estrutura"] or {}).get("alertas") or []
    if alertas:
        L += ["", "## Mensagens na tela (avisos e status visíveis)", *[f"- \"{a}\"" for a in alertas]]
    if m["achados"]:
        L += ["", "## Achados", *[f"- {a}" for a in m["achados"]]]
    est = m["estrutura"]
    if est.get("titulos") or est.get("regioes"):
        L += ["", "## Estrutura"]
        for t in est.get("titulos", []):
            L.append(f"{'  ' * (max(1, t['nivel']) - 1)}- h{t['nivel']} {t['texto']}")
        regs = [f"{r['tipo']}" + (f" \"{r['nome']}\"" if r.get("nome") else "") for r in est.get("regioes", [])]
        if regs:
            L.append("- regiões: " + ", ".join(regs))
    L += ["", "## Elementos por seção", "Locator conferido no navegador: aponta para aquele elemento. "
          "Ambíguo = mais de um igual (usa .nth); prefira pedir test id ao time. "
          "\"Só em\" vazio = aparece na tela inicial.", ""]
    por_secao: dict[str, list] = {}
    for e in m["elementos"]:
        por_secao.setdefault(e.get("secao") or "(sem seção)", []).append(e)
    for secao, lista in por_secao.items():
        L += [f"### {secao}", "", "| Papel | Nome | Locator sugerido | Único | Só em |", "|---|---|---|---|---|"]
        for e in lista:
            papel = e.get("papel") or f"({e.get('tag')}{', sem papel' if e.get('sem_papel') else ''})"
            extra = "" if e.get("visivel") else " (oculto)"
            unico = "sim" if e.get("unico") else f"ambíguo ({e.get('ocorrencias') or '?'})"
            est = e.get("estados", [])
            so_em = "" if "inicial" in est else ", ".join(est)
            L.append(f"| {_md_cel(papel)} | {_md_cel(e.get('nome'))}{extra} | `{_md_cel(e.get('locator'))}` | {unico} | {_md_cel(so_em)} |")
        L.append("")
    if m["links"]:
        L += ["## Links", "", "| Nome | Destino | Tipo | Visitado |", "|---|---|---|---|"]
        for lk in m["links"]:
            dest = _caminho(lk["href"]) if lk["tipo"] == "interno" else lk["href"]
            vis = ""
            if lk.get("status") is not None or lk.get("erro"):
                vis = f"{lk.get('status') or lk.get('erro')}"
                if lk.get("final") and _caminho(lk["final"]) != _caminho(lk["href"]):
                    vis += f" → {_caminho(lk['final']) if '://' in lk['final'] else lk['final']}"
            L.append(f"| {_md_cel(lk['nome'])} | {_md_cel(dest)} | {lk['tipo']}{' (nova aba)' if lk['nova_aba'] else ''} | {_md_cel(vis)} |")
        L.append("")
    app = [e for e in m["endpoints"] if not e.get("terceiro")]
    terceiros = [e for e in m["endpoints"] if e.get("terceiro")]
    if app:
        L += ["## APIs do app", "", "| Método | Caminho | Status | Chamadas | ms médio | Estados | Autenticação |", "|---|---|---|---|---|---|---|"]
        for e in app:
            host = urlsplit(e["host"]).netloc
            st = ", ".join(map(str, e["status"])) or ("falha" if e["falhas"] else "-")
            L.append(f"| {e['metodo']} | {_md_cel(host + e['caminho'])} | {st} | {e['chamadas']} | {e['ms_medio'] or '-'} | "
                     f"{_md_cel(', '.join(e['estados']))} | {', '.join(e['auth']) or '-'} |")
        L += ["", "Coleção do Postman: `api/colecao.postman.json` + `api/ambiente.postman.json` (preencha token/cookie no ambiente).", ""]
    if terceiros:
        hosts: dict[str, int] = {}
        for e in terceiros:
            h = urlsplit(e["host"]).hostname or "?"
            hosts[h] = hosts.get(h, 0) + e["chamadas"]
        L += ["## Terceiros (telemetria, login, CDN)",
              "Fora dos achados e da coleção. Se algum é do app, liste em explorar.hosts_app.", "",
              *[f"- {h}: {n} chamada(s)" for h, n in sorted(hosts.items())], ""]
    outros = [s for s in m["estados"] if s["nome"] != "inicial"]
    if outros:
        L += ["## Estados", ""]
        ids = {e["id"]: e for e in m["elementos"]}
        for s in outros:
            L.append(f"### {s['nome']}: {s['acao']}")
            if s.get("aviso"):
                L.append(f"- AVISO: {s['aviso']}")
            if s.get("dialogos"):
                L.append(f"- diálogo: {', '.join(s['dialogos'])}")
            so_aqui = [ids[i] for i in s.get("elementos", []) if i in ids and "inicial" not in ids[i].get("estados", [])]
            for e in so_aqui[:25]:
                L.append(f"- {e.get('papel') or e.get('tag')} \"{e.get('nome')}\": `{e.get('locator')}`")
            if s.get("prints"):
                L.append(f"- print: `{s['prints'][0]}`")
            L.append("")
    if m["avisos"]:
        L += ["## Avisos do explorador", *[f"- {a}" for a in m["avisos"]], ""]
    L += ["## Arquivos", "- `mapa.json` (tudo), `aria.yml` (snapshot de acessibilidade), `telas/` (prints por trecho), `api/`"]
    return "\n".join(L) + "\n"


def gravar_mapa(m: dict, pasta: Path, cfg: Config) -> None:
    eps, chamadas = m.pop("_endpoints"), m.pop("_chamadas")
    if not (cfg.explorar or {}).get("postman_terceiros"):
        eps = [e for e in eps if not e.get("terceiro")]
    (pasta / "mapa.json").write_text(json.dumps({**m, "chamadas": chamadas}, ensure_ascii=False, indent=1), encoding="utf-8")
    (pasta / "mapa.md").write_text(mapa_md(m), encoding="utf-8")
    if eps:
        nome = f"{cfg.projeto} · {m['tela']} · {m['perfil']} (qa explorar)"
        col, amb = pm.colecao(eps, nome, cfg.base_url, m["quando"])
        (pasta / "api").mkdir(exist_ok=True)
        (pasta / "api" / "colecao.postman.json").write_text(json.dumps(col, ensure_ascii=False, indent=1), encoding="utf-8")
        (pasta / "api" / "ambiente.postman.json").write_text(json.dumps(amb, ensure_ascii=False, indent=1), encoding="utf-8")
    (pasta / "bruto.json").unlink(missing_ok=True)  # o bruto já virou mapa.json (limpo duas vezes)


def _ler_mapa(pasta: Path) -> dict | None:
    try:
        return json.loads((pasta / "mapa.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def diferenca(antes: list[str], depois: list[str]) -> tuple[list[str], list[str]]:
    a, d = set(antes), set(depois)
    return sorted(d - a), sorted(a - d)


def indice_md(tela: str, execucao: str, mapas: dict[str, dict], falhas: dict[str, str], anterior: str | None,
              mapas_ant: dict[str, dict]) -> str:
    L = [f"# Mapa da tela {tela}", "", f"Última execução: `{execucao}` · perfis: {', '.join([*mapas, *falhas]) or '-'}", ""]
    for p, m in mapas.items():
        r = m["resumo"]
        L.append(f"- **{p}**: {r['elementos']} elementos ({r['unicos']} únicos) · {r['links']} links · {r['endpoints']} APIs"
                 f"{' (' + str(r['endpoints_com_erro']) + ' com erro)' if r['endpoints_com_erro'] else ''} · "
                 f"{len(m['achados'])} achado(s) · [mapa]({execucao}/{p}/mapa.md)")
    for p, motivo in falhas.items():
        L.append(f"- **{p}**: FALHOU ({motivo})")
    if len(mapas) > 1:
        L += ["", "## Diferenças entre perfis", "Elementos e APIs que só aparecem em alguns perfis.", ""]
        todos = {p: {chave_elemento(e) for e in m["elementos"]} for p, m in mapas.items()}
        apis = {p: {chave_endpoint(e) for e in m["endpoints"]} for p, m in mapas.items()}
        uniao_e = set().union(*todos.values())
        uniao_a = set().union(*apis.values())
        linhas = []
        for k in sorted(uniao_e):
            tem = [p for p in mapas if k in todos[p]]
            if len(tem) < len(mapas):
                papel, nome, secao = k.split("|", 2)
                linhas.append(f"- {papel} \"{nome}\" ({secao}): só em {', '.join(tem)}")
        for k in sorted(uniao_a):
            tem = [p for p in mapas if k in apis[p]]
            if len(tem) < len(mapas):
                linhas.append(f"- API {k}: só em {', '.join(tem)}")
        L += linhas[:60] or ["- nenhuma"]
        if len(linhas) > 60:
            L.append(f"- ... mais {len(linhas) - 60}")
    if anterior:
        L += ["", f"## Mudanças desde `{anterior}`", ""]
        algo = False
        for p, m in mapas.items():
            ant = mapas_ant.get(p)
            if not ant:
                continue
            ne, se = diferenca([chave_elemento(e) for e in ant["elementos"]], [chave_elemento(e) for e in m["elementos"]])
            na, sa = diferenca([chave_endpoint(e) for e in ant["endpoints"]], [chave_endpoint(e) for e in m["endpoints"]])
            if not (ne or se or na or sa):
                continue
            algo = True
            L.append(f"### {p}")
            L += [f"- novo: {k.replace('|', ' · ')}" for k in ne[:20]]
            L += [f"- sumiu: {k.replace('|', ' · ')}" for k in se[:20]]
            L += [f"- API nova: {k}" for k in na[:20]]
            L += [f"- API sumiu: {k}" for k in sa[:20]]
        if not algo:
            L.append("- nada mudou nos elementos e nas APIs")
    L += ["", "Para o Cursor: leia este arquivo e o mapa.md do perfil; use os locators sugeridos, não invente seletor "
          "(prompt `.qa/prompts/6-mapa-para-testes.md`)."]
    return "\n".join(L) + "\n"


def _resumo_terminal(p: str, m: dict) -> str:
    r = m["resumo"]
    partes = [f"{r['elementos']} elementos ({r['unicos']} únicos)", f"{r['links']} links",
              f"{r['endpoints']} APIs do app" + (f" ({r['endpoints_com_erro']} com erro)" if r['endpoints_com_erro'] else "")
              + (f" + {r['terceiros']} de terceiros" if r.get("terceiros") else "")]
    if r["erros_console"] or r["excecoes"]:
        partes.append(f"{r['erros_console'] + r['excecoes']} erro(s) no console")
    if m["sobreposicoes_fechadas"]:
        partes.append("fechou " + ", ".join(f"\"{f['nome']}\"" for f in m["sobreposicoes_fechadas"]))
    for s in m.get("simulacoes", []):
        partes.append(f"simulou {s['contem']} ({s.get('vezes', 0)}x)")
    alertas = (m["estrutura"] or {}).get("alertas") or []
    if alertas:
        partes.append(f"mensagem: \"{alertas[0][:60]}\"")
    estados_ok = [s["nome"] for s in m["estados"] if s["nome"] not in ("inicial", "sobreposição") and not s.get("aviso")]
    if estados_ok:
        partes.append(f"estados: {', '.join(estados_ok)}")
    return f"  OK {p:<16} " + " · ".join(partes)


def manter_ultimas(pasta: Path, n: int) -> None:
    execucoes = sorted([d for d in pasta.iterdir() if d.is_dir() and d.name[:8].isdigit()], key=lambda d: d.name)
    for d in execucoes[:-n] if n > 0 else []:
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- comando

def erro_do_log(log: Path) -> str:
    """Primeira linha de erro da última execução no log, com dica para os casos conhecidos."""
    try:
        texto = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "o explorador não gravou nada (veja explorar.log)"
    ultimo = texto.rsplit("\n$ ", 1)[-1]
    linha = next((l.strip() for l in ultimo.splitlines() if l.strip().startswith(("Error:", "TypeError:", "SyntaxError:"))), "")
    if not linha:
        return "o explorador não gravou nada (veja explorar.log)"
    if "Executable doesn't exist" in linha:
        return ("navegador do Playwright não instalado: rode qa setup, ou use o Edge do Windows "
                "(navegador.canal: msedge no qa.config.yaml, ou $env:QA_CANAL=\"msedge\")")
    return hg.mascarar(linha)[:200]


def explorar(cfg: Config, tela: str, perfis: list[Perfil], op: dict, headed: bool = False) -> tuple[int, list[str]]:
    config_ts = cfg.raiz / CONFIG_TS
    if not config_ts.exists():
        raise ErroConfig("explorador não instalado no projeto: rode qa setup (copia .qa/motor/explorar/)")
    t0 = time.time()
    linhas: list[str] = []
    if not op["sem_sessao"]:
        vencidas = [p for p in ex.sessoes(perfis) if ex.precisa_login(cfg, p) and not ex.sessao_valida(cfg, p.sessao)]
        if vencidas:
            linhas.append(f"  renovando sessão: {', '.join(p.sessao for p in vencidas)}")
            cod, ls = ex.login(cfg, vencidas, headed=headed)
            if cod != 0:
                return 1, linhas + ls
    raiz_tela = pasta_tela(cfg, tela + ("-simulado" if op.get("simular") else ""))  # não mistura com o mapa normal
    raiz_tela.mkdir(parents=True, exist_ok=True)
    anterior = (raiz_tela / PONTEIRO).read_text(encoding="utf-8").strip() if (raiz_tela / PONTEIRO).exists() else None
    if anterior and not (raiz_tela / anterior).is_dir():
        anterior = None
    execucao = datetime.now().strftime("%Y%m%d-%H%M%S")
    pasta = raiz_tela / execucao
    pasta.mkdir(parents=True)
    log = pasta / "explorar.log"
    mapas: dict[str, dict] = {}
    falhas: dict[str, str] = {}
    for p in perfis:
        sub = pasta / p.nome
        amb = dict(p.env)
        amb["QA_EXPLORAR"] = json.dumps(op, ensure_ascii=False)
        cod = ex.rodar_playwright(cfg, "explorar", [p], sub, log, headed=headed, env_extra=amb, config=config_ts,
                                  limite_s=op["limite_s"] + 60)
        bruto_arq = sub / "bruto.json"
        if not bruto_arq.exists():
            falhas[p.nome] = "passou do tempo limite" if cod == ex.TEMPO_LIMITE else erro_do_log(log)
            continue
        bruto = json.loads(bruto_arq.read_text(encoding="utf-8"))
        if bruto.get("erro"):
            dica = f"; sessão vencida? rode qa login --perfil {p.nome}" if "saiu do site" in bruto["erro"] else ""
            falhas[p.nome] = hg.mascarar(bruto["erro"])[:200] + dica
            bruto_arq.unlink(missing_ok=True)
            continue
        m = processar(bruto, cfg)
        gravar_mapa(m, sub, cfg)
        mapas[p.nome] = m
    mapas_ant = {}
    if anterior:
        for p in mapas:
            ma = _ler_mapa(raiz_tela / anterior / p)
            if ma:
                mapas_ant[p] = ma
    if mapas:  # execução que falhou em todos os perfis não apaga o índice do último mapa bom
        (raiz_tela / INDICE).write_text(indice_md(tela, execucao, mapas, falhas, anterior, mapas_ant), encoding="utf-8")
        (raiz_tela / PONTEIRO).write_text(execucao, encoding="utf-8")
    manter_ultimas(raiz_tela, int((cfg.explorar or {}).get("manter", 5)))

    rel = ex._rel
    linhas.insert(0, f"qa explorar {tela}: {len(mapas)}/{len(perfis)} perfil(is) | rota {op['rota']} | {time.time() - t0:.0f}s")
    for p, m in mapas.items():
        linhas.append(_resumo_terminal(p, m))
        if m["achados"]:
            linhas.append(f"     {len(m['achados'])} achado(s): {m['achados'][0][:100]}")
    for p, motivo in falhas.items():
        linhas.append(f"  x  {p:<16} {motivo}")
    if len(mapas) > 1:
        todos = [{chave_elemento(e) for e in m["elementos"]} for m in mapas.values()]
        so_alguns = set().union(*todos) - set.intersection(*todos)
        linhas.append(f"  diferenças entre perfis: {len(so_alguns)} elemento(s)")
    for p, m in mapas.items():
        ant = mapas_ant.get(p)
        if ant:
            ne, se = diferenca([chave_elemento(e) for e in ant["elementos"]], [chave_elemento(e) for e in m["elementos"]])
            na, sa = diferenca([chave_endpoint(e) for e in ant["endpoints"]], [chave_endpoint(e) for e in m["endpoints"]])
            linhas.append(f"  mudanças em {p} desde {anterior}: +{len(ne)}/-{len(se)} elementos, +{len(na)}/-{len(sa)} APIs")
    if mapas:
        linhas.append(f"  mapa: {rel(cfg, raiz_tela / INDICE)}")
    elif anterior:
        linhas.append(f"  o último mapa bom continua em {rel(cfg, raiz_tela / INDICE)} ({anterior})")
    for p, m in list(mapas.items())[:2]:
        if m["endpoints"]:
            linhas.append(f"  Postman ({p}): {rel(cfg, pasta / p / 'api' / 'colecao.postman.json')} (+ ambiente.postman.json)")
    if falhas:
        linhas.append(f"  log: {rel(cfg, log)}")
    return (1 if falhas else 0), linhas[:15]
