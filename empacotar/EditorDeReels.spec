# -*- mode: python ; coding: utf-8 -*-
"""Receita do executável do Editor de Reels.

Duas camadas, de propósito:

  - Este .exe carrega o Python, as bibliotecas, o ffmpeg, o Chromium e os modelos.
    É o "runtime": pesado (~3 GB) e quase nunca muda.
  - O código do editor NÃO é congelado aqui: vai como dados, em `codigo_base/`.
    O `arranque.py` carrega de lá, ou de uma versão mais nova baixada depois.
    Por isso `editor_reels` está em `excludes` — se fosse congelado, o importador do
    PyInstaller venceria o sys.path e a atualização nunca pegaria.

Como `editor_reels` não é analisado, tudo o que ele importa precisa estar em
`hiddenimports` abaixo. Entrou biblioteca nova? Acrescente aqui e suba a versão do
runtime em empacotar/runtime.json.

    pyinstaller --noconfirm --clean empacotar/EditorDeReels.spec
"""
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs

RAIZ = Path(SPECPATH).parent          # noqa: F821  (SPECPATH vem do PyInstaller)
VENDOR = RAIZ / "empacotar" / "vendor"

# ------------------------------------------------------------------ o que o editor importa
ocultos = [
    # terceiros
    "cv2", "numpy", "faster_whisper", "ctranslate2",
    "playwright", "playwright.sync_api", "anthropic",
    # interface
    "tkinter", "tkinter.ttk", "tkinter.filedialog", "tkinter.messagebox",
    "tkinter.colorchooser", "tkinter.font",
    # biblioteca padrão que o editor_reels usa (não é vista, por causa do excludes)
    "base64", "ctypes", "ctypes.wintypes", "dataclasses", "difflib", "glob", "hashlib",
    "json", "pathlib", "queue", "re", "shutil", "subprocess", "tempfile", "textwrap",
    "threading", "time", "unicodedata", "urllib.request", "urllib.parse", "wave", "zipfile",
]

binarios = collect_dynamic_libs("ctranslate2")
dados = collect_data_files("faster_whisper")

# Os classificadores do OpenCV. O analysis.py abre o haarcascade_frontalface_default.xml
# por cv2.data.haarcascades, e o PyInstaller não segue esse caminho sozinho: sem isto a
# detecção de rosto estourava em TODO take com apresentador, dentro do .exe.
dados += [(s, d) for s, d in collect_data_files("cv2") if os.path.basename(d) == "data"]

for pacote in ("playwright", "anthropic"):
    d, b, h = collect_all(pacote)
    dados += d
    binarios += b
    ocultos += h

# ------------------------------------------------------------------ o que viaja junto
dados += [
    # o código do editor, como dados: é esta camada que a atualização troca
    (str(RAIZ / "editor_reels"), "codigo_base/editor_reels"),
    # versão do runtime, para a atualização saber se o código novo roda aqui
    (str(RAIZ / "empacotar" / "runtime.json"), "."),
    # ferramentas externas embutidas
    (str(VENDOR / "ffmpeg"), "vendor/ffmpeg"),
    (str(VENDOR / "chromium"), "vendor/chromium"),
    (str(VENDOR / "modelos"), "vendor/modelos"),
]

# Memória de fábrica (correções, vocabulário, marcas, exemplos aprovados). É material de
# clientes, então fica FORA do Git (ver .gitignore) e só entra no pacote se existir nesta
# máquina. Num clone limpo o pacote sai sem memória semeada — o programa aprende do zero,
# que é o certo para quem não é o autor.
semente = RAIZ / "dados"
if semente.is_dir():
    dados.append((str(semente), "dados_semente"))
else:
    print("AVISO: sem a pasta dados/ — o pacote sai sem memória de fábrica.")

excluidos = [
    "editor_reels",        # de propósito: vai em codigo_base, não congelado
    "matplotlib", "scipy", "pandas", "IPython", "pytest", "setuptools", "pip",
]

comum = dict(pathex=[str(RAIZ)], binaries=binarios, datas=dados, hiddenimports=ocultos,
             hookspath=[], runtime_hooks=[], excludes=excluidos, noarchive=False)

# ------------------------------------------------------------------ o programa (sem console)
a_gui = Analysis([str(RAIZ / "EditorReels.py")], **comum)      # noqa: F821
pyz_gui = PYZ(a_gui.pure)                                      # noqa: F821
exe_gui = EXE(                                                 # noqa: F821
    pyz_gui, a_gui.scripts, [],
    exclude_binaries=True,
    name="EditorDeReels",
    console=False,
    icon=None,
    disable_windowed_traceback=False,
)

# ------------------------------------------------------------------ a linha de comando
# Mesmo programa, com console: é por aqui que o MOVA Office aciona a edição
# (editar-cli.exe <pasta-de-brutos>) e que se tira um diagnóstico da instalação.
a_cli = Analysis([str(RAIZ / "editar_cli.py")], **comum)       # noqa: F821
pyz_cli = PYZ(a_cli.pure)                                      # noqa: F821
exe_cli = EXE(                                                 # noqa: F821
    pyz_cli, a_cli.scripts, [],
    exclude_binaries=True,
    name="editar-cli",
    console=True,
    icon=None,
)

coll = COLLECT(                                                # noqa: F821
    exe_gui, a_gui.binaries, a_gui.datas,
    exe_cli, a_cli.binaries, a_cli.datas,
    strip=False, upx=False, upx_exclude=[],
    name="EditorDeReels",
)
