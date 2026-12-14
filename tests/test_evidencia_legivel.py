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


def test_pasta_presa_nao_trava_e_sobra_fica_fora_do_plano(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    pasta = cfg.dir_pbi("23996") / "evidencias"
    pasta.mkdir(parents=True)
    (pasta / "23996_resumo_20261211-1100.pdf").write_bytes(b"velho")
    (pasta / "23996_web_docente_20261211-1100.webm").write_bytes(b"preso")
    real_unlink, real_replace = Path.unlink, Path.replace

    def unlink(self, *a, **k):
        if self.name.endswith(".webm"):
            raise PermissionError(13, "em uso", str(self))
        return real_unlink(self, *a, **k)

    def replace(self, alvo):
        if self.name.endswith(".webm"):
            raise PermissionError(13, "em uso", str(self))
        return real_replace(self, alvo)
    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(Path, "replace", replace)
    monkeypatch.setattr(ev, "gerar_pdf", lambda cfg, pbi, r, destino, m, q: (destino.write_bytes(b"novo"), destino)[1])
    execucao = tmp_path / "20261211-142440"
    execucao.mkdir()
    _, arquivos, avisos = ev.gerar(cfg, "23996", execucao, Resumo(casos=[], duracao_ms=0))
    assert any("presos" in a for a in avisos)
    atuais = [p.name for p in ev.arquivos_atuais(pasta)]
    assert atuais == [arquivos[0].name] and "20261211-1100" not in " ".join(atuais)
    assert (pasta / "23996_web_docente_20261211-1100.webm").exists()  # ficou, mas fora do plano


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


def test_pdf_usa_prints_destacados(tmp_path):
    from types import SimpleNamespace
    from qa_engine.evidencias import _prints_caso
    for n in ("estado-final.png", "evidencia-2.png", "evidencia-1.png", "test-finished-1.png"):
        (tmp_path / n).write_bytes(b"x")
    c = SimpleNamespace(prints=[str(tmp_path / n) for n in ("test-finished-1.png", "evidencia-2.png", "estado-final.png", "evidencia-1.png")])
    assert [p.name for p in _prints_caso(c)] == ["evidencia-1.png", "evidencia-2.png"]
    c.prints = [str(tmp_path / "test-finished-1.png"), str(tmp_path / "estado-final.png")]
    assert [p.name for p in _prints_caso(c)] == ["estado-final.png"]
