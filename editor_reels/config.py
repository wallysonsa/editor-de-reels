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
# Grade documentário: contraste quase neutro, sombra levantada, frio no claro e
# quente na sombra, vinheta discreta. Menos saturada que a de produto de propósito.
COLOR_FILTER_DOC = ("eq=contrast=1.03:saturation=1.02:gamma=1.03,"
                    "curves=all='0/0.035 0.25/0.26 0.75/0.77 1/0.985',"
                    "colorbalance=rs=-0.015:bs=0.025:rm=0.015:bm=-0.015,"
                    "vignette=PI/5,unsharp=5:5:0.25")
LOUDNORM = "loudnorm=I=-14:TP=-1.5:LRA=11"
# O loudnorm de uma passada trabalha com buffer e engole os últimos segundos de
# áudio — mata a fala de fecho. Onde o fecho é falado (documentário), o programa
# mede antes e aplica ganho fixo + limitador, que não têm buffer.
LOUDNORM_ALVO = -14.0
# Compilado sem fala: o som é o ambiente do dia, não uma narração. Empurrar ruído de
# rua para -14 LUFS só levanta chiado e briga com a música que entra depois no CapCut.
LOUDNORM_ALVO_AMBIENTE = -18.0
GANHO_MAX_AMBIENTE = 8.0
LIMITADOR = "alimiter=limit=0.84:attack=5:release=50:level=disabled"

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
    # Medido nos Reels de referência que o usuário subiu (três verticais, 137 s somados,
    # 41 planos). O que dava para medir naquele material, e deu:
    #
    #   plano          mediana 2,34 s · p25 1,54 s · p75 3,60 s  (o programa fazia 3 a 4 s)
    #   silêncio       0,7 s em 137 s de vídeo, o maior com 0,41 s — ou seja, pausa
    #                  nenhuma sobrevive ao corte
    #   zoom           em quase todo plano, com o sentido ALTERNANDO (7 push / 8 pull
    #                  num deles, 4 / 7 noutro), ~8 a 11% ao longo do plano
    #
    # Não dava para medir ali: a cadência da legenda e a posição dela — os vídeos têm
    # marca d'água do TikTok e um é gravação de tela. Esses dois saem do preset de
    # legenda, que se vê na prévia.
    #
    # É um RITMO, não um acabamento: combina com Produto ou com Evento, e não crava
    # duração — quem corta assim já entrega curto, e cortar fala no meio para caber
    # num tempo é o que não se faz.
    "cortado": {
        "nome": "Corte rápido",
        "gap_cut": 0.10,
        "gap_keep_before": 0.03,
        "gap_keep_after": 0.04,
        "min_zoom_switch": 0.5,
        "broll_cada": (1.6, 2.6),
        "zoom_fala": 1.10,
        "preset_legenda": None,
        "card_in": 0.18,
        "card_out": 0.14,
        "dur_max": None,
    },
}
DUR_FOLGA = 1.0       # a duração final fica pelo menos isso abaixo do limite

# ------------------------------------------------------------------ tipo do vídeo
# O botão Produto/Evento decide o ACABAMENTO; o ritmo acima decide a CADÊNCIA.
# Os valores daqui entram por cima do ritmo (menos o limite de duração).
#
# "evento" é o acabamento de documentário: cobertura de evento, ação social,
# institucional, bastidor. A história do dia é a protagonista, não o produto —
# o acabamento é do formato, não de um cliente. Por isso tudo aqui é mais contido
# que no estilo de produto — pausa maior antes de cortar (a fala respira), apoio
# mais longo, cartela discreta no canto em vez de pílula, sem efeito sonoro.
EVENTO = {
    "doc": True,                     # acabamento documentário
    "gap_cut": 0.40,                 # só corta pausa acima de 0,40 s
    "gap_keep_before": 0.075,        # e deixa 0,15 s no lugar dela
    "gap_keep_after": 0.075,
    "pre_roll": 0.04,
    "post_roll": 0.12,
    "audio_fade": 0.018,             # 18 ms em cada emenda
    "min_zoom_switch": 1.6,          # troca de enquadramento bem mais rara
    "broll_cada": (3.0, 4.0),        # peças de apoio na narração
    "cor": COLOR_FILTER_DOC,
    "card_in": 0.52,
    "card_out": 0.38,
    "som": False,                    # sem whoosh/tick: o usuário põe música no CapCut
    "loudnorm_estatico": True,       # mede e aplica ganho fixo (preserva o fecho)
    "vinheta": True,                 # fecha com a logo da marca
    # B-roll por cima da fala: peças longas, e a pessoa fica na tela no começo
    "broll_cut_dur": (2.3, 3.5),
    "broll_cut_inicio": 3.5,
    "broll_cut_fim": 1.5,
    "broll_cut_min_take": 8.0,
    "lento": 0.82,                   # câmera lenta nos apoios marcados como emotivos
    # cartelas: no máximo 5 em 100 s, no canto superior esquerdo
    "cartela": {"x": 92, "y": 200, "min_gap": 18.0, "por_100s": 5},
    "legenda": {
        "tam": 58,
        "margem_y": 445,             # topo do bloco em ~1330, fora dos botões do Instagram
        "margem_x": 90,
        "contorno": 7,
        "sombra": 0,
        "max_chars": 22,
        "max_palavras": 5,
        "gap": 0.40,
        "depois": 0.28,
        "dur_max": 3.6,
    },
}

# ------------------------------------------------------------------ sem áudio
# Terceiro botão: o mesmo acabamento do Evento, mas sem trilha e sem legenda, com
# cadência de Reels — clipes curtos, zoom alternado e transição entre eles. É para
# material que não tem fala nenhuma (ou cuja fala não interessa): a trilha entra
# depois, no CapCut, e o corte já está no ritmo dela.
# Medido no vídeo de referência aprovado pelo usuário (reels de loja, 57,6 s): 20 clipes,
# cortes SECOS -- cada emenda é um pico de cena de um quadro só; um dissolve de 0,30 s
# deixaria um borrão de nove quadros, e não há nenhum. Durações de 2,0 a 3,2 s, a maioria
# em 3,0. O corte seco também tira do caminho a cadeia de xfade, onde uma peça curta
# truncava o vídeo inteiro.
CLIPE_DUR = (2.0, 3.2)      # duração de cada clipe na montagem rápida
CLIPE_ABERTURA = 2.8        # o primeiro respira um pouco mais (situa a cena)
CLIPE_FECHO = 3.0           # e o último também
ZOOM_MUDO = 0.12            # push-in / pull-out de 12% em cada clipe
TRANSICAO = 0.0             # corte seco, como na referência (0,30 = dissolve)
TRANSICOES = ("fade", "smoothleft", "fade", "smoothup", "fade", "smoothright", "fade", "circleopen")

MUDO = {
    **EVENTO,
    "mudo": True,            # sempre compilado: nem olha para a transcrição
    "sem_audio": True,       # entrega sem trilha nenhuma
    "legenda": {},           # e sem legenda queimada
    "clipe_dur": CLIPE_DUR,
    "clipe_abertura": CLIPE_ABERTURA,
    "clipe_fecho": CLIPE_FECHO,
    "zoom": ZOOM_MUDO,
    "transicao": TRANSICAO,
    "transicoes": TRANSICOES,
    "lento": 0.75,           # câmera lenta mais marcada no clipe que o plano destaca
    "loudnorm_estatico": False,   # não há o que medir
    "vinheta": False,        # sem o fecho da logo: aqui se entrega o corte, e só
    "cartela": {},           # e sem cartela nenhuma (ver plan_mudo)
}

TIPOS = {
    "produto": {},                       # o padrão já está nos ritmos acima
    "evento": EVENTO,
    "mudo": MUDO,
}

# Palavras com que uma linha de legenda não pode terminar (o leitor fica pendurado).
LEGENDA_NAO_TERMINA = {
    "de", "da", "do", "das", "dos", "a", "o", "as", "os", "e", "em", "no", "na",
    "nos", "nas", "um", "uma", "uns", "umas", "com", "para", "pra", "por", "que",
    "se", "ao", "aos", "à", "às", "pelo", "pela", "num", "numa", "sem", "sob",
    "sobre", "como", "mas", "ou", "the", "of",
}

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

# ------------------------------------------------------------------ fonte do vídeo
# O estilo do vídeo (ESTILOS/TIPOS) manda no RITMO e no tamanho da legenda; o preset
# manda só na FAMÍLIA, e são coisas independentes: dá para pôr Poppins num vídeo de
# evento sem que ele deixe de ser documentário.
#
# Os números de "dinamica" saíram da medição de vídeos de referência (TikTok, 576p):
# palavra destacada 1,6x a 1,9x maior que as vizinhas, caixa baixa, contorno fino,
# bloco no meio da tela e não no rodapé, 3 a 4 palavras por bloco. Posição e cadência
# não deram para medir com confiança naquele material -- foram ajustadas na prévia,
# que é para isso que ela existe.
#
# "cor_destaque": None significa "use a cor da marca deste vídeo" (paleta.primaria).
# É o que faz o mesmo preset não entregar dois vídeos iguais para clientes diferentes.
# A APARÊNCIA da legenda é a FONTE, e só ela: três famílias, e nada mais.
#
# Antes eram quatro presets que mudavam tamanho, cor, posição e destaque ao mesmo
# tempo. Isso disputava com o acabamento (que já decide tamanho e posição) e com a
# paleta (que já decide cor), e ainda pedia que quem usa escolhesse uma coisa que
# não sabe nomear. Fonte, sim: a pessoa olha e reconhece.
#
# `escala` existe porque corpo igual não é tamanho igual: medida a altura da
# maiúscula a 72px, Montserrat dá 32px, Poppins 28 e Inter 37. Sem corrigir, trocar
# de fonte encolhia ou inchava a legenda sem ninguém ter pedido.
# O que cada preset traz é a família e o arquivo. `bold` existe porque o estático do
# Inter que vai junto já é peso 700 e se declara "Regular": pedir negrito por cima
# faz o libass engordar na marra uma fonte que já é grossa, e a letra borra.
PRESETS_LEGENDA = {
    "montserrat": {
        "nome": "Montserrat",
        "descricao": "geométrica e firme, com bastante presença. A de sempre.",
        "familia": "Montserrat",
        "ttf": "Montserrat-Bold.ttf",
        "web": "Montserrat",
    },
    "poppins": {
        "nome": "Poppins",
        "descricao": "redonda e aberta, de ar mais amigável.",
        "familia": "Poppins",
        "escala": 1.14,
        "ttf": "Poppins-Bold.ttf",
        "web": "Poppins",
    },
    "inter": {
        "nome": "Inter",
        "descricao": "seca e neutra, desenhada para ler em tela pequena.",
        "familia": "Inter",
        "escala": 0.87,
        "ttf": "Inter-Bold.ttf",
        "web": "Inter",
        "bold": False,
    },
}
PRESET_LEGENDA_PADRAO = "montserrat"

# Frase de exemplo da prévia, quando o trabalho ainda não tem legenda nenhuma.
PREVIA_FRASE = "esse é o resultado que você procura"

# ------------------------------------------------------------------ cores dos cards
# Temas prontos do seletor de cores (aba Cards). O primeiro valor é a cor
# principal (pílulas, títulos em destaque, selos), o segundo fecha o gradiente.
# Cor de recurso quando não dá para tirar nenhuma dos clipes: grafite neutro, que
# funciona atrás de uma logo branca sem fingir ser a cor de uma marca qualquer.
PALETA_NEUTRA = ("#2A3340", "#161C24")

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

# ------------------------------------------------------------------ render
# O vídeo base era montado num grafo só do ffmpeg, com um decodificador por take vivo
# ao mesmo tempo. Medido com 24 takes 4K (o tamanho de um evento de 100 s): pico de
# 10,5 GB de RAM. Num computador de 8 ou 16 GB isso vai para a swap e o render parece
# ter travado — era a causa de "não conclui". Montando em lotes, o pico fica do
# tamanho do lote: os mesmos 24 takes em lotes de 6 deram 1,2 GB e ainda terminaram
# 1,5x mais rápido. A contagem de frames sai idêntica à do grafo único.
# Medido com 8 takes 4K + 4 apoios, variando o tamanho do lote (tempo · pico):
#   lote 2: 69 s · 1,6 GB    lote 4: 61 s · 2,9 GB
#   lote 3: 63 s · 1,8 GB    lote 6: 62 s · 3,6 GB
# O 3 é o ponto: quase o tempo do 4 com 40% menos memória. Abaixo dele fica mais
# lento (mais passadas de encode) sem economizar quase nada, porque o piso é um
# decodificador 4K mais o x264.
RENDER_LOTE = 3            # peças de vídeo por chamada do ffmpeg
RENDER_LOTE_XFADE = 4      # os clipes do estilo mudo já são 1080p: 0,7 GB com 4
# O base.mp4 é intermediário: o compose o reencoda logo depois. Gastar "medium" nele
# é jogar metade do tempo fora — medido em 30 s por minuto de vídeo de 1080x1920,
# contra 15 s no "veryfast". O crf é o mesmo de antes de propósito: assim o arquivo
# não fica maior que o de hoje (medido: 72 MB no veryfast contra 80 MB no medium, no
# mesmo crf), e a perda de geração até o encode final continua invisível.
PRESET_BASE, CRF_BASE = "veryfast", 16
PRESET_FINAL, CRF_FINAL = "medium", 18
