"""Decide de qual pasta o programa carrega o código, antes de carregar qualquer coisa.

O executável é dividido em duas camadas:

  runtime  — o Python, as bibliotecas, o ffmpeg, o Chromium e os modelos. Pesa ~3 GB,
             muda só quando entra uma dependência nova. Vem dentro do .exe.
  código   — os 15 arquivos do editor (~200 KB). É o que muda toda semana. Vem no .exe
             como "codigo_base", e uma atualização baixada fica ao lado, em
             %LOCALAPPDATA%\\EditorDeReels\\codigo\\<versao>\\.

Este módulo escolhe a camada de código mais nova que serve para o runtime instalado e
a põe no sys.path. Assim uma atualização de código são ~200 KB baixados, não 3 GB.
Nada aqui importa o editor_reels: tem de rodar antes dele existir.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

RUNTIME_PADRAO = "1.0.0"


def congelado() -> bool:
    return bool(getattr(sys, "frozen", False))


def pacote_dir() -> Path:
    """A pasta de dentro do .exe (ou a do projeto, rodando do código)."""
    if congelado():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def app_dir() -> Path:
    """Onde este computador guarda o que é dele (memória, trabalhos, atualizações)."""
    if congelado():
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "EditorDeReels"
    return Path(__file__).resolve().parent


def versao_runtime() -> str:
    try:
        return json.loads((pacote_dir() / "runtime.json").read_text(encoding="utf-8"))["versao"]
    except Exception:
        return RUNTIME_PADRAO


def _partes(v: str) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split("."))
    except Exception:
        return (0,)


def camadas() -> list[tuple[str, Path]]:
    """[(versao, pasta)] de todas as camadas de código válidas, da mais nova para a mais velha."""
    out: list[tuple[str, Path]] = []
    base = app_dir() / "codigo"
    if base.is_dir():
        for d in base.iterdir():
            if (d / "editor_reels" / "__init__.py").exists():
                minimo = "0"
                try:
                    minimo = json.loads((d / "versao.json").read_text(encoding="utf-8")).get(
                        "runtime_minimo", "0")
                except Exception:
                    pass
                if _partes(minimo) <= _partes(versao_runtime()):
                    out.append((d.name, d))
    out.sort(key=lambda t: _partes(t[0]), reverse=True)
    return out


def ativar() -> tuple[str, Path]:
    """Põe a camada escolhida no sys.path. Devolve (versao, pasta)."""
    for versao, pasta in camadas():
        sys.path.insert(0, str(pasta))
        return versao, pasta

    embutida = pacote_dir() / "codigo_base" if congelado() else pacote_dir()
    sys.path.insert(0, str(embutida))
    versao = "embutida"
    try:
        # A busca é pela atribuição, não por qualquer linha que comece com CODIGO: a
        # primeira dessas é a do docstring do versao.py, que não tem aspas, e o
        # split('"')[1] estourava ali — o programa mostrava "embutida" no lugar do
        # número da versão sempre que rodava sem atualização baixada.
        import re
        texto = (embutida / "editor_reels" / "versao.py").read_text(encoding="utf-8")
        m = re.search(r'^CODIGO\s*=\s*"([^"]+)"', texto, re.M)
        if m:
            versao = m.group(1)
    except Exception:
        pass
    return versao, embutida
