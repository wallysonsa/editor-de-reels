"""Estilo do vídeo: o que os botões Produto / Evento / Dinâmico até 45 s significam.

A escolha vira um dicionário de parâmetros que o corte, os cards e os sons usam.
Fica salvo em `trabalhos/<nome>/estilo.json`, então reabrir um trabalho traz o
mesmo ritmo de antes.
"""
from __future__ import annotations

from pathlib import Path

from . import config, media

ARQ = "estilo.json"
OPCOES = [
    ("produto", "Produto", "cortes limpos e motion graphics no padrão aprovado"),
    ("evento", "Evento", "recap de evento (ainda pelo agente da pasta vigiada)"),
    ("dinamico", "Dinâmico até 45 s", "ritmo rápido, no máximo 45 segundos"),
]


def resolver(selecao) -> dict:
    """Combinação marcada -> parâmetros efetivos. Dinâmico soma com Produto ou Evento."""
    sel = [s for s, _, _ in OPCOES if s in set(selecao or [])]
    base = dict(config.ESTILOS["dinamico" if "dinamico" in sel else "padrao"])
    base["id"] = "dinamico" if "dinamico" in sel else "padrao"
    base["tipo"] = "evento" if "evento" in sel else "produto"
    base["selecao"] = sel or ["produto"]
    return base


def padrao(tipo_detectado: str = "produto") -> dict:
    """Pré-seleção quando o usuário ainda não escolheu: o tipo que o programa detectou."""
    return resolver([tipo_detectado if tipo_detectado in ("produto", "evento") else "produto"])


def descricao(est: dict) -> str:
    nomes = [n for s, n, _ in OPCOES if s in est.get("selecao", [])]
    txt = " + ".join(nomes) or est["nome"]
    if est.get("dur_max"):
        txt += f" · corte até {est['dur_max']:.0f} s"
    return txt


def load(job_dir: Path) -> dict | None:
    p = Path(job_dir) / ARQ
    if not p.exists():
        return None
    try:
        return resolver(media.load_json(p).get("selecao"))
    except Exception:
        return None


def save(job_dir: Path, est: dict):
    media.save_json({"selecao": est.get("selecao", ["produto"]), "id": est.get("id"),
                     "tipo": est.get("tipo"), "dur_max": est.get("dur_max")},
                    Path(job_dir) / ARQ)
