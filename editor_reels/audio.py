"""Efeitos sonoros gerados por código (sem música, sem arquivo externo).

Três sons, sempre abaixo da narração:
- whoosh  nas trocas de take e de B-roll;
- tick / impacto grave na entrada de título e carimbo (um por bloco);
- rise de 1,5 s antes do CTA.

Cada som cai no frame exato da animação, com fade de 20 ms nas pontas, e a trilha
respeita a densidade máxima de um som a cada 2 s.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from . import config

SR = config.SOM_SR
FR = 1.0 / config.FPS
PRIORIDADE = {"rise": 0, "tick": 1, "impacto": 1, "whoosh": 2}


# ---------------------------------------------------------------- geradores
def _fade(x: np.ndarray, fade: float = config.SOM_FADE) -> np.ndarray:
    n = min(int(SR * fade), len(x) // 2)
    if n <= 1:
        return x
    j = np.linspace(0, 1, n)
    x[:n] *= j
    x[-n:] *= j[::-1]
    return x


def _nivel(x: np.ndarray, db: float) -> np.ndarray:
    pico = float(np.max(np.abs(x))) or 1.0
    return (x / pico) * (10 ** (db / 20.0))


def whoosh(dur: float = config.SOM_WHOOSH_DUR, db: float = config.SOM_WHOOSH_DB) -> np.ndarray:
    """Ruído passando por um filtro que abre e fecha: o ar do corte, sem chiado."""
    n = int(SR * dur)
    rng = np.random.default_rng(7)
    ruido = rng.standard_normal(n).astype(np.float32)
    t = np.linspace(0, 1, n)
    corte = 300 + 5200 * np.sin(np.pi * t) ** 1.5           # abre e fecha
    alpha = 1 - np.exp(-2 * np.pi * corte / SR)
    y = np.empty(n, dtype=np.float32)
    acc = 0.0
    for i in range(n):                                       # um polo, coeficiente variável
        acc += alpha[i] * (ruido[i] - acc)
        y[i] = acc
    y *= np.sin(np.pi * t) ** 2                              # envelope em sino
    return _nivel(_fade(y), db)


def tick(db: float = config.SOM_TICK_DB) -> np.ndarray:
    """Toque curto e claro, para a entrada de um título."""
    n = int(SR * 0.07)
    t = np.arange(n) / SR
    y = (np.sin(2 * np.pi * 1180 * t) * np.exp(-t * 60)
         + 0.35 * np.sin(2 * np.pi * 2360 * t) * np.exp(-t * 90)).astype(np.float32)
    return _nivel(_fade(y, 0.004), db)


def impacto(db: float = config.SOM_TICK_DB) -> np.ndarray:
    """Impacto grave discreto, para carimbo e selo."""
    n = int(SR * 0.16)
    t = np.arange(n) / SR
    f = 120 * np.exp(-t * 14) + 62                           # cai de 180 para 62 Hz
    y = (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 16)).astype(np.float32)
    return _nivel(_fade(y, 0.006), db)


def rise(dur: float = config.SOM_RISE_DUR, db: float = config.SOM_RISE_DB) -> np.ndarray:
    """Subida sutil antes do CTA."""
    n = int(SR * dur)
    t = np.arange(n) / SR
    f = 180 * (1 + 4.0 * (t / dur) ** 1.7)                   # 180 -> ~900 Hz
    rng = np.random.default_rng(11)
    ar = np.cumsum(rng.standard_normal(n)) / np.sqrt(n)
    y = (np.sin(2 * np.pi * np.cumsum(f) / SR) + 0.25 * ar).astype(np.float32)
    y *= (t / dur) ** 1.6                                    # entra de muito longe
    y[-int(SR * 0.08):] *= np.linspace(1, 0, int(SR * 0.08))
    return _nivel(_fade(y), db)


GERA = {"whoosh": whoosh, "tick": tick, "impacto": impacto, "rise": rise}


# ---------------------------------------------------------------- onde cada som entra
def snap(t: float) -> float:
    return round(round(t / FR) * FR, 4)


def eventos(tl: dict) -> list[dict]:
    """Momentos de som, nos tempos reais do corte e dos cards."""
    ev = []
    # trocas de take e de B-roll
    for i, it in enumerate(tl["items"]):
        if i:
            ev.append({"t": it["offset"], "tipo": "whoosh", "motivo": f"entra {it['take']}"})
        acc = it["offset"]
        for pc in it.get("apoios", [])[:-1]:
            acc += pc["dur"]
            ev.append({"t": acc, "tipo": "whoosh", "motivo": f"troca de B-roll ({pc['id']})"})
        for c in it.get("cutaways", []) or []:
            ev.append({"t": it["offset"] + c["at"], "tipo": "whoosh",
                       "motivo": f"entra apoio {c['id']}"})
    # entrada de títulos e carimbos: um por bloco
    cta = None
    for c in tl["cards"]:
        if c["tipo"] in ("titulo", "chips"):
            ev.append({"t": c["t0"], "tipo": "tick", "motivo": f"card {c['tipo']}"})
        elif c["tipo"] in ("carimbo", "destaque", "selos", "equacao"):
            ev.append({"t": c["t0"], "tipo": "impacto", "motivo": f"card {c['tipo']}"})
        elif c["tipo"] == "cta" and cta is None:
            cta = c["t0"]
    if cta is not None:
        ev.append({"t": max(0.0, cta - config.SOM_RISE_DUR), "tipo": "rise", "motivo": "antes do CTA"})
    for e in ev:
        e["t"] = snap(e["t"])
    return _densidade(ev)


def _densidade(ev: list[dict], minimo: float = config.SOM_MIN_INTERVALO) -> list[dict]:
    """No máximo um som a cada 2 s; em caso de empate, o som mais importante fica."""
    mantidos: list[dict] = []
    for e in sorted(ev, key=lambda e: (PRIORIDADE.get(e["tipo"], 9), e["t"])):
        if all(abs(e["t"] - m["t"]) >= minimo for m in mantidos):
            mantidos.append(e)
    return sorted(mantidos, key=lambda e: e["t"])


# ---------------------------------------------------------------- trilha
def trilha(ev: list[dict], total: float) -> np.ndarray:
    out = np.zeros(int(SR * (total + 1.0)) + 1, dtype=np.float32)
    for e in ev:
        som = GERA[e["tipo"]]()
        i = int(round(e["t"] * SR))
        j = min(len(out), i + len(som))
        if j > i:
            out[i:j] += som[: j - i]
    pico = float(np.max(np.abs(out)))
    if pico > 0.95:
        out *= 0.95 / pico
    return out


def salvar(x: np.ndarray, path: Path) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return path


def build(tl: dict, out: Path, log=lambda m: None,
          est: dict | None = None) -> tuple[Path, list[dict]] | tuple[None, list]:
    """Gera a trilha de efeitos do vídeo. Devolve (arquivo, eventos).

    O documentário sai sem efeito nenhum: whoosh e tick são linguagem de vídeo de
    produto, e a música o usuário põe depois no CapCut.
    """
    est = est or tl.get("estilo") or {}
    if not config.SOM_LIGADO:
        return None, []
    if est.get("som") is False:
        log("Estilo documentário: sem efeitos sonoros (ponha a música no CapCut).")
        return None, []
    ev = eventos(tl)
    if not ev:
        return None, []
    salvar(trilha(ev, tl["total"]), out)
    conta = {}
    for e in ev:
        conta[e["tipo"]] = conta.get(e["tipo"], 0) + 1
    log("Efeitos sonoros: " + ", ".join(f"{v} {k}" for k, v in sorted(conta.items())))
    return out, ev
