"""Plano de anexos na Task de QA: montar, gravar (json + md), hash e aplicar com conferência."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .ado import URL_PADRAO, AdoCliente, ErroTrava, anexos_existentes, tamanhos_anexos
from .config import Config, ErroConfig


@dataclass
class Plano:
    pbi: str
    task: int
    tipo_task: str
    titulo_task: str
    arquivos: list[dict]          # {nome, caminho, bytes, sha256, acao: anexar|pular}
    comentario: str
    bloqueios: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def conteudo_hash(self) -> dict:
        return {
            "pbi": self.pbi,
            "task": self.task,
            "arquivos": [{k: a[k] for k in ("nome", "bytes", "sha256", "acao")} for a in self.arquivos],
            "comentario": self.comentario,
            "bloqueios": self.bloqueios,
        }

    @property
    def hash(self) -> str:
        bruto = json.dumps(self.conteudo_hash(), sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(bruto).hexdigest()[:12]

    @property
    def a_anexar(self) -> list[dict]:
        return [a for a in self.arquivos if a["acao"] == "anexar"]


def sha256_arquivo(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def cliente(cfg: Config, *work_items: int) -> AdoCliente:
    ado = cfg.ado or {}
    pat_env = ado.get("pat_env", "ADO_PAT")
    token = cfg.ambiente().get(pat_env, "")
    if not token:
        raise ErroConfig(f"variável {pat_env} vazia (token do Azure DevOps no .env)")
    return AdoCliente(ado.get("url_base", URL_PADRAO), ado.get("organizacao", ""),
                      ado.get("projeto", ""), token, {int(i) for i in work_items})


def hash_de(conteudo: dict) -> str:
    return hashlib.sha256(json.dumps(conteudo, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def conferir_hash(arq: Path, aprovado: str, refazer: str) -> None:
    """O hash aprovado tem de ser o do último plano mostrado."""
    if not arq.exists() or json.loads(arq.read_text(encoding="utf-8")).get("hash") != aprovado:
        raise ErroTrava(f"hash aprovado ({aprovado}) não é o do último plano. Rode {refazer} de novo")


def cita_ferramenta(cfg: Config, texto: str) -> list[str]:
    """Palavras de ado.nao_citar que aparecem no texto que vai para o Azure."""
    palavras = (cfg.ado or {}).get("nao_citar", ["qa-engine", "harness", "playwright"])
    return [p for p in palavras if str(p).lower() in texto.lower()]


def montar(cfg: Config, pbi: str, task: int, cli: AdoCliente | None = None) -> Plano:
    ado = cfg.ado or {}
    pasta = cfg.dir_pbi(pbi) / "evidencias"
    limite_mb = float(ado.get("limite_anexo_mb", 60))
    tipo_permitido = ado.get("tipo_task", "Task")
    bloqueios: list[str] = []
    avisos: list[str] = []

    from .evidencias import arquivos_atuais
    arquivos_locais = sorted(arquivos_atuais(pasta))
    if not arquivos_locais:
        bloqueios.append(f"nenhuma evidência em {pasta.relative_to(cfg.raiz).as_posix()}: rode qa evidencias {pbi}")
    if any("_REPROVADO" in p.name for p in arquivos_locais):
        avisos.append("EXECUÇÃO REPROVADA: as evidências mostram falha")

    cli = cli or cliente(cfg, task)
    wi = cli.work_item(task)
    campos = wi.get("fields") or {}
    tipo = campos.get("System.WorkItemType", "?")
    titulo = campos.get("System.Title", "")
    if tipo != tipo_permitido:
        bloqueios.append(f"work item {task} é '{tipo}', só anexo em '{tipo_permitido}'")
    prefixo = ado.get("prefixo_titulo", "")
    if prefixo and not titulo.startswith(prefixo):
        bloqueios.append(f"título da Task não começa com '{prefixo}'")
    ja = set(anexos_existentes(wi))

    arquivos = []
    for p in arquivos_locais:
        tam = p.stat().st_size
        acao = "pular" if p.name in ja else "anexar"
        if tam > limite_mb * 1024 * 1024:
            bloqueios.append(f"{p.name} tem {tam / 1048576:.1f} MB (limite {limite_mb:g} MB)")
        arquivos.append({"nome": p.name, "caminho": str(p), "bytes": tam, "sha256": sha256_arquivo(p), "acao": acao})
    if arquivos and not [a for a in arquivos if a["acao"] == "anexar"]:
        bloqueios.append("todos os arquivos já estão anexados nesta Task")

    modelo = ado.get("comentario", "Evidências de QA da PBI {pbi} anexadas ({n} arquivo(s)).")
    comentario = (modelo or "").format(pbi=pbi, n=len([a for a in arquivos if a["acao"] == "anexar"]))
    if any(x in comentario.lower() for x in ("qa-engine", "harness", "automa")):
        avisos.append("o comentário cita a ferramenta; ajuste ado.comentario no qa.config.yaml")
    return Plano(pbi, int(task), tipo, titulo, arquivos, comentario, bloqueios, avisos)


def gravar(cfg: Config, plano: Plano) -> tuple[Path, Path]:
    pasta = cfg.dir_pbi(plano.pbi)
    pasta.mkdir(parents=True, exist_ok=True)
    js = pasta / "plano.json"
    js.write_text(json.dumps({**plano.conteudo_hash(), "hash": plano.hash, "tipo_task": plano.tipo_task,
                              "titulo_task": plano.titulo_task, "avisos": plano.avisos}, ensure_ascii=False, indent=2),
                  encoding="utf-8")
    md = pasta / "plano.md"
    linhas = [f"# Plano de anexos - PBI {plano.pbi}", "",
              f"- Task: {plano.task} ({plano.tipo_task}) {plano.titulo_task}",
              f"- Hash: `{plano.hash}`", ""]
    for a in plano.avisos:
        linhas.append(f"> AVISO: {a}")
    for b in plano.bloqueios:
        linhas.append(f"> BLOQUEADO: {b}")
    linhas += ["", "| Arquivo | Tamanho | Ação |", "|---|---|---|"]
    for a in plano.arquivos:
        linhas.append(f"| {a['nome']} | {a['bytes'] / 1048576:.2f} MB | {a['acao']} |")
    linhas += ["", f"Comentário na Task: {plano.comentario or '(nenhum)'}", "",
               f"Para aplicar: `qa aplicar {plano.pbi} --hash {plano.hash}`"]
    md.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return js, md


def task_do_plano(cfg: Config, pbi: str) -> int:
    js = cfg.dir_pbi(pbi) / "plano.json"
    if not js.exists():
        raise ErroConfig(f"sem plano para {pbi}: rode qa plano {pbi} --task <id>")
    return int(json.loads(js.read_text(encoding="utf-8"))["task"])


def aplicar(cfg: Config, pbi: str, hash_aprovado: str, cli: AdoCliente | None = None) -> list[str]:
    """Refaz o plano a partir do disco e da Task; só aplica se o hash bater. Devolve linhas do resumo."""
    task = task_do_plano(cfg, pbi)
    cli = cli or cliente(cfg, task)
    plano = montar(cfg, pbi, task, cli)
    gravado = json.loads((cfg.dir_pbi(pbi) / "plano.json").read_text(encoding="utf-8"))
    if gravado.get("hash") != hash_aprovado:
        raise ErroTrava(f"hash aprovado ({hash_aprovado}) não é o do plano gravado ({gravado.get('hash')}). Rode qa plano de novo.")
    aplicado = cfg.dir_pbi(pbi) / "aplicado.json"
    if aplicado.exists() and json.loads(aplicado.read_text(encoding="utf-8")).get("hash") == hash_aprovado:
        raise ErroTrava(f"este plano ({hash_aprovado}) já foi aplicado. Veja qa status {pbi}.")
    if plano.hash != hash_aprovado:
        raise ErroTrava("o plano mudou desde a aprovação (arquivo trocado, anexo novo na Task ou plano editado). "
                        "Rode qa plano de novo e aprove o novo hash.")
    if plano.bloqueios:
        raise ErroTrava("plano bloqueado: " + "; ".join(plano.bloqueios))

    rev = cli.work_item(task).get("rev")
    enviados = []
    for a in plano.a_anexar:
        caminho = Path(a["caminho"])
        conteudo = caminho.read_bytes()
        if hashlib.sha256(conteudo).hexdigest() != a["sha256"]:
            raise ErroTrava(f"{a['nome']} mudou durante o envio")
        url = cli.enviar_anexo(a["nome"], conteudo)
        enviados.append((url, f"QA {pbi}"))
    cli.ligar_anexos(task, enviados, plano.comentario, rev=rev)

    # leitura de volta (P1): nome e tamanho
    depois = tamanhos_anexos(cli.work_item(task))
    linhas = []
    faltando = []
    for a in plano.a_anexar:
        tam = depois.get(a["nome"])
        ok = tam is not None and (tam == -1 or tam == a["bytes"])
        linhas.append(f"  {'OK' if ok else 'x '} {a['nome']}")
        if not ok:
            faltando.append(a["nome"])
    if faltando:
        linhas.append(f"  DIVERGÊNCIA: {len(faltando)} anexo(s) não aparecem na Task {task}")
    (cfg.dir_pbi(pbi) / "aplicado.json").write_text(
        json.dumps({"hash": hash_aprovado, "task": task, "anexados": [a["nome"] for a in plano.a_anexar],
                    "faltando": faltando}, ensure_ascii=False, indent=2), encoding="utf-8")
    return linhas


def rel(cfg: Config, p: Path) -> str:
    try:
        return str(p.relative_to(cfg.raiz)).replace(os.sep, "/")
    except ValueError:
        return str(p)
