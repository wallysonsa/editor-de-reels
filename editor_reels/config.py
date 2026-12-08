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
# Dois estilos de vídeo. O estilo decide o RITMO do corte, a cadência do B-roll e
# o preset de legenda; o limite de tempo é escolhido à parte (DURACOES).
ESTILOS = {
    "legendas": {
        "nome": "Legendas / cortes dinâmicos",
        "gap_cut": 0.16,          # pausas >= isso são removidas
        "gap_keep_before": 0.05,
        "gap_keep_after": 0.06,
        "min_zoom_switch": 0.8,   # plano mínimo antes de trocar o zoom
        "zooms": (1.0, 1.06, 1.12),   # níveis de zoom que se alternam
        "broll_cada": (4.0, 6.0),  # um B-roll a cada N segundos de narração
        "card_in": 0.28,          # entrada do motion graphic
        "card_out": 0.20,         # saída
        "card_cada": (3.0, 5.0),  # densidade pedida ao plano
        "legenda": "chave",       # preset de legenda (ver LEGENDA_PRESETS)
        "punch": True,            # punch de zoom no corte que cai em palavra forte
    },
    "evento": {
        "nome": "Evento (recap)",
        "gap_cut": 0.20,
        "gap_keep_before": 0.06,
        "gap_keep_after": 0.08,
        "min_zoom_switch": 1.1,
        "zooms": (1.0, 1.05),
        "broll_cada": (5.0, 8.0),
        "card_in": 0.34,
        "card_out": 0.26,
        "card_cada": (6.0, 9.0),
        "legenda": "bloco",
        "punch": False,
    },
}

# Limite de duração, agora separado do estilo: qualquer estilo pode ter limite.
DURACOES = [(None, "Sem limite"), (30, "Até 30 s"), (45, "Até 45 s"),
            (60, "Até 60 s"), (90, "Até 90 s")]
DURACAO_PADRAO = 45

# Quanto mais curto o limite, mais apertado o ritmo. Estes valores sobrescrevem
# os do estilo; "folgado" (sem limite) não mexe em nada.
RITMOS = {
    "apertado": {"gap_cut": 0.12, "gap_keep_before": 0.04, "gap_keep_after": 0.05,
                 "min_zoom_switch": 0.6, "broll_cada": (3.0, 4.0),
                 "card_in": 0.20, "card_out": 0.15, "card_cada": (2.0, 4.0)},
    "medio": {"gap_cut": 0.14, "gap_keep_before": 0.05, "gap_keep_after": 0.06,
              "min_zoom_switch": 0.7, "broll_cada": (3.5, 5.0),
              "card_in": 0.24, "card_out": 0.18, "card_cada": (3.0, 4.5)},
}


def ritmo_de(dur_max: float | None) -> str:
    """Qual conjunto de RITMOS um limite de tempo pede."""
    if not dur_max:
        return "folgado"
    return "apertado" if dur_max <= 45 else "medio"


DUR_FOLGA = 1.0       # a duração final fica pelo menos isso abaixo do limite

# ------------------------------------------------------------------ B-roll sobre a fala
# Corte seco para o vídeo de apoio por cima do take em câmera: a voz continua,
# só a imagem troca. É o que faz os apoios aparecerem mesmo sem narração.
BROLL_EM_FALA = True
BROLL_CUT_DUR = (1.2, 2.2)    # duração de cada entrada de apoio (mín., máx.)
BROLL_CUT_INICIO = 2.0        # não cobre o começo (o apresentador aparece primeiro)
BROLL_CUT_FIM = 1.2           # nem o fecho do take
BROLL_CUT_MIN_TAKE = 6.0      # take curto não ganha apoio

# ------------------------------------------------------------------ punch de zoom
# Empurrãozinho de escala nos primeiros frames de um corte que cai numa palavra
# forte: a imagem entra 6% maior e assenta em 4 frames. O resto do trecho fica
# no zoom estático de sempre, então não há custo de qualidade fora do punch.
PUNCH_Z = 1.06
PUNCH_FRAMES = 4
PUNCH_MIN_INTERVALO = 3.5     # no máximo um punch a cada N segundos
PUNCH_JANELA = 0.20           # a palavra forte tem de cair até isso do corte

# compatibilidade: valores do estilo de legendas para quem ainda lê as constantes
GAP_CUT = ESTILOS["legendas"]["gap_cut"]
GAP_KEEP_BEFORE = ESTILOS["legendas"]["gap_keep_before"]
GAP_KEEP_AFTER = ESTILOS["legendas"]["gap_keep_after"]
MIN_ZOOM_SWITCH = ESTILOS["legendas"]["min_zoom_switch"]

# ------------------------------------------------------------------ efeitos sonoros
# Gerados por código (sem música, sem arquivo externo), sempre abaixo da narração.
SOM_LIGADO = True
SOM_WHOOSH_DB = -22.0     # troca de take ou de B-roll
SOM_TICK_DB = -24.0       # entrada de título / carimbo
SOM_RISE_DB = -26.0       # 1,5 s antes do CTA
SOM_TITULO_DB = -19.0     # whoosh de título: o som que marca o motion graphic grande
SOM_WHOOSH_DUR = 0.50     # dentro da faixa de 0,4 a 0,6 s
SOM_TITULO_DUR = 0.46     # ar subindo + queda grave, na entrada do título
SOM_RISE_DUR = 1.5
SOM_WHOOSH_VARIANTES = 3  # o whoosh de corte alterna entre N desenhos
SOM_FADE = 0.020          # 20 ms no início e no fim de cada som (sem clique)
SOM_MIN_INTERVALO = 0.9   # distância mínima entre dois sons quaisquer
SOM_MIN_IGUAL = 2.0       # e entre dois sons do MESMO tipo (sem eco de whoosh)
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
# A legenda é parte do estilo, não um detalhe: LEGENDA_BASE traz o padrão e cada
# preset muda o que precisa. O estilo do vídeo escolhe o preset (ESTILOS[...]["legenda"]),
# e quem edita pode trocar na aba Legendas.
LEGENDA_LIGADA = True            # queima a legenda no vídeo
LEGENDA_FAMILIA = "Montserrat"   # nome da família dentro do .ttf
LEGENDA_TTF = FONTS_DIR / "Montserrat-Bold.ttf"

LEGENDA_BASE = {
    "tam": 72,                   # altura da fonte em px (tela 1080x1920)
    "cor": "#FFFFFF",
    "contorno_cor": "#101010",
    "borda_estilo": 1,           # 1 = contorno + sombra · 3 = caixa atrás do texto
    "contorno": 6,
    "sombra": 3,
    "margem_x": 90,
    "margem_y": 250,             # distância do rodapé
    "max_chars": 26,             # por linha
    "max_linhas": 2,
    "max_palavras": 8,           # palavras por bloco (o que dá o ritmo da legenda)
    "caixa_alta": False,
    "gap": 0.40,                 # pausa que fecha um bloco de legenda
    "dur_max": 3.2,              # duração máxima de um bloco
    "antes": 0.08,               # entra um pouco antes da palavra
    "depois": 0.12,              # e sai um pouco depois
    "destaque": "nenhum",        # nenhum · chave (palavra forte colorida) · ativa (palavra a palavra)
    "destaque_cor": "",          # "" = cor primária da paleta do vídeo
    "destaque_escala": 112,      # % de escala da palavra em destaque
    "anim": "fade",              # fade · pop · subir
    "anim_dur": 0.12,            # duração da entrada de cada bloco
}

LEGENDA_PRESETS = {
    "chave": {"nome": "Palavra-chave em destaque",
              "ajuda": "Blocos de até 5 palavras, caixa alta, e a palavra forte na cor da marca.",
              "max_palavras": 5, "max_chars": 18, "max_linhas": 2, "tam": 78,
              "caixa_alta": True, "destaque": "chave", "anim": "pop",
              "margem_y": 300, "dur_max": 2.6, "gap": 0.32},
    "palavra": {"nome": "Palavra por palavra",
                "ajuda": "Até 3 palavras por vez e a palavra falada acende na cor da marca.",
                "max_palavras": 3, "max_chars": 14, "max_linhas": 1, "tam": 96,
                "caixa_alta": True, "destaque": "ativa", "anim": "pop",
                "margem_y": 330, "dur_max": 1.7, "gap": 0.28, "contorno": 8},
    "bloco": {"nome": "Bloco limpo",
              "ajuda": "A legenda discreta de sempre: duas linhas, branca, sem destaque.",
              "max_palavras": 9, "max_chars": 26, "max_linhas": 2, "tam": 70,
              "caixa_alta": False, "destaque": "nenhum", "anim": "fade",
              "margem_y": 250, "dur_max": 3.2, "gap": 0.40},
}
LEGENDA_PRESET_PADRAO = "chave"


def legenda_preset(nome: str | None = None) -> dict:
    """Parâmetros efetivos de um preset de legenda (base + o que o preset muda)."""
    d = dict(LEGENDA_BASE)
    d["id"] = nome if nome in LEGENDA_PRESETS else LEGENDA_PRESET_PADRAO
    d.update(LEGENDA_PRESETS[d["id"]])
    return d


# compatibilidade: quem ainda lê as constantes soltas vê o padrão da base
LEGENDA_TAM = LEGENDA_BASE["tam"]
LEGENDA_COR = LEGENDA_BASE["cor"]
LEGENDA_CONTORNO_COR = LEGENDA_BASE["contorno_cor"]
LEGENDA_BORDA_ESTILO = LEGENDA_BASE["borda_estilo"]
LEGENDA_CONTORNO = LEGENDA_BASE["contorno"]
LEGENDA_SOMBRA = LEGENDA_BASE["sombra"]
LEGENDA_MARGEM_X = LEGENDA_BASE["margem_x"]
LEGENDA_MARGEM_Y = LEGENDA_BASE["margem_y"]
LEGENDA_MAX_CHARS = LEGENDA_BASE["max_chars"]
LEGENDA_MAX_LINHAS = LEGENDA_BASE["max_linhas"]
LEGENDA_CAIXA_ALTA = LEGENDA_BASE["caixa_alta"]
LEGENDA_GAP = LEGENDA_BASE["gap"]
LEGENDA_DUR_MAX = LEGENDA_BASE["dur_max"]
LEGENDA_ANTES = LEGENDA_BASE["antes"]
LEGENDA_DEPOIS = LEGENDA_BASE["depois"]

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
