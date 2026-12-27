"""qa baixar: o texto da PBI num arquivo local, só leitura no Azure. E a comparação que o qa novo usa.

Configuração (opcional) em ado.pbi: pasta, validade_dias, semelhanca e campos ({título da seção: campo do Azure})."""
from __future__ import annotations

import re
import time
from difflib import SequenceMatcher
from html.parser import HTMLParser
from pathlib import Path

from . import plano as pl
from .config import Config, ErroConfig

CAMPOS = {"Descrição": "System.Description", "Critérios de aceite": "Microsoft.VSTS.Common.AcceptanceCriteria"}
MARCA = "Baixada do Azure em "  # só arquivo com esta linha é apagado pela limpeza
VAZIO = "(vazio)"
MINIMO_PALAVRAS = 20  # menos que isto não dá para dizer que duas PBIs são iguais
_BLOCOS = {"p", "div", "br", "li", "tr", "ul", "ol", "table", "h1", "h2", "h3", "h4", "h5", "h6"}


class _Texto(HTMLParser):
    def __init__(self):
        super().__init__()
        self.partes: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in _BLOCOS:
            self.partes.append("\n")
        self.partes.append({"li": "- ", "td": " | ", "th": " | ", "img": "[imagem]"}.get(tag, ""))

    def handle_endtag(self, tag):
        if tag in _BLOCOS:
            self.partes.append("\n")

    def handle_data(self, data):
        self.partes.append(re.sub(r"\s+", " ", data))


def para_texto(html: str) -> str:
    p = _Texto()
    p.feed(html or "")
    p.close()
    linhas = [re.sub(r"\s+", " ", linha).strip() for linha in "".join(p.partes).split("\n")]
    return re.sub(r"(?m)^-\n", "- ", "\n".join(linha for linha in linhas if linha))


def _opcoes(cfg: Config) -> dict:
    return (cfg.ado or {}).get("pbi") or {}


def pasta(cfg: Config) -> Path:
    p = (cfg.raiz / _opcoes(cfg).get("pasta", "pbis")).resolve()
    if cfg.raiz.resolve() not in p.parents:
        raise ErroConfig("ado.pbi.pasta precisa ser uma pasta dentro do projeto")
    return p


def limpar(cfg: Config, dias: float | None = None) -> int:
    """Apaga os textos baixados há mais de N dias (padrão: ado.pbi.validade_dias, 15)."""
    dias = float(_opcoes(cfg).get("validade_dias", 15)) if dias is None else dias
    n = 0
    for arq in pasta(cfg).glob("*.md"):
        if (arq.stem.isdigit() and time.time() - arq.stat().st_mtime >= dias * 86400
                and f"\n{MARCA}" in arq.read_text(encoding="utf-8")):
            arq.unlink()
            n += 1
    return n


def baixar(cfg: Config, pbi: str) -> tuple[Path, dict]:
    if not pbi.isdigit():
        raise ErroConfig(f"'{pbi}' não é um número de PBI do Azure")
    f = pl.cliente(cfg, int(pbi)).work_item(int(pbi))["fields"]
    linhas = [f"# PBI {pbi} - {f.get('System.Title', '')}", "",
              f"Tipo: {f.get('System.WorkItemType', '')} | Estado: {f.get('System.State', '')} | "
              f"Sprint: {f.get('System.IterationPath', '')} | Tags: {f.get('System.Tags', '')}",
              f"{MARCA}{time.strftime('%Y-%m-%d')} | Alterada em {f.get('System.ChangedDate', '')[:16]}"]
    for nome, campo in (_opcoes(cfg).get("campos") or CAMPOS).items():
        linhas += ["", f"## {nome}", para_texto(str(f.get(campo) or "")) or VAZIO]
    arq = pasta(cfg) / f"{pbi}.md"
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return arq, f


def _palavras(arq: Path) -> list[str]:
    """Só o conteúdo: sem cabeçalho, título de seção e seção vazia, que são iguais em toda PBI."""
    corpo = arq.read_text(encoding="utf-8").partition("\n## ")[2]
    return re.findall(r"\w+", "\n".join(x for x in corpo.splitlines()[1:] if not x.startswith("## ") and x != VAZIO).lower())


def parecidas(cfg: Config, pbi: str) -> list[tuple[str, float]]:
    """PBIs já baixadas com texto quase igual ao desta, da mais parecida para a menos."""
    minimo, arq = float(_opcoes(cfg).get("semelhanca", 0.85)), pasta(cfg) / f"{pbi}.md"
    esta = _palavras(arq) if arq.exists() else []
    if len(esta) < MINIMO_PALAVRAS:
        return []
    achadas = []
    for outra in pasta(cfg).glob("*.md"):
        if outra == arq or not outra.stem.isdigit():
            continue
        s = SequenceMatcher(None, esta, _palavras(outra), autojunk=False)
        if s.quick_ratio() >= minimo and (r := s.ratio()) >= minimo:
            achadas.append((outra.stem, r))
    return sorted(achadas, key=lambda x: -x[1])
