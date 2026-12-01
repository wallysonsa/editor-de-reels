"""Ponto de entrada do Editor de Reels."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import arranque

arranque.ativar()          # escolhe a camada de código (embutida ou atualizada)

from editor_reels.ui import main

if __name__ == "__main__":
    main()
