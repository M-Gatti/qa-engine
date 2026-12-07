"""Spec 0020: histórico na branch `dados`, com retenção e resumo semanal sem perder contagem."""
from __future__ import annotations

import importlib.util
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("historico", RAIZ / ".github/scripts/historico.py")
hs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hs)

HOJE = date(2026, 12, 6)


def _dias(n: int, por_dia: int = 2) -> list[dict]:
    itens = []
    for d in range(n):
        dia = (HOJE - timedelta(days=d)).isoformat()
        for t in range(por_dia):
            itens.append({"data": f"{dia}T09:20:00", "execucao": f"e{d}", "perfil": "cliente",
                          "teste": f"CT-0{t}", "status": "falhou" if (d + t) % 7 == 0 else "passou"})
    return itens


def test_120_dias_viram_90_mais_resumo_sem_perder_contagem():
    itens = _dias(120)
    recentes, semanas = hs.reter(itens, [], HOJE, 90)
    assert {i["data"][:10] for i in recentes} == {(HOJE - timedelta(days=d)).isoformat() for d in range(90)}
    assert len(recentes) + sum(s["total"] for s in semanas) == len(itens)
    velhos = [i for i in itens if i not in recentes]
    assert sum(s["falhou"] for s in semanas) == sum(i["status"] == "falhou" for i in velhos)
    assert sum(s["execucoes"] for s in semanas) == 30


def test_rodar_duas_vezes_nao_conta_semana_em_dobro():
    itens = _dias(120)
    r1, s1 = hs.reter(itens, [], HOJE, 90)
    r2, s2 = hs.reter(r1, s1, HOJE, 90)
    assert (r2, s2) == (r1, s1)


def test_guardar_e_trazer_ida_e_volta(tmp_path):
    proj, dados = tmp_path / "todomvc-publico", tmp_path / "dados"
    hs.escrever(proj / "saida" / "TODO-1" / "historico.jsonl", _dias(100))
    hs.guardar(dados, [(proj, "TODO-1")], 90, HOJE)
    assert len(hs.ler(dados / "historico/todomvc-publico/TODO-1.jsonl")) == 180
    assert (dados / "historico/todomvc-publico/TODO-1.semanas.jsonl").exists()

    novo = tmp_path / "rodada2" / "todomvc-publico"
    hs.trazer(dados, [(novo, "TODO-1")])
    assert len(hs.ler(novo / "saida/TODO-1/historico.jsonl")) == 180


def test_trazer_sem_historico_nao_cria_arquivo_vazio(tmp_path):
    proj = tmp_path / "toolshop"
    assert hs.trazer(tmp_path / "dados", [(proj, "TS-1")]) == 0
    assert not (proj / "saida/TS-1/historico.jsonl").exists()


def test_linha_corrompida_e_ignorada(tmp_path):
    arq = tmp_path / "h.jsonl"
    arq.write_text('{"data": "2026-12-06", "status": "passou"}\n{quebrada\n', encoding="utf-8")
    assert len(hs.ler(arq)) == 1


def test_argumento_sem_pbi_falha(tmp_path):
    import pytest
    with pytest.raises(SystemExit):
        hs.main(["trazer", str(tmp_path), "so-pasta"])


def test_painel_abre_links_em_nova_aba(tmp_path, monkeypatch):
    import re
    import sys as _sys
    spec_m = importlib.util.spec_from_file_location("montar_pages", RAIZ / ".github/scripts/montar_pages.py")
    mp = importlib.util.module_from_spec(spec_m)
    _sys.modules["montar_pages"] = mp
    spec_m.loader.exec_module(mp)
    proj = tmp_path / "toolshop"
    pbi = proj / "saida" / "TS-1"
    (pbi / "evidencias").mkdir(parents=True)
    (pbi / "evidencias" / "TS-1_cliente_video.webm").write_bytes(b"x")
    (pbi / "evidencias" / "resumo.pdf").write_bytes(b"x")
    hs.escrever(pbi / "historico.jsonl", _dias(3))
    monkeypatch.setattr(_sys, "argv", ["montar_pages.py", str(tmp_path / "pub"), str(proj)])
    mp.main()
    html = (tmp_path / "pub" / "index.html").read_text(encoding="utf-8")
    links = [a for a in re.findall(r"<a\b[^>]*>", html) if 'href="#' not in a]  # âncoras internas ficam na mesma aba
    assert len(links) >= 3
    assert all("target=" in a and "noopener" in a for a in links), [a for a in links if "noopener" not in a]
