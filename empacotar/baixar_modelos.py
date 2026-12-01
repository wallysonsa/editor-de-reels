"""Baixa os modelos do Whisper para dentro do pacote (roda uma vez, na maquina de build)."""
import sys
from pathlib import Path

from huggingface_hub import snapshot_download

DESTINO = Path(__file__).resolve().parent / "vendor" / "modelos"
# So o medium: e o unico que o programa usa (WHISPER_MODEL e WHISPER_MODEL_CHECK).
MODELOS = {"medium": "Systran/faster-whisper-medium"}

for nome, repo in MODELOS.items():
    alvo = DESTINO / nome
    print(f"baixando {repo} -> {alvo}", flush=True)
    snapshot_download(repo_id=repo, local_dir=str(alvo),
                      allow_patterns=["*.bin", "*.json", "*.txt", "*.model"])
    print(f"ok {nome}", flush=True)
print("TODOS OS MODELOS OK")
