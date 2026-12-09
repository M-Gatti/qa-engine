"""Spec 0022: rascunho da IA × casos aprovados."""
from __future__ import annotations

import json
from datetime import datetime

import pytest

from qa_engine import revisao as rv

RASCUNHO = """# Casos (IA)
CT-01 Reservar aula com vaga
Passos: abrir a aula e tocar em Reservar.
CT-02 Reservar aula lotada
Esperado: mensagem de aula lotada.
CT-03 Reservar duas vezes
"""
APROVADO = """# Casos (aprovados)
CT-01 Reservar aula com vaga
Passos: abrir a aula e tocar em Reservar.
CT-02 Reservar aula lotada
Esperado: mensagem "Aula lotada" e opção de lista de espera.
CT-04 Dois alunos na última vaga ao mesmo tempo
"""


def test_comparar_classifica_cada_caso():
    d = rv.comparar(RASCUNHO, APROVADO)
    assert d == {"iguais": ["CT-01"], "ajustados": ["CT-02"], "descartados": ["CT-03"], "acrescentados": ["CT-04"]}


def test_espaco_e_caixa_nao_contam_como_ajuste():
    assert rv.comparar("CT-01 Abrir  a Agenda", "CT-01 abrir a agenda\n")["iguais"] == ["CT-01"]


def test_registrar_grava_e_frase(tmp_path):
    (tmp_path / rv.RASCUNHO).write_text(RASCUNHO, encoding="utf-8")
    (tmp_path / rv.APROVADO).write_text(APROVADO, encoding="utf-8")
    d = rv.registrar(tmp_path, datetime(2026, 12, 9))
    salvo = json.loads((tmp_path / rv.REGISTRO).read_text(encoding="utf-8"))
    assert salvo["propostos_ia"] == 3 and salvo["rascunho_data"] == "2026-12-09"
    assert rv.frase(d) == ("3 proposto(s) pela IA: 1 aprovado(s) como estava(m), 1 ajustado(s), "
                           "1 descartado(s); 1 acrescentado(s) pelo QA")


def test_aprovado_pode_mudar_depois(tmp_path):
    (tmp_path / rv.RASCUNHO).write_text(RASCUNHO, encoding="utf-8")
    (tmp_path / rv.APROVADO).write_text(APROVADO, encoding="utf-8")
    rv.registrar(tmp_path, datetime(2026, 12, 9))
    (tmp_path / rv.APROVADO).write_text(APROVADO + "CT-05 Cancelar reserva\n", encoding="utf-8")
    d = rv.registrar(tmp_path, datetime(2026, 12, 10))
    assert d["acrescentados"] == ["CT-04", "CT-05"] and d["rascunho_data"] == "2026-12-09"


def test_trava_rascunho_editado(tmp_path):
    (tmp_path / rv.RASCUNHO).write_text(RASCUNHO, encoding="utf-8")
    (tmp_path / rv.APROVADO).write_text(APROVADO, encoding="utf-8")
    rv.registrar(tmp_path)
    (tmp_path / rv.RASCUNHO).write_text(RASCUNHO + "CT-09 inventado depois\n", encoding="utf-8")
    with pytest.raises(rv.ErroRevisao, match="não pode ser editado"):
        rv.registrar(tmp_path)


def test_falta_arquivo(tmp_path):
    (tmp_path / rv.APROVADO).write_text(APROVADO, encoding="utf-8")
    with pytest.raises(rv.ErroRevisao, match="falta casos-ia.md"):
        rv.registrar(tmp_path)
