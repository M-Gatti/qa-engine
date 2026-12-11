"""Evidência por PBI: 1 vídeo por perfil, arquivos manuais do mobile e 1 PDF de resumo."""
from __future__ import annotations

import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from fpdf import FPDF

from .config import ErroConfig, Config
from .relatorio import Caso, Resumo

EXT_MANUAIS = {".mp4", ".mov", ".webm", ".mkv", ".png", ".jpg", ".jpeg", ".pdf"}


def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        exe = shutil.which("ffmpeg")
        if not exe:
            raise RuntimeError("ffmpeg não encontrado: pip install imageio-ffmpeg")
        return exe


def nome_seguro(txt: str) -> str:
    return re.sub(r"[^\w.-]+", "-", txt, flags=re.UNICODE).strip("-")


def videos_em_ordem(casos: list[Caso]) -> list[Path]:
    """Vídeos dos casos de um perfil, na ordem em que os testes começaram."""
    saida = []
    for c in sorted(casos, key=lambda c: c.inicio):
        for v in c.videos:
            p = Path(v)
            if p.exists() and p not in saida:
                saida.append(p)
    return saida


def juntar_videos(videos: list[Path], destino: Path, formato: str = "webm") -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    lista = destino.with_suffix(".txt")
    lista.write_text("".join(f"file '{v.resolve().as_posix()}'\n" for v in videos), encoding="utf-8")
    base = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista)]
    if formato == "mp4":
        cmd = base + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p", "-an", str(destino)]
    else:
        cmd = base + ["-c", "copy", str(destino)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 and formato != "mp4":
        # tamanhos diferentes entre vídeos: recodifica em VP8
        cmd = base + ["-c:v", "libvpx", "-b:v", "1M", "-an", str(destino)]
        r = subprocess.run(cmd, capture_output=True, text=True)
    lista.unlink(missing_ok=True)
    if r.returncode != 0 or not destino.exists():
        raise RuntimeError(f"ffmpeg falhou ao juntar vídeos: {r.stderr.strip()[:300]}")
    return destino


def _latin1(txt: str) -> str:
    return (txt or "").replace("›", ">").replace("–", "-").replace("—", "-").encode("latin-1", "replace").decode("latin-1")


def _print_final(c) -> Path | None:
    """O print "estado final" do caso; senão o último print que o Playwright anexou."""
    prints = [Path(p) for p in c.prints if Path(p).exists()]
    finais = [p for p in prints if p.stem.startswith("estado-final")]
    return (finais or prints or [None])[-1]


def gerar_pdf(cfg: Config, pbi: str, resumo: Resumo, destino: Path, manuais: list[Path], quando: str) -> Path:
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_page()
    status = "APROVADO" if resumo.aprovado else "REPROVADO"
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, _latin1(f"Evidência de QA - PBI {pbi}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    for linha in (
        f"Projeto: {cfg.projeto}",
        f"Execução: {quando}",
        f"Ambiente: {cfg.base_url}",
        f"Resultado: {status} ({resumo.placar()}, {resumo.duracao_ms / 1000:.0f}s)",
        "Gerado por qa-engine",
    ):
        pdf.cell(0, 6, _latin1(linha), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    prefixos = {c.titulo.split(" › ")[0] for c in resumo.casos if " › " in c.titulo}
    comum = prefixos.pop() + " › " if len(prefixos) == 1 and all(" › " in c.titulo for c in resumo.casos) else ""
    for perfil, casos in resumo.por_perfil().items():
        ok = sum(c.status in ("passou", "instavel") for c in casos)
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, _latin1(f"Perfil {perfil}: {ok}/{len(casos)}"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        with pdf.table(col_widths=(120, 25, 20), text_align=("LEFT", "CENTER", "RIGHT"), line_height=5) as t:
            cab = t.row()
            for h in ("Caso", "Resultado", "Tempo"):
                cab.cell(h)
            for c in casos:
                linha = t.row()
                titulo = c.titulo[len(comum):] if comum else c.titulo
                titulo += f"\n  {c.erro}" if c.erro else ""
                linha.cell(_latin1(titulo))
                linha.cell(_latin1(c.status))
                linha.cell(f"{c.duracao_ms / 1000:.1f}s")
        pdf.ln(2)
    # print do estado final de cada caso (a fixture do motor tira ao terminar): a prova que dá para ler
    com_print = [(perfil, c, _print_final(c)) for perfil, casos in resumo.por_perfil().items() for c in casos]
    com_print = [x for x in com_print if x[2]]
    if com_print:
        for perfil, c, img in com_print:
            pdf.add_page()
            titulo = c.titulo[len(comum):] if comum else c.titulo
            pdf.set_font("Helvetica", "B", 11)
            pdf.multi_cell(0, 6, _latin1(f"{titulo}  [{perfil}] - {c.status}"), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
            try:
                pdf.image(str(img), w=pdf.epw)
            except Exception:  # noqa: BLE001 - imagem ilegível não derruba o PDF
                pdf.set_font("Helvetica", "", 9)
                pdf.cell(0, 5, _latin1(f"(print ilegível: {img.name})"), new_x="LMARGIN", new_y="NEXT")
    if manuais:
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, "Evidências manuais", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        for m in manuais:
            pdf.cell(0, 5, _latin1(f"- {m.name}"), new_x="LMARGIN", new_y="NEXT")
    destino.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(destino))
    return destino


def gerar(cfg: Config, pbi: str, pasta_execucao: Path, resumo: Resumo) -> tuple[Path, list[Path], list[str]]:
    """Gera tudo em saida/<pbi>/evidencias/ (limpa a pasta antes). Devolve pasta, arquivos e avisos."""
    destino = cfg.dir_pbi(pbi) / "evidencias"
    if destino.exists():
        try:
            shutil.rmtree(destino)
        except PermissionError as e:
            preso = getattr(e, "filename", "") or str(destino)
            raise ErroConfig(f"a pasta de evidências está em uso ({Path(preso).name}): feche o PDF, o vídeo, a janela "
                             f"do Explorador e terminais abertos nela, e rode de novo") from None
    destino.mkdir(parents=True)
    avisos: list[str] = []
    # o carimbo da execução no nome deixa anexar uma execução nova na mesma Task sem colidir
    carimbo = pasta_execucao.name[:13]  # AAAAMMDD-HHMM
    sufixo = f"_{carimbo}" + ("" if resumo.aprovado else "_REPROVADO")
    arquivos: list[Path] = []

    ext = "mp4" if cfg.video == "mp4" else "webm"
    for perfil, casos in resumo.por_perfil().items():
        videos = videos_em_ordem(casos)
        if not videos:
            avisos.append(f"perfil {perfil} sem vídeo")
            continue
        alvo = destino / f"{nome_seguro(pbi)}_web_{nome_seguro(perfil)}{sufixo}.{ext}"
        arquivos.append(juntar_videos(videos, alvo, cfg.video))

    manuais_origem = cfg.raiz / cfg.pasta_manual / pbi
    manuais: list[Path] = []
    if manuais_origem.exists():
        for f in sorted(manuais_origem.iterdir()):
            if f.is_file() and f.suffix.lower() in EXT_MANUAIS:
                copia = destino / f.name
                shutil.copy2(f, copia)
                manuais.append(copia)
    else:
        avisos.append(f"sem evidência manual em {cfg.pasta_manual}/{pbi}/ (mobile)")

    quando = datetime.strptime(pasta_execucao.name, "%Y%m%d-%H%M%S").strftime("%d/%m/%Y %H:%M")
    pdf = gerar_pdf(cfg, pbi, resumo, destino / f"{nome_seguro(pbi)}_resumo{sufixo}.pdf", manuais, quando)
    return destino, [pdf, *arquivos, *manuais], avisos
