"""Caminhos e parâmetros globais do Editor de Reels."""
from __future__ import annotations

import glob
import os
import shutil
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = APP_DIR / "dados"            # memória, preferências, exemplos
JOBS_DIR = APP_DIR / "trabalhos"        # um subdiretório por vídeo em edição
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"

for _d in (DATA_DIR, JOBS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Saída
OUT_W, OUT_H, FPS = 1080, 1920, 30
COLOR_FILTER = "eq=contrast=1.06:saturation=1.12:gamma=1.02,colorbalance=rm=0.03:bm=-0.03,unsharp=5:5:0.4"
LOUDNORM = "loudnorm=I=-14:TP=-1.5:LRA=11"

# Limpeza (valores da skill aprovada). Não mudam com o estilo.
PRE_ROLL = 0.06       # antes do ataque da primeira palavra
POST_ROLL = 0.10      # depois do fim da última palavra
AUDIO_FADE = 0.013

# ------------------------------------------------------------------ estilos
# O estilo escolhido nos botões decide o ritmo. O resto do pipeline é o mesmo.
ESTILOS = {
    "padrao": {
        "nome": "Padrão",
        "gap_cut": 0.18,          # pausas >= isso são removidas
        "gap_keep_before": 0.05,
        "gap_keep_after": 0.07,
        "min_zoom_switch": 0.9,   # plano mínimo antes de trocar o zoom
        "broll_cada": (4.0, 6.0),  # um B-roll a cada N segundos de narração
        "card_in": 0.30,          # entrada do motion graphic
        "card_out": 0.22,         # saída
        "dur_max": None,
    },
    "dinamico": {
        "nome": "Dinâmico até 45 s",
        "gap_cut": 0.12,
        "gap_keep_before": 0.04,
        "gap_keep_after": 0.05,
        "min_zoom_switch": 0.6,
        "broll_cada": (3.0, 4.0),
        "card_in": 0.20,
        "card_out": 0.15,
        "dur_max": 45.0,
    },
}
DUR_FOLGA = 1.0       # a duração final fica pelo menos isso abaixo do limite

# compatibilidade: valores do estilo padrão para quem ainda lê as constantes
GAP_CUT = ESTILOS["padrao"]["gap_cut"]
GAP_KEEP_BEFORE = ESTILOS["padrao"]["gap_keep_before"]
GAP_KEEP_AFTER = ESTILOS["padrao"]["gap_keep_after"]
MIN_ZOOM_SWITCH = ESTILOS["padrao"]["min_zoom_switch"]

# ------------------------------------------------------------------ efeitos sonoros
# Gerados por código (sem música, sem arquivo externo), sempre abaixo da narração.
SOM_LIGADO = True
SOM_WHOOSH_DB = -22.0     # troca de take ou de B-roll
SOM_TICK_DB = -24.0       # entrada de título / carimbo
SOM_RISE_DB = -26.0       # 1,5 s antes do CTA
SOM_WHOOSH_DUR = 0.50     # dentro da faixa de 0,4 a 0,6 s
SOM_RISE_DUR = 1.5
SOM_FADE = 0.020          # 20 ms no início e no fim de cada som (sem clique)
SOM_MIN_INTERVALO = 2.0   # densidade máxima: 1 som a cada 2 s
SOM_DUCK = {"threshold": 0.05, "ratio": 6, "attack": 5, "release": 250}  # baixa sob a voz
SOM_SR = 48000


def _find(cmd: str, extra: list[str]) -> str:
    p = shutil.which(cmd)
    if p:
        return p
    for e in extra:
        if os.path.exists(e):
            return e
    raise FileNotFoundError(f"Não encontrei {cmd}. Instale ou ajuste config.py.")


FFMPEG = _find("ffmpeg", [r"C:\ffmpeg\bin\ffmpeg.exe"])
FFPROBE = _find("ffprobe", [r"C:\ffmpeg\bin\ffprobe.exe"])
CHROME = _find("chrome", [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
])


def find_claude() -> str | None:
    """Claude Code CLI: o do PATH ou o mais novo que vem com o app Claude."""
    p = shutil.which("claude")
    if p:
        return p
    local = os.environ.get("LOCALAPPDATA", "")
    cands = glob.glob(os.path.join(local, "Claude-Data", "*", "claude-code", "*", "*", "claude.exe"))
    cands += glob.glob(os.path.join(os.path.expanduser("~"), ".local", "bin", "claude.exe"))
    if not cands:
        return None

    def ver(path: str):
        parts = Path(path).parts
        for part in parts:
            if part.count(".") == 2 and part.replace(".", "").isdigit():
                return tuple(int(x) for x in part.split("."))
        return (0,)

    return max(cands, key=lambda c: (ver(c), os.path.getmtime(c)))


CLAUDE_MODEL = "claude-opus-5-5"

# Transcrição. "medium" acerta os nomes de marca que o "small" errava
# (MP Linha Pura saía "Mps, Linia Pura"); custa ~0,8x o tempo do áudio.
WHISPER_MODEL = "medium"
WHISPER_BEAM = 5
# a retranscrição de checagem só procura palavra cortada: o modelo pequeno dá conta
WHISPER_MODEL_CHECK = "small"

# ------------------------------------------------------------------ legendas
LEGENDA_LIGADA = True            # queima a legenda no vídeo
LEGENDA_FAMILIA = "Montserrat"   # nome da família dentro do .ttf
LEGENDA_TTF = FONTS_DIR / "Montserrat-Bold.ttf"
LEGENDA_TAM = 72                 # altura da fonte em px (tela 1080x1920)
LEGENDA_COR = "#FFFFFF"
LEGENDA_CONTORNO_COR = "#101010"
LEGENDA_BORDA_ESTILO = 1         # 1 = contorno + sombra · 3 = caixa atrás do texto
LEGENDA_CONTORNO = 6             # espessura do contorno
LEGENDA_SOMBRA = 3
LEGENDA_MARGEM_X = 90
LEGENDA_MARGEM_Y = 250           # distância do rodapé
LEGENDA_MAX_CHARS = 26           # por linha
LEGENDA_MAX_LINHAS = 2
LEGENDA_CAIXA_ALTA = False
LEGENDA_GAP = 0.40               # pausa que fecha um bloco de legenda
LEGENDA_DUR_MAX = 3.2            # duração máxima de um bloco
LEGENDA_ANTES = 0.08             # entra um pouco antes da palavra
LEGENDA_DEPOIS = 0.12            # e sai um pouco depois

# ------------------------------------------------------------------ cores dos cards
# Temas prontos do seletor de cores (aba Cards). O primeiro valor é a cor
# principal (pílulas, títulos em destaque, selos), o segundo fecha o gradiente.
PALETAS = [
    ("Rosa",      "#FF1F8E", "#C2006A"),
    ("Vermelho",  "#F0262F", "#B5121A"),
    ("Laranja",   "#F26B1D", "#B5470C"),
    ("Amarelo",   "#F2B01D", "#C07A00"),
    ("Verde",     "#2FBF71", "#17854A"),
    ("Azul",      "#2E7DF7", "#1549B0"),
    ("Roxo",      "#8B45F7", "#5A1FB0"),
    ("Preto",     "#2A2A2A", "#0E0E0E"),
]
