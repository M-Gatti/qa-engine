"""Monta o site do GitHub Pages da rotina diária: painel com números do dia, histórico,
falhas por tipo, instáveis e links para evidências e relatórios. Só biblioteca padrão.

Uso: python montar_pages.py <destino> <projeto> [<projeto> ...]
"""
from __future__ import annotations

import html
import json
import shutil
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

E = html.escape


def ler_historico(arq: Path) -> list[dict]:
    itens = []
    for linha in arq.read_text(encoding="utf-8").splitlines() if arq.exists() else []:
        try:
            itens.append(json.loads(linha))
        except json.JSONDecodeError:
            pass
    return itens


def instaveis(itens: list[dict]) -> list[tuple[str, str]]:
    por = defaultdict(list)
    for i in sorted(itens, key=lambda x: (x.get("data", ""), x.get("execucao", ""))):
        por[(i.get("perfil", ""), i.get("teste", ""))].append(i["status"])
    return sorted(k for k, v in por.items() if "instavel" in v[-5:] or ("falhou" in v[-5:] and "passou" in v[-5:]))


def grafico(dias: list[tuple[str, int, int]]) -> str:
    """Barras empilhadas por dia: passou (verde) e falhou (vermelho). SVG com viewBox, escala no CSS."""
    if not dias:
        return "<p class='vazio'>Sem histórico ainda: o gráfico aparece a partir da segunda execução.</p>"
    w, h, pad = 720, 220, 28
    n = len(dias)
    maximo = max(p + f for _, p, f in dias) or 1
    larg = (w - pad * 2) / n
    barras = []
    for i, (d, p, f) in enumerate(dias):
        x = pad + i * larg + larg * 0.18
        bw = larg * 0.64
        hp = (h - pad * 2) * p / maximo
        hf = (h - pad * 2) * f / maximo
        base = h - pad
        rot = f"{d[8:10]}/{d[5:7]}: {p} passaram, {f} falharam"
        barras.append(f"<g><title>{E(rot)}</title>"
                      f"<rect x='{x:.1f}' y='{base - hp:.1f}' width='{bw:.1f}' height='{hp:.1f}' rx='2' class='ok'/>"
                      f"<rect x='{x:.1f}' y='{base - hp - hf:.1f}' width='{bw:.1f}' height='{hf:.1f}' rx='2' class='bad'/></g>")
        if n <= 14 or i % max(1, n // 10) == 0 or i == n - 1:
            barras.append(f"<text x='{x + bw / 2:.1f}' y='{h - 8}' text-anchor='middle'>{d[8:10]}/{d[5:7]}</text>")
    return (f"<svg viewBox='0 0 {w} {h}' role='img' aria-label='Testes por dia: passaram e falharam'>"
            f"<line x1='{pad}' y1='{h - pad}' x2='{w - pad}' y2='{h - pad}' class='eixo'/>"
            f"<text x='{pad}' y='14' class='esc'>{maximo} testes</text>{''.join(barras)}</svg>")


def main() -> None:
    destino = Path(sys.argv[1])
    projetos = [Path(p) for p in sys.argv[2:]]
    destino.mkdir(parents=True, exist_ok=True)
    todos: list[dict] = []
    cartoes = []
    for proj in projetos:
        saida, nome = proj / "saida", proj.name
        alvo = destino / nome
        alvo.mkdir(parents=True, exist_ok=True)
        if (saida / "resumo.html").exists():
            shutil.copy2(saida / "resumo.html", alvo / "resumo.html")
        for pbi in sorted(p for p in saida.iterdir() if p.is_dir() and not p.name.startswith("_")) if saida.exists() else []:
            hist = ler_historico(pbi / "historico.jsonl")
            for i in hist:
                i["projeto"] = nome
            todos += hist
            if hist:
                (destino / "historico" / nome).mkdir(parents=True, exist_ok=True)
                shutil.copy2(pbi / "historico.jsonl", destino / "historico" / nome / f"{pbi.name}.jsonl")
            links = []
            if (pbi / "evidencias").exists():
                shutil.copytree(pbi / "evidencias", alvo / pbi.name / "evidencias", dirs_exist_ok=True)
                for f in sorted((pbi / "evidencias").iterdir()):
                    tipo = "PDF" if f.suffix == ".pdf" else "vídeo" if f.suffix in (".webm", ".mp4") else f.suffix[1:]
                    links.append(f"<a target='_blank' rel='noopener' href='{E(nome)}/{E(pbi.name)}/evidencias/{E(f.name)}'>{E(tipo)}: {E(f.stem.split('_')[2] if f.stem.count('_') >= 2 and tipo == 'vídeo' else f.stem)}</a>")
            ultima = (pbi / "ultima.txt").read_text().strip() if (pbi / "ultima.txt").exists() else ""
            for rel in sorted((pbi / ultima).glob("*/html")) if ultima else []:
                shutil.copytree(rel, alvo / pbi.name / "relatorio" / rel.parent.name, dirs_exist_ok=True)
                links.append(f"<a target='_blank' rel='noopener' href='{E(nome)}/{E(pbi.name)}/relatorio/{E(rel.parent.name)}/index.html'>relatório Playwright: {E(rel.parent.name)}</a>")
            ult = [i for i in hist if i.get("execucao") == ultima]
            ok = sum(i["status"] in ("passou", "instavel") for i in ult)
            estado = "ok" if ult and ok == len(ult) else "bad" if ult else "neutro"
            cartoes.append(
                f"<article class='card {estado}'><header><span class='pill'>{E(nome)}</span><h3>{E(pbi.name)}</h3></header>"
                f"<p class='placar'>{ok}<span>/{len(ult)}</span></p><p class='sub'>testes passaram na última execução"
                f"{' · perfis: ' + E(', '.join(sorted({i['perfil'] for i in ult}))) if ult else ''}</p>"
                f"<nav>{''.join(links) or '<span class=vazio>sem evidências</span>'}</nav></article>")

    hoje = datetime.now(timezone.utc).date()
    ultimos = [i for i in todos if i.get("data", "")[:10] >= (hoje - timedelta(days=29)).isoformat()]
    por_dia: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for i in ultimos:
        por_dia[i["data"][:10]][0 if i["status"] in ("passou", "instavel") else 1] += i["status"] != "pulado"
    dias = sorted((d, p, f) for d, (p, f) in por_dia.items())
    total = sum(p + f for _, p, f in dias)
    taxa = f"{100 * sum(p for _, p, _ in dias) / total:.0f}%" if total else "–"
    execucoes = len({(i.get("projeto"), i.get("execucao")) for i in ultimos})
    cats = Counter(i.get("categoria") or "outro" for i in ultimos if i["status"] == "falhou")
    inst = instaveis(todos)
    lista_cat = "".join(f"<li><span>{E(c)}</span><b>{n}</b></li>" for c, n in cats.most_common()) or "<li class='vazio'>nenhuma falha nos últimos 30 dias</li>"
    lista_inst = "".join(f"<li><span>{E(t[-80:])}</span><b>{E(p)}</b></li>" for p, t in inst[:8]) or "<li class='vazio'>nenhum teste instável</li>"
    agora = datetime.now(timezone.utc)

    (destino / "index.html").write_text(f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>qa-engine: rotina diária</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,600&family=IBM+Plex+Sans:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
:root{{color-scheme:light;--bg:#f4f0e8;--card:#fcfaf6;--ink:#141a2e;--mute:#535a69;--line:#e2dccf;--mist:#e6e8f2;--acc:#2f3f8f;--ok:#2d6145;--bad:#a8322d}}
*{{box-sizing:border-box;min-width:0}}body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 "IBM Plex Sans",system-ui,sans-serif}}
a{{color:inherit}}.wrap{{max-width:1080px;margin:0 auto;padding:0 max(4vw,16px)}}
.top{{background:var(--acc);color:#fff;padding:36px 0 30px}}.top h1{{font:500 clamp(30px,5vw,48px)/1.05 'Source Serif 4',sans-serif;margin:0 0 8px}}
.top p{{margin:0;opacity:.92;max-width:62ch}}.top .meta{{font-size:13px;margin-top:14px;opacity:.85}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:0 16px}}
.kpi{{padding:20px 16px 20px 0;border-bottom:1px solid var(--line)}}
.kpi b{{display:block;font:500 34px/1 'Source Serif 4',sans-serif}}.kpi span{{color:var(--mute);font-size:14px}}
h2{{font:500 22px/1.2 'Source Serif 4',sans-serif;margin:34px 0 12px}}
.fig{{background:var(--mist);border-radius:14px;padding:16px}}.fig svg{{width:100%;height:auto;display:block}}
svg .ok{{fill:var(--ok)}}svg .bad{{fill:var(--bad)}}svg .eixo{{stroke:var(--line)}}svg text{{fill:var(--mute);font:11px "IBM Plex Sans"}}
.leg{{display:flex;gap:16px;font-size:13px;color:var(--mute);margin-top:8px}}.leg i{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;border-top:4px solid var(--line)}}.card.ok{{border-top-color:var(--ok)}}.card.bad{{border-top-color:var(--bad)}}
.card h3{{margin:6px 0 0;font:500 18px 'Source Serif 4',sans-serif}}.pill{{font-size:12px;color:var(--mute)}}
.placar{{font:500 44px/1 'Source Serif 4',sans-serif;margin:12px 0 2px}}.placar span{{font-size:22px;color:var(--mute)}}.sub{{color:var(--mute);font-size:14px;margin:0 0 10px}}
.card nav{{display:flex;flex-wrap:wrap;gap:6px}}.card nav a{{font-size:13px;text-decoration:none;border:1px solid var(--line);border-radius:999px;padding:4px 10px}}.card nav a:hover{{border-color:var(--ok)}}
.duas{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:24px}}
ul.l{{list-style:none;margin:0;padding:0}}ul.l li{{display:flex;justify-content:space-between;gap:12px;padding:9px 0;border-bottom:1px solid var(--line);font-size:14px}}
.vazio{{color:var(--mute);font-size:14px}}footer{{margin:40px 0 30px;color:var(--mute);font-size:13px}}
</style></head><body>
<section class="top"><div class="wrap"><h1>Rotina diária de E2E</h1>
<p>O qa-engine roda sozinho todo dia, no GitHub Actions: testes Playwright por perfil, evidência em vídeo e PDF, análise das falhas. Projetos de demonstração, sem dado real.</p>
<p class="meta">Última execução: {agora:%d/%m/%Y %H:%M} UTC · <a target="_blank" rel="noopener" href="https://github.com/M-Gatti/qa-engine">código no GitHub</a></p></div></section>
<main class="wrap">
<div class="kpis"><div class="kpi"><b>{taxa}</b><span>aprovação em 30 dias</span></div><div class="kpi"><b>{total}</b><span>testes executados em 30 dias</span></div>
<div class="kpi"><b>{execucoes}</b><span>execuções</span></div><div class="kpi"><b>{len(inst)}</b><span>testes instáveis</span></div></div>
<h2>Testes por dia</h2><div class="fig">{grafico(dias)}<div class="leg"><span><i style="background:var(--ok)"></i>passaram</span><span><i style="background:var(--bad)"></i>falharam</span></div></div>
<h2>Última execução por suíte</h2><div class="cards">{''.join(cartoes)}</div>
<div class="duas"><div><h2>Falhas por tipo</h2><ul class="l">{lista_cat}</ul></div><div><h2>Instáveis</h2><ul class="l">{lista_inst}</ul></div></div>
<footer>Gerado por qa-engine. Cada falha é classificada pela mensagem de erro (elemento não encontrado, asserção, tempo esgotado, sessão, rede, massa); instável é o teste que passa e falha entre execuções.</footer>
</main></body></html>""", encoding="utf-8")
    print(f"publicar/: {len(projetos)} projeto(s), {len(todos)} linhas de histórico")


if __name__ == "__main__":
    main()
