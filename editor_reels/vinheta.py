"""Vinheta final: a logo da marca sobre um fundo em gradiente (acabamento documentário).

O fecho de um vídeo de evento não é uma pílula de CTA: é a marca aparecendo
em silêncio, por três segundos, depois da última fala. Os frames são desenhados
aqui mesmo (numpy) e vão por um cano para o ffmpeg — nada de PNG na pasta.

A logo é um arquivo que o usuário põe uma vez:
  <pasta dos brutos>\\logo.png   (vale só para aquele vídeo)
  %LOCALAPPDATA%\\EditorDeReels\\dados\\logo.png   (vale para todos)
Sem logo, o programa entrega sem vinheta e diz onde pôr o arquivo.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np

from . import config

NOMES = ["logo.png", "logo.PNG", "logo.jpg", "logo.jpeg", "logo.webp"]
DUR = 3.3          # duração da vinheta
FADE = 0.34        # fade de entrada da logo
ESCALA = 0.62      # largura da logo em relação à tela
CRESCE = 0.62      # tempo até a logo assentar em 1,0
DERIVA = 0.03      # quanto ela ainda cresce até o fim (3%)
DISSOLVE = 0.42    # dissolve da última imagem da fala para a vinheta


def achar_logo(src: Path | None = None) -> Path | None:
    """A logo deste vídeo, se houver: primeiro a da pasta dos brutos, depois a geral."""
    for pasta in [p for p in (src, config.DATA_DIR) if p]:
        for n in NOMES:
            f = Path(pasta) / n
            if f.exists():
                return f
    return None


def _hex(c: str) -> tuple[int, int, int]:
    padrao = config.PALETA_NEUTRA[0].lstrip("#")
    h = (c or padrao).lstrip("#")
    if len(h) != 6:
        h = padrao
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))     # R, G, B


def _fundo(primaria: str, w: int, h: int) -> np.ndarray:
    """Gradiente radial da cor da marca: claro no meio, fechando nas bordas."""
    r, g, b = _hex(primaria)
    centro = np.array([b, g, r], dtype=np.float32)            # BGR
    meio = centro * 0.62
    borda = centro * 0.38
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xx - w / 2) / (w * 0.75)) ** 2 + ((yy - h / 2) / (h * 0.75)) ** 2)
    d = np.clip(d, 0, 1)[..., None]
    img = np.where(d < 0.5, centro + (meio - centro) * (d / 0.5),
                   meio + (borda - meio) * ((d - 0.5) / 0.5))
    return np.clip(img, 0, 255).astype(np.uint8)


def _logo_rgba(path: Path) -> np.ndarray:
    """Lê a logo e corta pela caixa do alfa (margem transparente do PNG atrapalha o centro)."""
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise RuntimeError(f"não consegui abrir a logo: {path}")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
    elif img.shape[2] == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    a = img[:, :, 3]
    ys, xs = np.where(a > 8)
    if len(xs):
        img = img[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return img


def _ease_out_back(x: float) -> float:
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def montar(logo: Path, paleta: dict, out: Path, dur: float = DUR) -> Path:
    """Renderiza a vinheta (vídeo sem áudio) e devolve o arquivo."""
    w, h, fps = config.OUT_W, config.OUT_H, config.FPS
    fundo = _fundo((paleta or {}).get("primaria", ""), w, h)
    src = _logo_rgba(logo)
    lh, lw = src.shape[:2]
    base_w = w * ESCALA
    base_h = base_w * lh / lw
    if base_h > h * 0.34:                                    # logo muito alta: cabe pela altura
        base_h = h * 0.34
        base_w = base_h * lw / lh
    n = max(2, int(round(dur * fps)))
    cmd = [config.FFMPEG, "-y", "-v", "error", "-f", "rawvideo", "-pixel_format", "bgr24",
           "-video_size", f"{w}x{h}", "-framerate", str(fps), "-i", "-",
           "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", str(out)]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE)
    try:
        for i in range(n):
            t = i / fps
            # escala: 0,86 -> 1 com ease-out back, e 3% de deriva até o fim
            k = min(1.0, t / CRESCE)
            esc = 0.86 + 0.14 * _ease_out_back(k) + DERIVA * (t / max(dur, 0.001))
            op = min(1.0, t / FADE)
            fw = max(2, int(base_w * esc))
            fh = max(2, int(base_h * esc))
            peca = cv2.resize(src, (fw, fh), interpolation=cv2.INTER_AREA
                              if fw < lw else cv2.INTER_CUBIC)
            frame = fundo.copy()
            x, y = (w - fw) // 2, int(h * 0.5 - fh / 2)
            x0, y0 = max(0, x), max(0, y)
            x1, y1 = min(w, x + fw), min(h, y + fh)
            if x1 > x0 and y1 > y0:
                rec = peca[y0 - y:y1 - y, x0 - x:x1 - x]
                alfa = (rec[:, :, 3:4].astype(np.float32) / 255.0) * op
                area = frame[y0:y1, x0:x1].astype(np.float32)
                frame[y0:y1, x0:x1] = (area * (1 - alfa) + rec[:, :, :3].astype(np.float32) * alfa)
            pr.stdin.write(frame.tobytes())
        pr.stdin.close()
    except BrokenPipeError:
        pass
    err = pr.stderr.read().decode("utf-8", "replace")
    if pr.wait() != 0:
        raise RuntimeError(f"ffmpeg falhou ao montar a vinheta: {err.strip()[:300]}")
    return out


def para_job(job_dir: Path, src: Path | None, paleta: dict, log=lambda m: None) -> Path | None:
    """A vinheta deste trabalho, ou None (com o motivo no registro) quando não há logo."""
    logo = achar_logo(src)
    if not logo:
        log("Sem vinheta: ponha a logo em PNG com fundo transparente como "
            f"'logo.png' na pasta dos brutos ou em {config.DATA_DIR}.")
        return None
    out = Path(job_dir) / "render" / "vinheta.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    montar(logo, paleta, out)
    log(f"Vinheta final de {DUR:.1f}s com {logo.name}.")
    return out
