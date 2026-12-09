"""Monta o site do GitHub Pages da rotina diária (spec 0020): painel com o estado de hoje, a tendência
de 30 dias, cada suíte com as evidências, falhas por tipo e instáveis. Também grava `resumo.json`,
que o portfólio lê para mostrar os números de verdade. Só biblioteca padrão.

Uso: python montar_pages.py <destino> <projeto> [<projeto> ...]

Cada <projeto> é a pasta de um projeto do qa-engine depois da rotina (com saida/<pbi>/historico.jsonl).
Opcional na pasta do projeto:
  painel.json      {"nome": "...", "alvo": "...", "cobre": "..."} para o cartão da suíte
  saida/indisponivel.txt  o alvo não subiu: a suíte aparece cinza e não conta como falha
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

E = html.escape
RAIZ = Path(__file__).resolve().parents[2]
FONTES = Path(__file__).resolve().parent / "fontes"
MARCA = Path(__file__).resolve().parent / "marca.svg"  # o mesmo MG do portfólio
OG = Path(__file__).resolve().parent / "og.png"  # prévia 1200×630 para LinkedIn e outros
PAINEL = "https://m-gatti.github.io/qa-engine/"
PORTFOLIO = "https://m-gatti.github.io/qa-portfolio/"
BRT = timezone(timedelta(hours=-3))
JANELA = 30
JANELA_INST = 10
OK = ("passou", "instavel")

NOMES_CATEGORIA = {
    "asserção": "Asserção de valor",
    "tempo esgotado": "Tempo esgotado",
    "rede/servidor": "Rede ou servidor",
    "elemento não encontrado": "Elemento não encontrado",
    "sessão/login": "Sessão ou login",
    "massa/dados": "Massa de dados",
    "outro": "Outro",
}


# ---------- dados ----------

def ler_historico(arq: Path) -> list[dict]:
    itens = []
    for linha in arq.read_text(encoding="utf-8").splitlines() if arq.exists() else []:
        try:
            i = json.loads(linha)
        except json.JSONDecodeError:
            continue
        if isinstance(i, dict) and i.get("data") and i.get("status"):
            itens.append(i)
    return itens


def dia_de(i: dict) -> str:
    return i.get("data", "")[:10]


def rotulo_dia(d: str) -> str:
    return f"{d[8:10]}/{d[5:7]}"


def versao() -> str:
    try:
        m = re.search(r'^version\s*=\s*"([^"]+)"', (RAIZ / "pyproject.toml").read_text(encoding="utf-8"), re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


def duracao(ms: int) -> str:
    s = round(ms / 1000)
    return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


def pct(p: int, t: int) -> str:
    return f"{100 * p / t:.1f}".replace(".", ",") + "%" if t else "–"


@dataclass
class Suite:
    projeto: str
    pbi: str
    nome: str
    alvo: str = ""
    cobre: str = ""
    historico: list[dict] = field(default_factory=list)
    ultima: list[dict] = field(default_factory=list)
    indisponivel: str = ""
    links: list[tuple[str, str]] = field(default_factory=list)
    revisao: dict | None = None  # rascunho da IA × casos aprovados (spec 0022)

    @property
    def passou(self) -> int:
        return sum(i["status"] in OK for i in self.ultima)

    @property
    def total(self) -> int:
        return sum(i["status"] != "pulado" for i in self.ultima)

    @property
    def data_ultima(self) -> str:
        return max((i.get("data", "") for i in self.ultima), default="")

    @property
    def estado(self) -> str:
        if self.indisponivel or not self.ultima:
            return "indisponivel"
        if self.passou < self.total:
            return "falhou"
        return "instavel" if any(i["status"] == "instavel" for i in self.ultima) else "passou"


def carregar(projetos: list[Path], destino: Path) -> list[Suite]:
    suites = []
    for proj in projetos:
        saida, nome_proj = proj / "saida", proj.name
        meta = {}
        if (proj / "painel.json").exists():
            try:
                meta = json.loads((proj / "painel.json").read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                meta = {}
        indisp = (saida / "indisponivel.txt").read_text(encoding="utf-8").strip() if (saida / "indisponivel.txt").exists() else ""
        pbis = sorted(p for p in saida.iterdir() if p.is_dir() and not p.name.startswith("_")) if saida.exists() else []
        for pbi in pbis:
            hist = ler_historico(pbi / "historico.jsonl")
            for i in hist:
                i["projeto"] = nome_proj
            s = Suite(nome_proj, pbi.name, meta.get("nome") or nome_proj, meta.get("alvo", ""), meta.get("cobre", ""),
                      hist, indisponivel=indisp)
            for rj in proj.rglob(f"{pbi.name}/revisao.json"):
                if saida not in rj.parents:
                    try:
                        s.revisao = json.loads(rj.read_text(encoding="utf-8"))
                    except json.JSONDecodeError:
                        pass
                    break
            ultima = (pbi / "ultima.txt").read_text().strip() if (pbi / "ultima.txt").exists() else ""
            if not ultima and hist:
                ultima = max(hist, key=lambda x: x.get("data", "")).get("execucao", "")
            s.ultima = [i for i in hist if i.get("execucao") == ultima] if ultima else []
            if hist:
                (destino / "historico" / nome_proj).mkdir(parents=True, exist_ok=True)
                shutil.copy2(pbi / "historico.jsonl", destino / "historico" / nome_proj / f"{pbi.name}.jsonl")
            base = f"{nome_proj}/{pbi.name}"
            if (pbi / "evidencias").exists():
                shutil.copytree(pbi / "evidencias", destino / base / "evidencias", dirs_exist_ok=True)
                for f in sorted((pbi / "evidencias").iterdir()):
                    if f.suffix in (".webm", ".mp4"):
                        perfil = f.stem.split("_")[2] if f.stem.count("_") >= 2 else f.stem
                        s.links.append((f"Vídeo ({perfil})", f"{base}/evidencias/{f.name}"))
                    elif f.suffix == ".pdf":
                        s.links.append(("PDF", f"{base}/evidencias/{f.name}"))
            for rel in sorted((pbi / ultima).glob("*/html")) if ultima else []:
                shutil.copytree(rel, destino / base / "relatorio" / rel.parent.name, dirs_exist_ok=True)
                s.links.append((f"Relatório técnico ({rel.parent.name})", f"{base}/relatorio/{rel.parent.name}/index.html"))
            suites.append(s)
        if not pbis and indisp:
            suites.append(Suite(nome_proj, "", meta.get("nome") or nome_proj, meta.get("alvo", ""), meta.get("cobre", ""),
                                indisponivel=indisp))
    return suites


def por_teste(itens: list[dict]) -> dict[tuple, list[dict]]:
    por = defaultdict(list)
    for i in sorted(itens, key=lambda x: (x.get("data", ""), x.get("execucao", ""))):
        por[(i.get("projeto", ""), i.get("perfil", ""), i.get("teste", ""))].append(i)
    return por


def falhas_novas(suites: list[Suite]) -> list[dict]:
    """Testes que falharam na última execução e passaram (ou não existiam) na execução anterior."""
    novas = []
    for s in suites:
        if s.estado == "indisponivel":
            continue
        ult = s.ultima[0].get("execucao") if s.ultima else ""
        hist = por_teste(s.historico)
        for i in s.ultima:
            if i["status"] != "falhou":
                continue
            antes = [x for x in hist[(i.get("projeto", ""), i.get("perfil", ""), i.get("teste", ""))] if x.get("execucao") != ult]
            if not antes or antes[-1]["status"] in OK:
                novas.append(i)
    return novas


def instaveis(todos: list[dict], fim: date) -> list[dict]:
    """Teste que alternou entre passar e falhar nos últimos 10 dias (ou foi marcado instável pelo Playwright)."""
    corte = (fim - timedelta(days=JANELA_INST - 1)).isoformat()
    lista = []
    for (proj, perfil, teste), runs in por_teste([i for i in todos if dia_de(i) >= corte]).items():
        st = [r["status"] for r in runs if r["status"] != "pulado"]
        trocas = sum(1 for a, b in zip(st, st[1:]) if (a in OK) != (b in OK))
        if trocas >= 2 or "instavel" in st or (trocas == 1 and st[-1] in OK and len(st) >= 3):
            erro = next((r.get("erro") or NOMES_CATEGORIA.get(r.get("categoria") or "outro", "") for r in reversed(runs)
                         if r["status"] in ("falhou", "instavel") and (r.get("erro") or r.get("categoria"))), "")
            lista.append({"projeto": proj, "perfil": perfil, "teste": teste, "trocas": trocas, "seq": st[-10:], "erro": erro})
    return sorted(lista, key=lambda x: (-x["trocas"], x["teste"]))


def dias_janela(todos: list[dict], fim: date) -> list[tuple[str, int, int]]:
    por = defaultdict(lambda: [0, 0])
    for i in todos:
        if i["status"] == "pulado":
            continue
        por[dia_de(i)][0] += i["status"] in OK
        por[dia_de(i)][1] += 1
    out = []
    for k in range(JANELA - 1, -1, -1):
        d = (fim - timedelta(days=k)).isoformat()
        p, t = por.get(d, (0, 0))
        out.append((d, p, t))
    return out


def marcos(dias: list[tuple[str, int, int]], todos: list[dict], nomes: dict[str, str]) -> list[dict]:
    """Até 3 acontecimentos, os mais recentes: dia em que algo quebrou e dia em que voltou a 100%."""
    ev = []
    ant = None
    for idx, (d, p, t) in enumerate(dias):
        if not t:
            continue
        verde = p == t
        if ant is not None and verde != ant:
            if not verde:
                falhas = [i for i in todos if dia_de(i) == d and i["status"] == "falhou"]
                cat = Counter(NOMES_CATEGORIA.get(i.get("categoria") or "outro", "Outro").lower() for i in falhas).most_common(1)
                onde = sorted({nomes.get(i.get("projeto", ""), i.get("projeto", "")) for i in falhas})
                txt = (f"{t - p} {'teste falhou' if t - p == 1 else 'testes falharam'}"
                       f"{' em ' + ', '.join(onde) if onde else ''}{' (' + cat[0][0] + ')' if cat else ''}.")
            else:
                txt = "Voltou a 100%."
            ev.append({"idx": idx, "dia": d, "texto": txt, "taxa": p / t})
        ant = verde
    return ev[-3:]


# ---------- desenho ----------

SETA = '<svg class="seta" viewBox="0 0 12 12" aria-hidden="true"><path d="M4 2.5h5.5V8M9.5 2.5 2.5 9.5"/></svg>'
ROTULO_ESTADO = {"passou": "Passou", "falhou": "Falhou", "instavel": "Instável", "indisponivel": "Indisponível"}


def chip(estado: str, texto: str = "") -> str:
    return f'<span class="estado {estado}"><i aria-hidden="true"></i>{E(texto or ROTULO_ESTADO[estado])}</span>'


def grafico(dias: list[tuple[str, int, int]], evs: list[dict], fim: date) -> str:
    w, h, topo, base = 720, 200, 10, 170
    n = len(dias)
    passo = w / n
    y = lambda taxa: base - (max(0.8, min(1.0, taxa)) - 0.8) / 0.2 * (base - topo)
    maxv = max((t for _, _, t in dias), default=0) or 1
    vol, pontos, falhas, sem = [], [], [], []
    for k, (d, p, t) in enumerate(dias):
        x = passo * k + passo / 2
        if t:
            hv = 26 * t / maxv
            vol.append(f'<rect x="{x - passo * .28:.1f}" y="{200 - hv:.1f}" width="{passo * .56:.1f}" height="{hv:.1f}" rx="1.5"/>')
            pontos.append((x, y(p / t)))
            if p < t:
                falhas.append(f'<circle cx="{x:.1f}" cy="{y(p / t):.1f}" r="3.6"><title>{rotulo_dia(d)}: {t - p} falha(s), {pct(p, t)}</title></circle>')
        else:
            pontos.append(None)
            sem.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{base - 6}" y2="{base}"><title>{rotulo_dia(d)}: sem execução</title></line>')
    # linha com quebras nos dias sem execução
    trechos, atual = [], []
    for pt in pontos:
        if pt is None:
            if atual:
                trechos.append(atual)
            atual = []
        else:
            atual.append(pt)
    if atual:
        trechos.append(atual)
    linhas = "".join('<path class="lin" pathLength="1" d="' + " ".join(("M" if j == 0 else "L") + f"{a:.1f},{b:.1f}" for j, (a, b) in enumerate(tr)) + '"/>'
                     for tr in trechos if len(tr) > 1)
    unicos = "".join(f'<circle class="so" cx="{tr[0][0]:.1f}" cy="{tr[0][1]:.1f}" r="2.6"/>' for tr in trechos if len(tr) == 1)
    xh = passo * (n - 1) + passo / 2
    hoje = f'<line class="hoje-l" x1="{xh:.1f}" x2="{xh:.1f}" y1="{topo - 6}" y2="{base}"/>'
    nums = "".join(f'<span class="num" data-build-in style="left:{(passo * e["idx"] + passo / 2) / w * 100:.2f}%;'
                   f'top:{y(e["taxa"]) / h * 100:.2f}%;--i:{k + 1}" aria-hidden="true">{k + 1}</span>' for k, e in enumerate(evs))
    total_t = sum(t for _, _, t in dias)
    media = pct(sum(p for _, p, _ in dias), total_t)
    sem_exec = sum(1 for _, _, t in dias if not t)
    dias_falha = sum(1 for _, p, t in dias if t and p < t)
    rot = (f"Aprovação por dia de {rotulo_dia(dias[0][0])} a {rotulo_dia(dias[-1][0])}: média de {media}, "
           f"{dias_falha} dia(s) com falha e {sem_exec} dia(s) sem execução. Os dados estão na tabela abaixo.")
    marcas_x = [0, n // 3, 2 * n // 3, n - 1]
    xlab = "".join(f'<span style="left:{(passo * k + passo / 2) / w * 100:.2f}%">{"hoje" if k == n - 1 else rotulo_dia(dias[k][0])}</span>' for k in marcas_x)
    tabela = "".join(f"<tr><td>{rotulo_dia(d)}</td><td>{f'{p}/{t}' if t else 'sem execução'}</td><td>{pct(p, t) if t else '–'}</td></tr>" for d, p, t in dias)
    return f"""<div class="plot">
  <span class="ylab" style="top:{topo / h * 100:.1f}%">100%</span><span class="ylab" style="top:{(topo + base) / 2 / h * 100:.1f}%">90%</span><span class="ylab" style="top:{base / h * 100:.1f}%">80%</span>
  <svg viewBox="0 0 {w} {h}" role="img" aria-label="{E(rot)}">
    <g class="grade"><line x1="0" x2="{w}" y1="{base}" y2="{base}"/><line x1="0" x2="{w}" y1="{(topo + base) / 2}" y2="{(topo + base) / 2}"/><line x1="0" x2="{w}" y1="{topo}" y2="{topo}"/></g>
    <g class="vol">{''.join(vol)}</g>{hoje}<g class="sem">{''.join(sem)}</g>
    <g class="linhas">{linhas}{unicos}</g><g class="falha">{''.join(falhas)}</g>
  </svg>{nums}
</div>
<div class="xlab" aria-hidden="true">{xlab}</div>
<p class="legenda"><span><i class="l"></i>Aprovação (%)</span><span><i class="b"></i>Testes por dia</span><span><i class="f"></i>Dia com falha</span><span><i class="s"></i>Sem execução</span>{'<span><i class="m"></i>Acontecimento</span>' if evs else ''}</p>
<details class="tabela"><summary>Ver os dados em tabela</summary><table><thead><tr><th>Dia</th><th>Passaram</th><th>Aprovação</th></tr></thead><tbody>{tabela}</tbody></table></details>"""


def frase_revisao(d: dict | None) -> str:
    """O que a IA propôs e o que o QA decidiu; sem registro, diz isso (spec 0022)."""
    if not d:
        return "rascunho da IA não registrado (suíte anterior ao registro, que começou em 09/12/2026)"
    partes = [f"{d.get('propostos_ia', 0)} proposto(s) pela IA: {len(d.get('iguais', []))} aprovado(s) como estava(m)"]
    for chave, rot in (("ajustados", "ajustado(s) pelo QA"), ("descartados", "descartado(s) pelo QA")):
        if d.get(chave):
            partes.append(f"{len(d[chave])} {rot}")
    txt = ", ".join(partes)
    if d.get("acrescentados"):
        txt += f"; {len(d['acrescentados'])} acrescentado(s) pelo QA"
    return txt


def cartao_suite(s: Suite) -> str:
    perfis = ", ".join(sorted({i.get("perfil", "") for i in s.ultima if i.get("perfil")})) or "–"
    dur = sum(int(i.get("duracao_ms") or 0) for i in s.ultima)
    placar = "–" if s.estado == "indisponivel" else f"{s.passou} de {s.total}"
    quando = s.data_ultima
    quando_txt = f"{quando[8:10]}/{quando[5:7]} {quando[11:16]}" if quando else "–"
    links = "".join(f'<a href="{E(href)}" target="_blank" rel="noopener">{E(txt)}{SETA}</a>' for txt, href in s.links)
    aviso = f'<p class="aviso">{E(s.indisponivel)}</p>' if s.indisponivel else ""
    cobre = f'<div class="larga"><dt>Cobre</dt><dd>{E(s.cobre)}</dd></div>' if s.cobre else ""
    if s.pbi:
        cobre += f'<div class="larga"><dt>Casos: IA × QA</dt><dd>{E(frase_revisao(s.revisao))}</dd></div>'
    return f"""<article class="cartao suite" id="suite-{E(s.projeto)}">
  <header><h3>{E(s.nome)}</h3>{chip(s.estado)}</header>
  <p class="alvo mono">{E(s.alvo or s.projeto)}{' · ' + E(s.pbi) if s.pbi else ''}</p>{aviso}
  <dl>
    <div><dt>Placar</dt><dd class="mono">{placar}</dd></div>
    <div><dt>Duração (soma dos testes)</dt><dd class="mono">{duracao(dur) if dur else '–'}</dd></div>
    <div><dt>Perfis</dt><dd>{E(perfis)}</dd></div>
    <div><dt>Última execução</dt><dd class="mono">{quando_txt}</dd></div>{cobre}
  </dl>
  <nav class="links" aria-label="Evidências de {E(s.nome)}">{links or '<span class="vazio">sem evidências nesta execução</span>'}</nav>
</article>"""


def montar(suites: list[Suite], agora: datetime) -> tuple[str, dict]:
    todos = [i for s in suites for i in s.historico]
    nomes = {s.projeto: s.nome for s in suites}
    ultima_data = max((s.data_ultima for s in suites if s.data_ultima), default="")
    fim = date.fromisoformat(ultima_data[:10]) if ultima_data else agora.astimezone(BRT).date()
    dias = dias_janela(todos, fim)
    # a página começa no primeiro dia com execução (mínimo de 2 pontos), para o histórico curto
    # não ficar espremido no canto; o resumo.json continua com a janela inteira
    i0 = next((k for k, (_, _, t) in enumerate(dias) if t), 0)
    dias_pag = dias[max(0, min(i0, len(dias) - 2)):]
    parcial = len(dias_pag) < len(dias)
    periodo = f"desde {rotulo_dia(dias_pag[0][0])}" if parcial else "em 30 dias"
    evs = marcos(dias_pag, todos, nomes)
    inst = instaveis(todos, fim)
    novas = falhas_novas(suites)
    ativas = [s for s in suites if s.estado != "indisponivel"]
    ok_suites = sum(s.estado in ("passou", "instavel") for s in ativas)
    indisp = len(suites) - len(ativas)
    hoje_p = sum(s.passou for s in ativas)
    hoje_t = sum(s.total for s in ativas)
    p30 = sum(p for _, p, _ in dias)
    t30 = sum(t for _, _, t in dias)
    if not ativas:
        estado_geral, titulo = "indisponivel", "Nenhuma suíte rodou"
    else:
        estado_geral = "passou" if ok_suites == len(ativas) else "falhou"
        if any(s.estado == "instavel" for s in ativas) and estado_geral == "passou":
            estado_geral = "instavel"
        titulo = f"{ok_suites} de {len(ativas)} {'suíte' if len(ativas) == 1 else 'suítes'} {'passou' if ok_suites == 1 else 'passaram'}"
        if indisp:
            titulo += f", {indisp} indisponível" + ("" if indisp == 1 else "is")
    quando = datetime.fromisoformat(ultima_data).strftime("%d/%m/%Y, %H:%M") if ultima_data else "–"

    # falhas por tipo (30 dias)
    corte = dias[0][0]
    falhas30 = [i for i in todos if dia_de(i) >= corte and i["status"] == "falhou"]
    cats = Counter(i.get("categoria") or "outro" for i in falhas30).most_common()
    maior = cats[0][1] if cats else 1
    tipos = []
    for c, qtd in cats:
        ult = max((i for i in falhas30 if (i.get("categoria") or "outro") == c), key=lambda x: x.get("data", ""))
        ex = f"{ult.get('teste', '')[:70]} ({nomes.get(ult.get('projeto', ''), '')}, {rotulo_dia(dia_de(ult))})"
        if ult.get("erro"):
            ex += f": {ult['erro'][:110]}"
        tipos.append(f'<li><div class="tl"><span>{E(NOMES_CATEGORIA.get(c, c))}</span><span class="mono">{qtd}</span></div>'
                     f'<div class="trilho" aria-hidden="true"><span style="width:{100 * qtd / maior:.0f}%"></span></div>'
                     f'<p class="ex">Último: {E(ex)}</p></li>')
    lista_tipos = "".join(tipos) or f'<li class="vazio">Nenhuma falha {"desde " + rotulo_dia(dias_pag[0][0]) if parcial else "nos últimos 30 dias"}.</li>'

    linhas_inst = []
    for x in inst[:8]:
        seq = "".join(f'<i class="{"ok" if st in OK else "nok"}"></i>' for st in x["seq"])
        ok_n = sum(st in OK for st in x["seq"])
        linhas_inst.append(
            f'<tr><th scope="row">{E(x["teste"][:90])}<span class="sub">{E(nomes.get(x["projeto"], x["projeto"]))} · {E(x["perfil"])}</span></th>'
            f'<td><span class="mono">{x["trocas"]}</span><span class="seq" role="img" aria-label="Últimas {len(x["seq"])} execuções: '
            f'{ok_n} passaram, {len(x["seq"]) - ok_n} falharam">{seq}</span></td><td class="err">{E(x["erro"][:140]) or "–"}</td></tr>')
    tabela_inst = ("<table class=\"inst\" aria-labelledby=\"t-inst\"><thead><tr><th scope=\"col\">Teste</th><th scope=\"col\">Alternou</th>"
                   f"<th scope=\"col\">Último erro</th></tr></thead><tbody>{''.join(linhas_inst)}</tbody></table>"
                   if linhas_inst else '<p class="vazio pad">Nenhum teste instável nos últimos 10 dias.</p>')

    novas_txt = ""
    if novas:
        itens = "".join(f"<li><b>{E(i.get('teste', '')[:80])}</b> <span>{E(nomes.get(i.get('projeto', ''), ''))} · "
                        f"{E(NOMES_CATEGORIA.get(i.get('categoria') or 'outro', 'Outro'))}</span></li>" for i in novas[:5])
        novas_txt = f'<div class="quebrou"><p class="eyebrow">O que quebrou hoje</p><ul>{itens}</ul></div>'

    hist_evs = "".join(f'<li data-build-in style="--i:{k + 1}"><span class="n" aria-hidden="true">{k + 1}</span><div><b>{rotulo_dia(e["dia"])}</b>{E(e["texto"])}</div></li>'
                       for k, e in enumerate(evs))
    historia = (f'<ol class="cartao historia" aria-label="O que aconteceu no período">{hist_evs}</ol>' if evs else
                '<div class="cartao historia vazio-h"><p>Sem quedas no período: todas as execuções com dados passaram.</p></div>')

    v = versao()
    pagina = f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>qa-engine · painel diário</title>
<meta name="description" content="Rotina diária de testes E2E do qa-engine no GitHub Actions: estado de hoje, tendência de 30 dias, evidências por suíte, falhas por tipo e testes instáveis.">
<meta name="theme-color" content="#f4f0e8">
<meta property="og:type" content="website">
<meta property="og:title" content="qa-engine · painel diário">
<meta property="og:description" content="Testes E2E com Playwright rodando todo dia no GitHub Actions: aprovação, tendência, evidências por suíte, falhas por tipo e instáveis.">
<meta property="og:url" content="{PAINEL}">
<meta property="og:image" content="{PAINEL}og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Painel diário do qa-engine com aprovação, testes de hoje e tendência">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="marca.svg" type="image/svg+xml">
<link rel="preload" href="fontes/SourceSerif4-200-900-normal.woff2" as="font" type="font/woff2" crossorigin>
<style>{CSS}</style></head>
<body>
<a class="pular" href="#hoje">Pular para o conteúdo</a>
<div class="casca">
<aside class="lado" aria-label="Navegação do painel">
  <p class="marca"><a class="mg" href="{PORTFOLIO}" target="_blank" rel="noopener" aria-label="Portfólio de Marcus Gatti (abre em nova aba)"><img src="marca.svg" alt="" width="32" height="32"></a><span>qa-engine</span></p>
  <nav aria-label="Seções"><a href="#hoje" class="on">Hoje</a><a href="#tendencia">Tendência</a><a href="#suites">Suítes</a><a href="#falhas">Falhas</a><a href="#instaveis">Instáveis</a></nav>
  <p class="rodape-lado">{('v' + E(v) + ' · ') if v else ''}GitHub Actions<br><a href="https://github.com/M-Gatti/qa-engine" target="_blank" rel="noopener">Código no GitHub{SETA}</a><br><a href="{PORTFOLIO}" target="_blank" rel="noopener">Portfólio{SETA}</a></p>
</aside>
<main class="conteudo">
  <section class="hoje" id="hoje" aria-labelledby="t-hoje">
    <p class="eyebrow">Painel diário · sites públicos de prática</p>
    <h1 id="t-hoje">{E(titulo)}</h1>
    <p class="linha-estado">{chip(estado_geral)}<span class="quando">Última execução em {quando} (horário de Brasília) · roda todo dia às 06:17</span></p>
    <dl class="destaque">
      <div class="kpi"><dt>Testes hoje</dt><dd>{hoje_p}<small>de {hoje_t}</small></dd></div>
      <div class="kpi{' alerta' if novas else ''}"><dt>Falha nova hoje</dt><dd>{len(novas)}</dd></div>
      <div class="kpi"><dt>Instáveis</dt><dd>{len(inst)}<small>em 10 dias</small></dd></div>
      <div class="kpi"><dt>Aprovação {periodo}</dt><dd>{pct(p30, t30)}</dd></div>
    </dl>{novas_txt}
  </section>

  <section class="bloco" id="tendencia" aria-labelledby="t-tend">
    <div class="cab"><h2 id="t-tend">{("Desde " + rotulo_dia(dias_pag[0][0])) if parcial else "Últimos 30 dias"}</h2><p>{rotulo_dia(dias_pag[0][0])} a {rotulo_dia(dias_pag[-1][0])} · {t30} testes</p></div>
    <div class="tend"><div class="cartao graf">{grafico(dias_pag, evs, fim)}</div>{historia}</div>
  </section>

  <section class="bloco" id="suites" aria-labelledby="t-suites">
    <div class="cab"><h2 id="t-suites">Por suíte</h2><p>Última execução de cada uma</p></div>
    <div class="suites">{''.join(cartao_suite(s) for s in suites) or '<p class="vazio">Nenhuma suíte configurada.</p>'}</div>
  </section>

  <section class="bloco" id="falhas" aria-labelledby="t-falhas">
    <div class="cab"><h2 id="t-falhas">Falhas por tipo</h2><p>{("desde " + rotulo_dia(dias_pag[0][0])) if parcial else "30 dias"} · classificadas pela mensagem de erro</p></div>
    <ul class="cartao tipos">{lista_tipos}</ul>
  </section>

  <section class="bloco" id="instaveis" aria-labelledby="t-inst">
    <div class="cab"><h2 id="t-inst">Instáveis</h2><p>Testes que passam e falham entre execuções · 10 dias</p></div>
    <div class="cartao">{tabela_inst}</div>
  </section>

  <footer><p>Gerado em {agora.astimezone(BRT):%d/%m/%Y %H:%M} pelo qa-engine. Alvos públicos feitos para prática de testes, rodando em cópias dentro da própria Action quando possível; nenhum dado de cliente.
  Código em <a href="https://github.com/M-Gatti/qa-engine" target="_blank" rel="noopener">github.com/M-Gatti/qa-engine</a>.</p></footer>
</main>
</div>
<script>{JS}</script>
</body></html>"""

    resumo = {
        "gerado_em": agora.isoformat(timespec="minutes"),
        "ultima_execucao": ultima_data,
        "versao": v,
        "estado": estado_geral,
        "titulo": titulo,
        "testes_hoje": {"passou": hoje_p, "total": hoje_t},
        "falha_nova": len(novas),
        "instaveis": len(inst),
        "aprovacao_30": round(100 * p30 / t30, 1) if t30 else None,
        "dias": [{"dia": d, "passou": p, "total": t} for d, p, t in dias],
        "suites": [{"nome": s.nome, "projeto": s.projeto, "estado": s.estado,
                    "passou": s.passou, "total": s.total,
                    "detalhe": next((i.get("teste", "")[:60] for i in s.ultima if i["status"] == "falhou"), "")}
                   for s in suites],
        "instaveis_seq": [x["seq"] for x in inst[:1]],
    }
    return pagina, resumo


CSS = """
@font-face{font-family:'Source Serif 4';font-weight:200 900;font-style:normal;font-display:swap;src:url(fontes/SourceSerif4-200-900-normal.woff2) format('woff2')}
@font-face{font-family:'IBM Plex Sans';font-weight:400;font-display:swap;src:url(fontes/IBMPlexSans-400-normal.woff2) format('woff2')}
@font-face{font-family:'IBM Plex Sans';font-weight:500;font-display:swap;src:url(fontes/IBMPlexSans-500-normal.woff2) format('woff2')}
@font-face{font-family:'IBM Plex Sans';font-weight:600;font-display:swap;src:url(fontes/IBMPlexSans-600-normal.woff2) format('woff2')}
@font-face{font-family:'JetBrains Mono';font-weight:400;font-display:swap;src:url(fontes/JetBrainsMono-400-normal.woff2) format('woff2')}
:root{--fundo:#f4f0e8;--sup:#fcfaf6;--tinta:#141a2e;--suave:#535a69;--linha:#e2dccf;--azul-0:#e6e8f2;--azul-1:#ccd1e6;
--azul:#2f3f8f;--azul-2:#243270;--noite:#0f1a3d;--verde:#2d6145;--verde-0:#e7efe7;--verde-1:#c5d9c9;--ambar:#8a4a10;
--ambar-0:#f6ead6;--ambar-1:#ead5b3;--areia:#f0ece3;--verm:#b42318;--verm-0:#fbe9e6;--verm-1:#f1c4bd;
--r:12px;--sans:'IBM Plex Sans',system-ui,sans-serif;--serif:'Source Serif 4',Georgia,serif;--mono:'JetBrains Mono',ui-monospace,monospace}
*{box-sizing:border-box}
svg{fill:currentColor;color:var(--tinta)}
html{scroll-behavior:smooth}
body{margin:0;background:var(--fundo);color:var(--tinta);font:400 16px/1.55 var(--sans);-webkit-font-smoothing:antialiased}
.mono{font-family:var(--mono);font-size:.9em;font-variant-numeric:tabular-nums}
a{color:var(--azul)}
a:focus-visible,summary:focus-visible{outline:2px solid var(--azul);outline-offset:2px;border-radius:4px}
.pular{position:absolute;left:12px;top:-60px;z-index:20;background:var(--tinta);color:var(--sup);padding:10px 14px;border-radius:10px;font:600 14px var(--sans);text-decoration:none}
.pular:focus{top:12px}
.casca{display:grid;grid-template-columns:220px minmax(0,1fr);max-width:1240px;margin:0 auto;gap:0 40px;padding:0 24px}
.lado{position:sticky;top:0;align-self:start;height:100vh;padding:32px 0;display:flex;flex-direction:column;gap:20px}
.marca{font:600 16px var(--sans);display:flex;align-items:center;gap:10px;margin:0}
.mg{display:block;width:32px;height:32px;border-radius:9px;box-shadow:0 1px 2px rgba(15,26,61,.18),0 6px 14px -8px rgba(15,26,61,.5);transition:transform .25s cubic-bezier(.2,.7,.2,1)}
.mg img{display:block;width:32px;height:32px;border-radius:9px}
.mg:hover{transform:rotate(-5deg) scale(1.04)}
@media (prefers-reduced-motion:reduce){.mg{transition:none}.mg:hover{transform:none}}
.lado nav{display:flex;flex-direction:column;gap:2px}
.lado nav a{color:var(--suave);text-decoration:none;font-size:15px;padding:8px 12px;border-radius:8px;min-height:36px;display:flex;align-items:center}
.lado nav a:hover{color:var(--tinta);background:rgba(252,250,246,.7)}
.lado nav a.on{color:var(--azul-2);background:var(--azul-0);font-weight:500}
.rodape-lado{margin-top:auto;font:400 13px/1.6 var(--sans);color:var(--suave)}
.rodape-lado a{display:inline-flex;align-items:center;gap:4px;min-height:28px;text-decoration:none}
.conteudo{min-width:0;padding-bottom:24px}
.hoje{padding:36px 0 8px}
.eyebrow{font:500 12px var(--mono);letter-spacing:.06em;text-transform:uppercase;color:var(--suave);margin:0 0 10px}
h1{font:600 clamp(28px,4.2vw,40px)/1.12 var(--serif);letter-spacing:-.015em;margin:0 0 10px}
.linha-estado{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin:0}
.quando{color:var(--suave);font-size:15px}
.destaque{margin:24px 0 0;border-radius:16px;padding:20px;background:linear-gradient(135deg,rgba(230,232,242,.9),rgba(252,250,246,.75));
  border:1px solid rgba(204,209,230,.9);box-shadow:0 1px 0 rgba(255,255,255,.8) inset,0 8px 24px -16px rgba(15,26,61,.25);
  display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px}
.kpi dt{font-size:14px;color:var(--suave)}
.kpi dd{margin:2px 0 0;font:600 26px/1.2 var(--sans);letter-spacing:-.01em;font-variant-numeric:tabular-nums}
.kpi dd small{font:400 14px var(--sans);color:var(--suave);margin-left:5px}
.kpi.alerta dd{color:var(--verm)}
.quebrou{margin-top:14px;padding:14px 18px;border-radius:var(--r);background:var(--verm-0);border:1px solid var(--verm-1)}
.quebrou .eyebrow{color:var(--verm);margin-bottom:6px}
.quebrou ul{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:4px;font-size:15px}
.quebrou span{color:var(--suave);font-size:14px}
.estado{display:inline-flex;align-items:center;gap:7px;font:500 14px/1 var(--sans);height:28px;padding:0 11px 0 10px;border-radius:14px;border:1px solid}
.estado i{width:8px;height:8px;display:block}
.estado.passou{color:var(--verde);background:var(--verde-0);border-color:var(--verde-1)}
.estado.passou i{background:var(--verde);border-radius:50%}
.estado.falhou{color:var(--verm);background:var(--verm-0);border-color:var(--verm-1)}
.estado.falhou i{background:var(--verm);border-radius:1px}
.estado.instavel{color:var(--ambar);background:var(--ambar-0);border-color:var(--ambar-1)}
.estado.instavel i{background:var(--ambar);transform:rotate(45deg);width:7px;height:7px}
.estado.indisponivel{color:var(--suave);background:var(--areia);border-color:var(--linha)}
.estado.indisponivel i{border:1.5px solid var(--suave);border-radius:50%;width:9px;height:9px}
section.bloco{padding:44px 0 8px;scroll-margin-top:16px}
.cab{display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:4px 16px;margin-bottom:14px;border-bottom:1px solid var(--linha);padding-bottom:10px}
h2{font:600 22px/1.3 var(--serif);margin:0;letter-spacing:-.01em}
.cab p{margin:0;color:var(--suave);font-size:14px}
.cartao{background:var(--sup);border:1px solid var(--linha);border-radius:var(--r)}
.tend{display:grid;grid-template-columns:minmax(0,1fr) 280px;gap:16px}
.graf{padding:18px 18px 14px 50px}
.plot{position:relative}
.plot svg{display:block;width:100%;height:auto;overflow:visible}
.plot .grade line{stroke:var(--linha);stroke-width:1}
.plot .vol rect{fill:var(--azul-1)}
.plot .lin{fill:none;stroke:var(--azul);stroke-width:2.2;stroke-linejoin:round;stroke-linecap:round}
.plot .so{fill:var(--azul)}
.plot .falha circle{fill:var(--verm);stroke:var(--sup);stroke-width:1.5}
.plot .sem line{stroke:var(--suave);stroke-width:2;stroke-linecap:round}
.plot .hoje-l{stroke:var(--noite);stroke-width:1;stroke-dasharray:3 3}
.plot .num{position:absolute;width:22px;height:22px;margin:-11px 0 0 -11px;border-radius:50%;background:var(--sup);border:1.5px solid var(--noite);font:600 11px/19px var(--mono);text-align:center;color:var(--noite);pointer-events:none}
.ylab{position:absolute;left:-44px;font:400 12px var(--mono);color:var(--suave);transform:translateY(-50%)}
.xlab{position:relative;height:18px;font:400 12px var(--mono);color:var(--suave);margin-top:6px}
.xlab span{position:absolute;transform:translateX(-50%);white-space:nowrap}
.xlab span:first-child{transform:none}.xlab span:last-child{transform:translateX(-100%)}
.legenda{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:14px;color:var(--suave);margin:12px 0 0}
.legenda span{display:inline-flex;align-items:center;gap:6px}
.legenda i{display:block}
.legenda .l{width:16px;height:2px;background:var(--azul)}
.legenda .b{width:8px;height:10px;background:var(--azul-1);border-radius:1px}
.legenda .f{width:9px;height:9px;border-radius:50%;background:var(--verm)}
.legenda .s{width:2px;height:10px;background:var(--suave);border-radius:1px}
.legenda .m{width:11px;height:11px;border:1.5px solid var(--noite);border-radius:50%}
details.tabela{margin-top:10px;font-size:14px}
details.tabela summary{cursor:pointer;color:var(--azul);width:max-content;min-height:28px;display:flex;align-items:center}
details.tabela table{border-collapse:collapse;margin-top:8px;width:100%;max-width:380px}
details.tabela td,details.tabela th{text-align:left;padding:3px 10px 3px 0;border-bottom:1px solid var(--linha);font-variant-numeric:tabular-nums}
.historia{padding:18px;list-style:none;margin:0;display:flex;flex-direction:column;gap:14px}
.historia li{display:flex;gap:10px;font-size:15px;line-height:1.5}
.historia .n{flex:none;width:22px;height:22px;border-radius:50%;border:1.5px solid var(--noite);font:600 11px/19px var(--mono);text-align:center;color:var(--noite);margin-top:1px}
.historia b{font-family:var(--mono);font-weight:400;font-size:13px;color:var(--suave);display:block}
.vazio-h p{margin:0;color:var(--suave);font-size:15px}
@media (prefers-reduced-motion:no-preference){
  .js .plot .lin{stroke-dasharray:1;stroke-dashoffset:1}
  .js [data-build-in]{opacity:0;transform:translateY(4px)}
  .js .visto .lin{stroke-dashoffset:0;transition:stroke-dashoffset 1.6s cubic-bezier(.4,0,.2,1)}
  .js .visto [data-build-in]{opacity:1;transform:none;transition:opacity .4s calc(1.1s + var(--i) * .35s),transform .4s calc(1.1s + var(--i) * .35s)}
}
.suites{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}
.suite{padding:18px}
.suite header{display:flex;justify-content:space-between;align-items:center;gap:10px}
h3{font:600 17px var(--sans);margin:0}
.alvo{color:var(--suave);margin:4px 0 14px;font-size:13px}
.aviso{margin:-6px 0 12px;font-size:14px;color:var(--suave)}
.suite dl{display:grid;grid-template-columns:1fr 1fr;gap:10px 16px;margin:0}
.suite dl .larga{grid-column:1/-1}
.suite dt{font-size:13px;color:var(--suave)}
.suite dd{margin:0;font-size:15px}
.links{display:flex;flex-wrap:wrap;gap:4px 18px;margin-top:16px;padding-top:10px;border-top:1px solid var(--linha);font-size:15px}
.links a{text-decoration:none;display:inline-flex;align-items:center;gap:4px;min-height:32px}
.links a:hover{text-decoration:underline}
.seta{width:11px;height:11px;fill:none;stroke:currentColor;stroke-width:1.5}
.tipos{list-style:none;margin:0;padding:18px;display:flex;flex-direction:column;gap:14px}
.tl{display:flex;justify-content:space-between;font-size:15px;font-weight:500}
.trilho{height:6px;background:var(--areia);border-radius:3px;margin:6px 0 5px;overflow:hidden}
.trilho span{display:block;height:100%;background:var(--verm);border-radius:3px}
.ex{margin:0;font-size:14px;color:var(--suave);overflow-wrap:anywhere}
.inst{width:100%;border-collapse:collapse;font-size:15px}
.inst th,.inst td{text-align:left;vertical-align:top;padding:12px 18px;border-bottom:1px solid var(--linha)}
.inst thead th{font:500 13px var(--sans);color:var(--suave);padding-top:14px;padding-bottom:8px}
.inst tbody tr:last-child th,.inst tbody tr:last-child td{border-bottom:0}
.inst tbody th{font-weight:500}
.sub{display:block;font-weight:400;font-size:13px;color:var(--suave)}
.seq{display:flex;gap:3px;margin-top:6px}
.seq i{width:7px;height:14px;border-radius:2px;display:block}
.seq .ok{background:var(--verde-1)}
.seq .nok{background:var(--verm)}
.err{color:var(--suave);font-size:14px;overflow-wrap:anywhere}
.vazio{color:var(--suave);font-size:15px}
.pad{padding:18px;margin:0}
footer{padding:48px 0 32px;color:var(--suave);font-size:14px}
footer p{margin:0;border-top:1px solid var(--linha);padding-top:14px}
@media (max-width:960px){
  .casca{grid-template-columns:minmax(0,1fr);padding:0 16px}
  .lado{position:sticky;top:0;z-index:5;height:auto;padding:10px 0;flex-direction:row;align-items:center;gap:12px;
    background:rgba(244,240,232,.86);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border-bottom:1px solid var(--linha);margin:0 -16px;padding-left:16px;padding-right:16px}
  .lado nav{flex-direction:row;overflow-x:auto;gap:2px;scrollbar-width:none}
  .lado nav a{white-space:nowrap;padding:8px 10px;min-height:40px}
  .rodape-lado{display:none}
  .marca{flex:none}
  .tend{grid-template-columns:minmax(0,1fr)}
  .destaque{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media (max-width:520px){
  .marca span{display:none}
  .graf{padding:14px 12px 12px 42px}
  .ylab{left:-36px;font-size:11px}
  .inst thead{display:none}
  .inst tr{display:block;padding:12px 16px;border-bottom:1px solid var(--linha)}
  .inst tbody tr:last-child{border-bottom:0}
  .inst th,.inst td{display:block;padding:0;border:0}
  .inst td{margin-top:8px}
  .suite dl{grid-template-columns:1fr}
}
"""

JS = """
(() => {
  const links = [...document.querySelectorAll('.lado nav a')];
  const io = new IntersectionObserver(es => es.forEach(e => {
    if (e.isIntersecting) links.forEach(a => a.classList.toggle('on', a.getAttribute('href') === '#' + e.target.id));
  }), {rootMargin: '-40% 0px -55% 0px'});
  ['hoje', 'tendencia', 'suites', 'falhas', 'instaveis'].forEach(id => { const el = document.getElementById(id); if (el) io.observe(el); });
  const tend = document.querySelector('.tend');
  if (!tend || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  document.documentElement.classList.add('js');
  const ver = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { tend.classList.add('visto'); ver.disconnect(); } }), {threshold: .35});
  ver.observe(tend);
})();
"""


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    destino = Path(args[0])
    projetos = [Path(p) for p in args[1:]]
    destino.mkdir(parents=True, exist_ok=True)
    suites = carregar(projetos, destino)
    agora = datetime.now(timezone.utc)
    pagina, resumo = montar(suites, agora)
    (destino / "index.html").write_text(pagina, encoding="utf-8")
    (destino / "resumo.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=1), encoding="utf-8")
    if MARCA.exists():
        shutil.copy2(MARCA, destino / "marca.svg")
    if OG.exists():
        shutil.copy2(OG, destino / "og.png")
    if FONTES.exists():
        shutil.copytree(FONTES, destino / "fontes", dirs_exist_ok=True)
    print(f"publicar/: {len(suites)} suíte(s), {sum(len(s.historico) for s in suites)} linhas de histórico, estado {resumo['estado']}")


if __name__ == "__main__":
    main()
