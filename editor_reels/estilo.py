"""Estilo do vídeo: o que os botões Legendas / Evento e o seletor de duração significam.

A escolha vira um dicionário de parâmetros que o corte, a legenda, os cards e os
sons usam. Fica salvo em `trabalhos/<nome>/estilo.json`, então reabrir um trabalho
traz o mesmo ritmo — e a mesma *semente*, que é o que faz o motion graphic sair
igual ao re-renderizar e diferente de um vídeo para o outro.
"""
from __future__ import annotations

import random
from pathlib import Path

from . import config, media

ARQ = "estilo.json"
OPCOES = [
    ("legendas", "Legendas / cortes dinâmicos",
     "Cortes rápidos, legenda animada com a palavra forte em destaque e motion graphics variados."),
    ("evento", "Evento (recap)",
     "Compilado de um evento em ordem cronológica: respira mais, legenda discreta, cards curtos."),
]
# estilo.json de versões anteriores: "produto" era este estilo e "dinamico" era o
# limite de 45 s, que agora é o seletor de duração.
ALIAS = {"produto": "legendas"}
DUR_ALIAS = {"dinamico": 45.0}


def _semente() -> int:
    return random.randrange(1, 10**9)


def resolver(selecao=None, dur_max: float | None = None, semente: int | None = None,
             legenda: str | None = None) -> dict:
    """Combinação escolhida -> parâmetros efetivos.

    `dur_max` é o limite de tempo (None = sem limite) e, por si só, aperta o
    ritmo: até 45 s usa o ritmo apertado, até 90 s o médio.
    """
    sel = [ALIAS.get(s, s) for s in (selecao or [])]
    eid = "evento" if "evento" in sel else "legendas"
    base = dict(config.ESTILOS[eid])
    ritmo = config.ritmo_de(dur_max)
    base.update(config.RITMOS.get(ritmo, {}))
    base["id"] = eid
    base["tipo"] = "evento" if eid == "evento" else "produto"
    base["selecao"] = [eid]
    base["dur_max"] = float(dur_max) if dur_max else None
    base["ritmo"] = ritmo
    base["semente"] = int(semente) if semente else _semente()
    base["legenda"] = legenda if legenda in config.LEGENDA_PRESETS else base["legenda"]
    return base


def padrao(tipo_detectado: str = "produto") -> dict:
    """Pré-seleção quando o usuário ainda não escolheu: o tipo que o programa detectou."""
    sel = ["evento"] if tipo_detectado == "evento" else ["legendas"]
    return resolver(sel, dur_max=config.DURACAO_PADRAO)


def variar(est: dict) -> dict:
    """Mesmo estilo, outra semente: as animações dos cards e o ritmo do B-roll mudam."""
    return resolver(est.get("selecao"), est.get("dur_max"), _semente(), est.get("legenda"))


def nome_duracao(dur_max: float | None) -> str:
    for v, rot in config.DURACOES:
        if (v or None) == (dur_max or None):
            return rot
    return f"Até {dur_max:.0f} s"


def descricao(est: dict) -> str:
    nome = next((n for s, n, _ in OPCOES if s in est.get("selecao", [])), est["nome"])
    txt = nome + " · " + nome_duracao(est.get("dur_max")).lower()
    preset = config.LEGENDA_PRESETS.get(est.get("legenda"), {}).get("nome")
    if preset:
        txt += " · legenda " + preset.lower()
    return txt


def load(job_dir: Path) -> dict | None:
    p = Path(job_dir) / ARQ
    if not p.exists():
        return None
    try:
        d = media.load_json(p)
    except Exception:
        return None
    sel = d.get("selecao") or []
    dur = d.get("dur_max")
    if dur is None:
        # trabalho salvo antes do seletor de duração: "dinamico" era o limite de 45 s
        for s in sel:
            if s in DUR_ALIAS:
                dur = DUR_ALIAS[s]
    return resolver(sel, dur, d.get("semente"), d.get("legenda"))


def save(job_dir: Path, est: dict):
    media.save_json({"selecao": est.get("selecao", ["legendas"]), "id": est.get("id"),
                     "tipo": est.get("tipo"), "dur_max": est.get("dur_max"),
                     "semente": est.get("semente"), "legenda": est.get("legenda")},
                    Path(job_dir) / ARQ)
