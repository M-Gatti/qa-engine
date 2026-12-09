"""Rascunho da IA × decisão do QA (spec 0022).

A etapa 2 grava o que a IA propôs em casos-ia.md e o QA mantém a versão aprovada em casos.md.
Aqui, sem IA: compara os dois pelo ID do caso (CT-NN) e diz o que foi aprovado como estava,
ajustado, descartado ou acrescentado pelo QA. O rascunho não pode mudar depois do primeiro registro."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

RASCUNHO = "casos-ia.md"
APROVADO = "casos.md"
REGISTRO = "revisao.json"
_ID = re.compile(r"\b(CT-\d+)\b")


class ErroRevisao(Exception):
    """Falta arquivo ou o rascunho foi editado depois de registrado (código 2)."""


def casos(texto: str) -> dict[str, str]:
    """ID do caso -> texto normalizado do bloco, do primeiro CT-NN da linha até o próximo."""
    blocos: dict[str, list[str]] = {}
    atual = None
    for linha in texto.splitlines():
        m = _ID.search(linha)
        if m and m.group(1) not in blocos:
            atual = m.group(1)
            blocos[atual] = []
        if atual:
            blocos[atual].append(linha)
    return {k: " ".join(" ".join(v).split()).lower() for k, v in blocos.items()}


def comparar(rascunho: str, aprovado: str) -> dict[str, list[str]]:
    ia, qa = casos(rascunho), casos(aprovado)
    return {
        "iguais": sorted(k for k in ia if k in qa and ia[k] == qa[k]),
        "ajustados": sorted(k for k in ia if k in qa and ia[k] != qa[k]),
        "descartados": sorted(k for k in ia if k not in qa),
        "acrescentados": sorted(k for k in qa if k not in ia),
    }


def _hash(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()[:16]


def registrar(pasta: Path, agora: datetime | None = None) -> dict:
    ia, qa, reg = pasta / RASCUNHO, pasta / APROVADO, pasta / REGISTRO
    faltam = [p.name for p in (ia, qa) if not p.exists()]
    if faltam:
        raise ErroRevisao(f"falta {', '.join(faltam)} em {pasta}")
    h = _hash(ia)
    anterior = json.loads(reg.read_text(encoding="utf-8")) if reg.exists() else {}
    if anterior.get("rascunho_hash") and anterior["rascunho_hash"] != h:
        raise ErroRevisao(f"{RASCUNHO} mudou depois do registro de {anterior.get('rascunho_data', '?')}; "
                          "o rascunho da IA não pode ser editado")
    d = comparar(ia.read_text(encoding="utf-8"), qa.read_text(encoding="utf-8"))
    d["propostos_ia"] = len(casos(ia.read_text(encoding="utf-8")))
    d["rascunho_hash"] = h
    d["rascunho_data"] = anterior.get("rascunho_data") or (agora or datetime.now()).strftime("%Y-%m-%d")
    reg.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return d


def frase(d: dict) -> str:
    """Uma linha para tela e painel."""
    ok = len(d.get("iguais", []))
    partes = [f"{d.get('propostos_ia', 0)} proposto(s) pela IA: {ok} aprovado(s) como estava(m)"]
    if d.get("ajustados"):
        partes.append(f"{len(d['ajustados'])} ajustado(s)")
    if d.get("descartados"):
        partes.append(f"{len(d['descartados'])} descartado(s)")
    txt = ", ".join(partes)
    if d.get("acrescentados"):
        txt += f"; {len(d['acrescentados'])} acrescentado(s) pelo QA"
    return txt
