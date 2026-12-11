"""Evidência legível (0.6.6): opções chegam ao Playwright, PDF traz o print do estado final, pasta em uso dá erro claro."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from qa_engine import evidencias as ev
from qa_engine import executar as ex
from qa_engine.config import Config, ErroConfig, Perfil
from qa_engine.relatorio import Caso, Resumo


def _cfg(tmp_path) -> Config:
    return Config(raiz=tmp_path, projeto="p", base_url="https://a.test", perfis=[Perfil("docente")])


def test_qa_run_leva_opcoes_de_evidencia(tmp_path):
    cfg = _cfg(tmp_path)
    run = json.loads(ex._qa_run(cfg, "testes", cfg.perfis, tmp_path, pbi="23996"))
    assert run["evidencias"] == {"ritmo_ms": 300, "pausa_final_ms": 2500, "legenda": True}
    cfg.evidencia_ritmo_ms, cfg.evidencia_legenda = 0, False
    run = json.loads(ex._qa_run(cfg, "testes", cfg.perfis, tmp_path, pbi="23996"))
    assert run["evidencias"]["ritmo_ms"] == 0 and run["evidencias"]["legenda"] is False


def test_fixture_do_motor_tem_legenda_invisivel_a_locator():
    ts = (Path(__file__).resolve().parents[1] / "qa_engine/modelos/motor/fixtures.ts").read_text(encoding="utf-8")
    assert "attachShadow({ mode: 'closed' })" in ts and "pointer-events:none" in ts
    assert "slowMo" in ts and "estado-final.png" in ts and "RUN.modo === 'testes'" in ts


def test_pdf_com_print_do_estado_final(tmp_path):
    img = tmp_path / "estado-final.png"
    Image.new("RGB", (1366, 768), (240, 240, 240)).save(img)
    casos = [Caso(titulo="23996.spec.ts › CT-02 Cabeçalho exibe Docente", perfil="docente", status="passou",
                  duracao_ms=3000, inicio="2026-12-11T10:00:00Z", prints=[str(img)])]
    pdf = ev.gerar_pdf(_cfg(tmp_path), "23996", Resumo(casos=casos, duracao_ms=3000), tmp_path / "r.pdf", [], "11/12/2026 11:21")
    dados = pdf.read_bytes()
    assert dados.count(b"/Type /Page") - dados.count(b"/Type /Pages") == 2  # resumo + 1 página de print
    assert b"/Subtype /Image" in dados


def test_pasta_de_evidencia_em_uso_da_erro_claro(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    (cfg.dir_pbi("23996") / "evidencias").mkdir(parents=True)

    def preso(*a, **k):
        raise PermissionError(13, "Acesso negado", str(cfg.dir_pbi("23996") / "evidencias" / "x.pdf"))
    monkeypatch.setattr(shutil, "rmtree", preso)
    pasta = tmp_path / "20261211-112115"
    pasta.mkdir()
    with pytest.raises(ErroConfig, match="em uso .*x.pdf"):
        ev.gerar(cfg, "23996", pasta, Resumo(casos=[], duracao_ms=0))


def test_categoria_ignora_nome_do_seletor():
    from qa_engine.analise import categorizar
    erro = "Error: expect(locator).toBeVisible() failed\nLocator: getByTestId('login-message-primary')\nError: element(s) not found"
    assert categorizar(erro) == "elemento não encontrado"


def test_destacar_nao_derruba_o_caso():
    ts = (Path(__file__).resolve().parents[1] / "qa_engine/modelos/motor/interacao.ts").read_text(encoding="utf-8")
    corpo = ts[ts.index("export async function destacar"):ts.index("export async function clicarVisivel")]
    assert "catch" in corpo and "timeout: 10_000" in corpo and ".first()" in corpo
    fx = (Path(__file__).resolve().parents[1] / "qa_engine/modelos/motor/fixtures.ts").read_text(encoding="utf-8")
    assert "info.setTimeout(info.timeout * 2)" in fx
