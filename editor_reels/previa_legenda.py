"""Prévia de um preset de legenda: só a tira da tela em que a legenda vive.

Por que uma tira e não o quadro inteiro: legenda dinâmica é MOVIMENTO — a troca
do bloco e a palavra que incha são o estilo, e uma foto parada não mostra nenhum
dos dois. Mas renderizar 1080x1920 por três segundos, quatro vezes (uma por
preset), é esperar à toa: 95% do quadro é imagem que a pessoa já conhece. Então
recorta-se a faixa onde a legenda cai e renderiza-se só ela.

Sai uma sequência de PNG, não um vídeo: o Tkinter desta máquina não tem Pillow e
só sabe abrir PNG direto no PhotoImage. Quem anima é a janela, trocando o quadro.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import cv2

from . import captions, config, media

DUR = 3.0            # segundos de prévia: dá para ver dois ou três blocos trocarem
FPS = 10             # o bastante para a troca ficar legível, e leve para animar
LARGURA = 260        # largura do PNG que a janela mostra
ALTURA_FAIXA = 520   # altura da tira recortada, em pixels de 1080x1920

# Igual para todos os presets de propósito: tira de altura diferente faz as quatro
# miniaturas ficarem de tamanhos diferentes na janela, e aí a pessoa compara o
# tamanho da moldura em vez de comparar a legenda.


def faixa(leg: dict) -> tuple[int, int]:
    """A tira de 1080x1920 que a prévia recorta: centrada no bloco de legenda."""
    alto = max(int(leg.get("tam_destaque") or 0), int(leg["tam"]))
    linhas = max(1, int(leg["max_linhas"]))
    rodape = config.OUT_H - int(leg["margem_y"])          # onde a última linha assenta
    centro = rodape - int(alto * 1.2 * linhas) // 2
    topo = max(0, min(config.OUT_H - ALTURA_FAIXA, centro - ALTURA_FAIXA // 2))
    return topo, ALTURA_FAIXA


def _fundo(job, destino: Path) -> Path | None:
    """Um quadro do material da pessoa — legenda se julga em cima da imagem dela,
    não de um cinza neutro: o que some num fundo claro é o que importa ver."""
    base = job.dir / "render" / "base.mp4" if job else None
    origem, t = None, 1.0
    if base and base.exists():
        origem = str(base)
    elif job and job.an and job.an.get("takes"):
        origem, t = job.an["takes"][0]["path"], 1.5
    if not origem:
        return None
    try:
        img = media.grab_frame(origem, t, width=config.OUT_W)
        img = cv2.resize(img, (config.OUT_W, config.OUT_H), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(destino), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
        return destino
    except Exception:
        return None


def _amostra(job, leg: dict) -> list[dict]:
    """Os blocos da prévia: as primeiras palavras REAIS do vídeo, quando existem.

    Com o texto do próprio trabalho a pessoa julga o que vai acontecer, não uma
    frase bonita de catálogo que cabe sempre.
    """
    palavras = (job.tl or {}).get("words") if job else None
    if palavras:
        corte = [dict(w) for w in palavras if w["t0"] < DUR + 1.0][:24]
        if corte:
            t0 = corte[0]["t0"]
            for w in corte:
                w["t0"] -= t0
                w["t1"] -= t0
            linhas = captions.build_lines(corte, leg)
            if linhas:
                return [l for l in linhas if l["t0"] < DUR]
    # sem trabalho aberto: frase de exemplo, com um tempo plausível por palavra
    ws, t = [], 0.0
    for p in config.PREVIA_FRASE.split():
        d = 0.14 + 0.055 * len(p)
        ws.append({"w": p, "t0": round(t, 3), "t1": round(t + d, 3)})
        t += d + 0.04
    return captions.build_lines(ws, leg)


def gerar(destino: Path, preset: str, job=None, paleta: dict | None = None,
          est: dict | None = None, largura: int = LARGURA) -> list[Path]:
    """Renderiza a prévia de um preset e devolve os quadros, em ordem.

    Devolve [] (sem estourar) quando falta ffmpeg ou a fonte: prévia é conforto,
    não pode derrubar a janela de quem só quer renderizar o vídeo.
    """
    destino = Path(destino).resolve()
    # A prévia apaga a própria pasta para regerar. Um erro de chamada não pode virar
    # um rmtree em pasta de trabalho: como em pipeline.delete_job, confere antes que
    # o caminho fica mesmo dentro de dados/.
    raiz = config.DATA_DIR.resolve()
    if destino == raiz or raiz not in destino.parents:
        raise ValueError(f"prévia fora da pasta de dados: {destino}")
    if destino.exists():
        shutil.rmtree(destino, ignore_errors=True)
    destino.mkdir(parents=True, exist_ok=True)
    if not config.FFMPEG or not captions.fonte_ok():
        return []

    leg = captions.spec(est, preset)
    linhas = _amostra(job, leg)
    if not linhas:
        return []
    captions.write_ass(linhas, destino / "legendas.ass", est, preset=preset, paleta=paleta)

    topo, altura = faixa(leg)
    fundo = _fundo(job, destino / "fundo.png")
    if fundo:
        entrada = ["-loop", "1", "-i", fundo.name]
    else:
        entrada = ["-f", "lavfi", "-i", f"color=c=0x20262E:s={config.OUT_W}x{config.OUT_H}"]
    vf = (f"{captions.filtro()},crop={config.OUT_W}:{altura}:0:{topo},"
          f"scale={largura}:-2:flags=area")
    cmd = [str(config.FFMPEG), "-y", "-v", "error", *entrada, "-t", str(DUR),
           "-vf", vf, "-r", str(FPS), "quadro_%03d.png"]
    try:
        subprocess.run(cmd, cwd=destino, check=True, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return []
    return sorted(destino.glob("quadro_*.png"))


def descrever(preset: str) -> str:
    p = config.PRESETS_LEGENDA.get(preset, {})
    return p.get("descricao", "")
