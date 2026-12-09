"""Spec 0020: painel novo do GitHub Pages (montar_pages.py) com histórico vazio, 1 dia, 30 dias e suíte que falhou."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("montar_pages", RAIZ / ".github/scripts/montar_pages.py")
mp = importlib.util.module_from_spec(spec)
sys.modules["montar_pages"] = mp  # dataclass precisa do módulo registrado
spec.loader.exec_module(mp)

HOJE = date(2026, 12, 7)


def _linhas(dias: int, testes: int = 3, falhas: dict[int, int] | None = None, pular: set[int] | None = None,
            perfil: str = "visitante") -> list[dict]:
    """`dias` execuções, uma por dia até HOJE; falhas={dias_atrás: quantos_testes_falham}."""
    falhas, pular = falhas or {}, pular or set()
    itens = []
    for atras in range(dias - 1, -1, -1):
        if atras in pular:
            continue
        d = HOJE - timedelta(days=atras)
        exe = d.strftime("%Y%m%d") + "-061700"
        for t in range(testes):
            falhou = t < falhas.get(atras, 0)
            itens.append({"data": f"{d.isoformat()}T06:17", "execucao": exe, "pbi": "X-1", "perfil": perfil,
                          "teste": f"CT-0{t + 1} caso {t + 1}", "status": "falhou" if falhou else "passou",
                          "categoria": "asserção" if falhou else "", "duracao_ms": 1500,
                          "erro": "expect(received).toBe(expected)" if falhou else ""})
    return itens


def _projeto(raiz: Path, nome: str, pbi: str, itens: list[dict], meta: dict | None = None, evid: bool = True) -> Path:
    proj = raiz / nome
    pasta = proj / "saida" / pbi
    pasta.mkdir(parents=True)
    (pasta / "historico.jsonl").write_text("".join(json.dumps(i) + "\n" for i in itens), encoding="utf-8")
    if itens:
        (pasta / "ultima.txt").write_text(max(i["execucao"] for i in itens))
    if evid:
        (pasta / "evidencias").mkdir()
        (pasta / "evidencias" / f"{pbi}_web_visitante_20261207.webm").write_bytes(b"x")
        (pasta / "evidencias" / f"{pbi}_resumo.pdf").write_bytes(b"x")
    if meta:
        (proj / "painel.json").write_text(json.dumps(meta), encoding="utf-8")
    return proj


def _montar(tmp_path: Path, *projetos: Path) -> tuple[str, dict]:
    pub = tmp_path / "pub"
    mp.main([str(pub)] + [str(p) for p in projetos])
    return (pub / "index.html").read_text(encoding="utf-8"), json.loads((pub / "resumo.json").read_text(encoding="utf-8"))


def test_historico_vazio(tmp_path):
    proj = _projeto(tmp_path, "vazio", "V-1", [], evid=False)
    html, resumo = _montar(tmp_path, proj)
    assert "Nenhuma suíte rodou" in html
    assert resumo["testes_hoje"] == {"passou": 0, "total": 0}
    assert resumo["aprovacao_30"] is None
    assert len(resumo["dias"]) == 30


def test_um_dia(tmp_path):
    proj = _projeto(tmp_path, "todomvc-publico", "TODO-1", _linhas(1), {"nome": "TodoMVC"})
    html, resumo = _montar(tmp_path, proj)
    assert "1 de 1 suíte passou" in html
    assert resumo["testes_hoje"] == {"passou": 3, "total": 3}
    assert resumo["aprovacao_30"] == 100.0
    assert sum(1 for d in resumo["dias"] if d["total"]) == 1


def test_trinta_dias_com_queda_e_dia_sem_execucao(tmp_path):
    proj = _projeto(tmp_path, "todomvc-publico", "TODO-1", _linhas(30, falhas={10: 2, 9: 1}, pular={5}), {"nome": "TodoMVC"})
    html, resumo = _montar(tmp_path, proj)
    assert sum(1 for d in resumo["dias"] if d["total"] == 0) == 1
    assert "Voltou a 100%" in html and "testes falharam" in html
    assert re.search(r'class="sem"><line', html), "dia sem execução marcado no gráfico"
    assert html.count('<circle cx=') >= 2, "dias com falha em vermelho"
    assert resumo["aprovacao_30"] == round(100 * (29 * 3 - 3) / (29 * 3), 1)


def test_suite_que_falhou_hoje_e_falha_nova(tmp_path):
    ok = _projeto(tmp_path, "todomvc-publico", "TODO-1", _linhas(5), {"nome": "TodoMVC"})
    ruim = _projeto(tmp_path, "juice-shop", "LOJA-1", _linhas(5, falhas={0: 1}), {"nome": "Juice Shop", "alvo": "cópia local"})
    html, resumo = _montar(tmp_path, ok, ruim)
    assert "1 de 2 suítes passou" in html
    assert resumo["falha_nova"] == 1 and resumo["estado"] == "falhou"
    assert "O que quebrou hoje" in html and "CT-01 caso 1" in html
    assert {s["nome"]: s["estado"] for s in resumo["suites"]} == {"TodoMVC": "passou", "Juice Shop": "falhou"}


def test_falha_repetida_nao_e_nova(tmp_path):
    proj = _projeto(tmp_path, "juice-shop", "LOJA-1", _linhas(3, falhas={0: 1, 1: 1}))
    _, resumo = _montar(tmp_path, proj)
    assert resumo["falha_nova"] == 0


def test_instavel_alternando(tmp_path):
    itens = _linhas(8, testes=1, falhas={6: 1, 4: 1, 2: 1})
    proj = _projeto(tmp_path, "juice-shop", "LOJA-1", itens)
    html, resumo = _montar(tmp_path, proj)
    assert resumo["instaveis"] == 1
    assert 'class="inst"' in html and "expect(received)" in html


def test_alvo_indisponivel_nao_conta_como_falha(tmp_path):
    ok = _projeto(tmp_path, "todomvc-publico", "TODO-1", _linhas(2), {"nome": "TodoMVC"})
    fora = tmp_path / "juice-shop"
    (fora / "saida").mkdir(parents=True)
    (fora / "saida" / "indisponivel.txt").write_text("A cópia do Juice Shop não subiu nesta execução.")
    html, resumo = _montar(tmp_path, ok, fora)
    assert resumo["estado"] == "passou"
    assert "1 de 1 suíte passou, 1 indisponível" in html
    assert "Indisponível" in html


def test_links_externos_em_nova_aba_e_fontes_locais(tmp_path):
    proj = _projeto(tmp_path, "todomvc-publico", "TODO-1", _linhas(2))
    html, _ = _montar(tmp_path, proj)
    externos = [a for a in re.findall(r"<a\b[^>]*>", html) if 'href="#' not in a]
    assert len(externos) >= 3
    assert all('target="_blank"' in a and "noopener" in a for a in externos), externos
    assert "fonts.googleapis" not in html
    assert (tmp_path / "pub" / "fontes" / "SourceSerif4-200-900-normal.woff2").exists()


def test_marca_do_portfolio_e_caminho_de_volta(tmp_path):
    proj = _projeto(tmp_path, "todomvc-publico", "TODO-1", _linhas(2))
    html, _ = _montar(tmp_path, proj)
    assert (tmp_path / "pub" / "marca.svg").exists()
    assert '<link rel="icon" href="marca.svg"' in html
    voltas = re.findall(r'<a [^>]*href="https://m-gatti.github.io/qa-portfolio/"[^>]*>', html)
    assert len(voltas) == 2 and all('target="_blank"' in a and "noopener" in a for a in voltas)


def test_historico_curto_comeca_no_primeiro_dia(tmp_path):
    """Com 5 dias de histórico, a página mostra só esses dias e diz desde quando; o resumo.json mantém os 30."""
    proj = _projeto(tmp_path, "todomvc-publico", "TODO-1", _linhas(5), {"nome": "TodoMVC"})
    html, resumo = _montar(tmp_path, proj)
    assert len(resumo["dias"]) == 30
    assert "Aprovação desde 03/12" in html and "Desde 03/12" in html
    assert "Aprovação em 30 dias" not in html and "Últimos 30 dias" not in html
    assert "sem execução</title>" not in html.split('id="t-tend"')[1].split("</section>")[0]


def test_trinta_dias_mantem_rotulos(tmp_path):
    proj = _projeto(tmp_path, "todomvc-publico", "TODO-1", _linhas(30), {"nome": "TodoMVC"})
    html, _ = _montar(tmp_path, proj)
    assert "Aprovação em 30 dias" in html and "Últimos 30 dias" in html


def test_previa_para_redes(tmp_path):
    proj = _projeto(tmp_path, "todomvc-publico", "TODO-1", _linhas(5), {"nome": "TodoMVC"})
    html, _ = _montar(tmp_path, proj)
    assert 'property="og:image" content="https://m-gatti.github.io/qa-engine/og.png"' in html
    assert (tmp_path / "pub" / "og.png").exists()


def test_cartao_mostra_revisao_ou_sem_registro(tmp_path):
    a = _projeto(tmp_path, "com-registro", "TODO-9", _linhas(2), {"nome": "Com registro"})
    pasta = a / "testes" / "TODO-9"
    pasta.mkdir(parents=True)
    (pasta / "revisao.json").write_text(json.dumps({"propostos_ia": 4, "iguais": ["CT-01", "CT-02"], "ajustados": ["CT-03"],
                                                    "descartados": ["CT-04"], "acrescentados": ["CT-05"]}), encoding="utf-8")
    b = _projeto(tmp_path, "sem-registro", "LOJA-9", _linhas(2), {"nome": "Sem registro"})
    html, _ = _montar(tmp_path, a, b)
    assert ("4 proposto(s) pela IA: 2 aprovado(s) como estava(m), 1 ajustado(s) pelo QA, 1 descartado(s) pelo QA; "
            "1 acrescentado(s) pelo QA") in html
    assert "rascunho da IA não registrado" in html
