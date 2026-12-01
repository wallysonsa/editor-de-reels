"""Testa a camada de atualização de ponta a ponta, no executável já gerado.

Simula uma versão nova do código instalada ao lado do .exe, confirma que o programa
passa a carregar dela, e depois confirma que, removida a camada, ele volta para a versão
embutida. É o teste que garante que a atualização de 360 KB realmente pega.

    python empacotar\\testar_atualizacao.py
    python empacotar\\testar_atualizacao.py "C:\\caminho\\para\\editar-cli.exe"
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
EXE_PADRAO = RAIZ / "empacotar" / "dist" / "EditorDeReels" / "editar-cli.exe"
CODIGO_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "EditorDeReels" / "codigo"
VERSAO_FALSA = "99.0.0"


def apagar(p: Path) -> None:
    """Mesmo que o _apagar do atualizacao.py: o Windows nega apagar o que esta ReadOnly,
    e copytree propaga esse atributo da pasta de origem."""
    if not p.exists():
        return
    for f in list(p.rglob("*")) + [p]:
        try:
            os.chmod(f, stat.S_IWRITE)
        except OSError:
            pass
    shutil.rmtree(p, ignore_errors=True)


def camada_relatada(exe: Path) -> str:
    """Lê do --diagnostico qual camada de código o programa carregou."""
    r = subprocess.run([str(exe), "--diagnostico"], capture_output=True, timeout=300)
    saida = r.stdout.decode("utf-8", "replace")
    if r.returncode != 0:
        raise RuntimeError(f"o diagnóstico falhou:\n{saida}\n{r.stderr.decode('utf-8', 'replace')}")
    m = re.search(r"camada:\s*([^)]+)\)", saida)
    if not m:
        raise RuntimeError(f"não achei a camada na saída:\n{saida}")
    return m.group(1).strip()


def montar_camada() -> Path:
    """Copia o código atual como se fosse uma versão nova baixada."""
    alvo = CODIGO_DIR / VERSAO_FALSA
    apagar(alvo)
    alvo.mkdir(parents=True)
    shutil.copytree(RAIZ / "editor_reels", alvo / "editor_reels",
                    ignore=shutil.ignore_patterns("__pycache__"))
    versao_py = alvo / "editor_reels" / "versao.py"
    versao_py.write_text(
        re.sub(r'CODIGO = "[^"]+"', f'CODIGO = "{VERSAO_FALSA}"',
               versao_py.read_text(encoding="utf-8")), encoding="utf-8")
    (alvo / "versao.json").write_text(
        json.dumps({"codigo": VERSAO_FALSA, "runtime_minimo": "1.0.0"}), encoding="utf-8")
    return alvo


def montar_camada_futura() -> Path:
    """Uma camada que exige um instalador mais novo: o programa deve IGNORAR."""
    alvo = CODIGO_DIR / "99.9.9"
    apagar(alvo)
    shutil.copytree(CODIGO_DIR / VERSAO_FALSA, alvo)
    (alvo / "versao.json").write_text(
        json.dumps({"codigo": "99.9.9", "runtime_minimo": "999.0.0"}), encoding="utf-8")
    return alvo


def main() -> int:
    exe = Path(sys.argv[1]) if len(sys.argv) > 1 else EXE_PADRAO
    if not exe.exists():
        print(f"Executável não encontrado: {exe}")
        return 2

    falhas = []

    def conferir(descricao: str, obtido: str, esperado: str):
        ok = obtido == esperado
        print(f"  {'OK    ' if ok else 'FALHOU'} {descricao}: {obtido}"
              + ("" if ok else f" (esperado: {esperado})"))
        if not ok:
            falhas.append(descricao)

    print(f"Testando a atualização em {exe}\n")
    try:
        conferir("sem camada, usa a embutida", camada_relatada(exe), "embutida")

        montar_camada()
        conferir(f"com a camada {VERSAO_FALSA}, carrega dela",
                 camada_relatada(exe), VERSAO_FALSA)

        futura = montar_camada_futura()
        conferir("camada que exige instalador novo é ignorada",
                 camada_relatada(exe), VERSAO_FALSA)
        apagar(futura)

        apagar(CODIGO_DIR / VERSAO_FALSA)
        conferir("removida a camada, volta para a embutida",
                 camada_relatada(exe), "embutida")
    finally:
        apagar(CODIGO_DIR / VERSAO_FALSA)
        apagar(CODIGO_DIR / "99.9.9")

    print()
    if falhas:
        print(f"{len(falhas)} falharam: {', '.join(falhas)}")
        return 1
    print("A atualização funciona: o programa troca de camada e volta atrás sozinho.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
