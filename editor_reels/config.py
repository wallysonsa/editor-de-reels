"""Caminhos e parâmetros globais do Editor de Reels."""
from __future__ import annotations

import glob
import os
import shutil
import sys
from pathlib import Path

# ------------------------------------------------------------------ onde ficam as coisas
# Rodando do código-fonte: tudo mora na pasta do projeto.
# Rodando congelado (.exe do PyInstaller): o que é só leitura (assets, ffmpeg, Chromium,
# modelos) vem de dentro do pacote, e o que o programa escreve vai para
# %LOCALAPPDATA%\EditorDeReels, onde o usuário sempre pode gravar.
CONGELADO = bool(getattr(sys, "frozen", False))

if CONGELADO:
    PACOTE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    APP_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "EditorDeReels"
    VENDOR_DIR = PACOTE_DIR / "vendor"
else:
    # A pasta do programa é a do arranque.py, não a deste arquivo. Rodando do código,
    # uma atualização baixada vive em <programa>/codigo/<versao>/, e daí "dois níveis
    # acima deste arquivo" apontaria para dentro da atualização — o programa perderia
    # o ffmpeg, o Chromium, o modelo e a memória na primeira vez que se atualizasse.
    try:
        import arranque
        PACOTE_DIR = arranque.pacote_dir()
    except Exception:
        PACOTE_DIR = Path(__file__).resolve().parent.parent
    APP_DIR = PACOTE_DIR
    VENDOR_DIR = PACOTE_DIR / "empacotar" / "vendor"

# Os assets (motion.html, fontes) andam com o CÓDIGO, não com o runtime: ficam ao lado
# deste arquivo, seja na pasta do projeto, no codigo_base do .exe ou numa atualização
# baixada. Assim mudar o desenho dos cards entra nos 360 KB da atualização.
ASSETS_DIR = Path(__file__).resolve().parent / "assets"

DATA_DIR = APP_DIR / "dados"            # memória, preferências, exemplos
JOBS_DIR = APP_DIR / "trabalhos"        # um subdiretório por vídeo em edição
FONTS_DIR = ASSETS_DIR / "fonts"
MODELOS_DIR = VENDOR_DIR / "modelos"    # modelos do Whisper embutidos
SEMENTE_DIR = PACOTE_DIR / "dados_semente"   # memória de fábrica (só existe no .exe)

for _d in (DATA_DIR, JOBS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Na primeira abertura do .exe, a memória de fábrica vira a memória deste computador.
if CONGELADO and SEMENTE_DIR.is_dir():
    for _f in SEMENTE_DIR.iterdir():
        _alvo = DATA_DIR / _f.name
        if _f.is_file() and not _alvo.exists():
            shutil.copy2(_f, _alvo)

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

# ------------------------------------------------------------------ B-roll sobre a fala
# Corte seco para o vídeo de apoio por cima do take em câmera: a voz continua,
# só a imagem troca. É o que faz os apoios aparecerem mesmo sem narração.
BROLL_EM_FALA = True
BROLL_CUT_DUR = (1.2, 2.2)    # duração de cada entrada de apoio (mín., máx.)
BROLL_CUT_INICIO = 2.0        # não cobre o começo (o apresentador aparece primeiro)
BROLL_CUT_FIM = 1.2           # nem o fecho do take
BROLL_CUT_MIN_TAKE = 6.0      # take curto não ganha apoio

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
    """Primeiro o que vem embutido no pacote, depois o PATH, depois caminhos conhecidos."""
    embutido = VENDOR_DIR / "ffmpeg" / f"{cmd}.exe"
    if embutido.exists():
        return str(embutido)
    p = shutil.which(cmd)
    if p:
        return p
    for e in extra:
        if os.path.exists(e):
            return e
    raise FileNotFoundError(f"Não encontrei {cmd}. Instale ou ajuste config.py.")


def _find_chrome() -> str:
    """O Chromium embutido no pacote; se não houver, o Chrome instalado na máquina."""
    for g in sorted(VENDOR_DIR.glob("chromium/**/chrome.exe")):
        return str(g)
    return _find("chrome", [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ])


FFMPEG = _find("ffmpeg", [r"C:\ffmpeg\bin\ffmpeg.exe"])
FFPROBE = _find("ffprobe", [r"C:\ffmpeg\bin\ffprobe.exe"])
CHROME = _find_chrome()


def claude_candidatos() -> list[str]:
    """Todos os Claude Code desta máquina, do mais provável para o menos.

    Devolve lista porque "existe" não é "serve": o CLI do PATH pode estar sem login
    enquanto outro está logado. Quem escolhe é o conta.py, que testa cada um.
    """
    achados = []
    p = shutil.which("claude")
    if p:
        achados.append(p)
    local = os.environ.get("LOCALAPPDATA", "")
    cands = glob.glob(os.path.join(local, "Claude-Data", "*", "claude-code", "*", "*", "claude.exe"))
    cands += glob.glob(os.path.join(os.path.expanduser("~"), ".local", "bin", "claude.exe"))

    def ver(path: str):
        for part in Path(path).parts:
            if part.count(".") == 2 and part.replace(".", "").isdigit():
                return tuple(int(x) for x in part.split("."))
        return (0,)

    achados += sorted(cands, key=lambda c: (ver(c), os.path.getmtime(c)), reverse=True)
    vistos, saida = set(), []
    for c in achados:
        k = os.path.normcase(os.path.abspath(c))
        if k not in vistos:
            vistos.add(k)
            saida.append(c)
    return saida


def find_claude() -> str | None:
    """O primeiro Claude Code encontrado, sem olhar se está logado."""
    c = claude_candidatos()
    return c[0] if c else None


CLAUDE_MODEL = "claude-opus-5-5"

# Transcrição. O "medium" acerta nome de marca que o "small" transformava em outra
# coisa (às vezes em três palavras no lugar de uma); custa ~0,8x o tempo do áudio.
WHISPER_MODEL = "medium"
WHISPER_BEAM = 5
# A retranscrição de checagem só procura palavra cortada pela edição. Usava o modelo
# pequeno, mas carregar um segundo modelo custava 464 MB no instalador e mais RAM do
# que os poucos segundos que economizava. Reaproveita o "medium", que já está na memória.
WHISPER_MODEL_CHECK = WHISPER_MODEL


def whisper_path(nome: str) -> str:
    """Pasta do modelo embutido no pacote; se não houver, o nome (aí o faster-whisper baixa)."""
    d = MODELOS_DIR / nome
    return str(d) if (d / "model.bin").exists() else nome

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
