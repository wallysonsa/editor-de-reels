"""Efeitos sonoros gerados por código (sem música, sem arquivo externo).

Sempre abaixo da narração:
- whoosh  nas trocas de take e de B-roll, em 3 desenhos que se alternam pela
  semente do trabalho (dois cortes seguidos nunca soam idênticos);
- whoosh de título: ar subindo + queda grave, na entrada dos motion graphics
  grandes (título, carimbo, selo de destaque). É o som que dá o acabamento;
- tick / impacto grave nos cards menores (chips, selos, equação);
- rise de 1,5 s antes do CTA.

Cada som cai no frame exato da animação, com fade de 20 ms nas pontas, e a trilha
respeita a densidade máxima de um som a cada 2 s.
"""
from __future__ import annotations

import wave
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import config

SR = config.SOM_SR
FR = 1.0 / config.FPS
# quem fica quando dois sons caem perto demais
PRIORIDADE = {"rise": 0, "titulo": 0, "tick": 1, "impacto": 1, "whoosh": 2}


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


def _passa_baixa(ruido: np.ndarray, corte: np.ndarray) -> np.ndarray:
    """Um polo com coeficiente variável: é o que dá o 'ar' do whoosh, sem chiado."""
    alpha = 1 - np.exp(-2 * np.pi * corte / SR)
    y = np.empty(len(ruido), dtype=np.float32)
    acc = 0.0
    for i in range(len(ruido)):
        acc += alpha[i] * (ruido[i] - acc)
        y[i] = acc
    return y


# as três curvas de filtro do whoosh de corte: abre-e-fecha, subindo e descendo
_WHOOSH_CURVAS = (
    lambda t: 300 + 5200 * np.sin(np.pi * t) ** 1.5,
    lambda t: 260 + 6000 * t ** 1.6,
    lambda t: 6200 - 5600 * t ** 1.3,
)


@lru_cache(maxsize=16)
def whoosh(dur: float = config.SOM_WHOOSH_DUR, db: float = config.SOM_WHOOSH_DB,
           variante: int = 0) -> np.ndarray:
    """Ruído passando por um filtro que abre e fecha: o ar do corte, sem chiado.

    `variante` escolhe o desenho do filtro. Três cortes seguidos soam diferentes
    entre si, o que é metade da sensação de vídeo bem acabado.
    """
    v = int(variante) % len(_WHOOSH_CURVAS)
    n = int(SR * dur)
    rng = np.random.default_rng(7 + v)
    ruido = rng.standard_normal(n).astype(np.float32)
    t = np.linspace(0, 1, n)
    y = _passa_baixa(ruido, _WHOOSH_CURVAS[v](t))
    y *= np.sin(np.pi * t) ** 2                              # envelope em sino
    return _nivel(_fade(y), db)


@lru_cache(maxsize=4)
def titulo(dur: float = config.SOM_TITULO_DUR, db: float = config.SOM_TITULO_DB) -> np.ndarray:
    """Whoosh de título: o ar sobe, e no fim cai um grave curto.

    É o som de abertura de motion graphic grande. O sopro ocupa os dois terços
    iniciais e termina exatamente onde o card assenta; a queda grave entra junto
    com o assentamento e dá o peso, sem virar batida de trilha.
    """
    n = int(SR * dur)
    t = np.linspace(0, 1, n)
    rng = np.random.default_rng(23)
    # ar subindo: ruído filtrado de 400 Hz a ~7 kHz, com corpo no fim
    ar = _passa_baixa(rng.standard_normal(n).astype(np.float32), 400 + 6600 * t ** 1.45)
    ar *= np.clip(t * 3.2, 0, 1) * (1 - t ** 3.2)
    # queda grave: senoide de 150 Hz a 48 Hz, a partir de 62% da duração
    q = np.clip((t - 0.62) / 0.38, 0, 1)
    f = 150 * np.exp(-q * 2.4) + 48
    sub = np.sin(2 * np.pi * np.cumsum(f * (q > 0)) / SR) * (q ** 0.5) * np.exp(-q * 2.2)
    # cada camada é normalizada antes de somar: o ruído filtrado tem pico muito
    # maior que a senoide, e sem isto o grave sumia debaixo do ar.
    pico = lambda x: x / (float(np.max(np.abs(x))) or 1.0)
    y = (pico(ar) * 0.80 + pico(sub.astype(np.float32)) * 0.95).astype(np.float32)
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


GERA = {"whoosh": whoosh, "tick": tick, "impacto": impacto, "rise": rise, "titulo": titulo}


def gerar(e: dict) -> np.ndarray:
    """O trecho de áudio de um evento (o whoosh de corte respeita a variante)."""
    if e["tipo"] == "whoosh":
        return whoosh(config.SOM_WHOOSH_DUR, config.SOM_WHOOSH_DB, e.get("variante", 0))
    return GERA[e["tipo"]]()


# ---------------------------------------------------------------- onde cada som entra
def snap(t: float) -> float:
    return round(round(t / FR) * FR, 4)


# que som cada tipo de card pede
SOM_DO_CARD = {"titulo": "titulo", "carimbo": "titulo", "destaque": "titulo",
               "chips": "tick", "pilula": "tick", "selos": "impacto", "equacao": "impacto"}


def eventos(tl: dict, semente: int | None = None) -> list[dict]:
    """Momentos de som, nos tempos reais do corte e dos cards."""
    semente = int(semente or (tl.get("estilo") or {}).get("semente") or 1)
    ev = []
    # trocas de take e de B-roll. A variante do whoosh anda junto com a semente,
    # então a sequência de cortes de um vídeo não soa como a do outro.
    corte = 0

    def whoosh_em(t: float, motivo: str):
        nonlocal corte
        ev.append({"t": t, "tipo": "whoosh", "motivo": motivo,
                   "variante": (semente + corte * 2 + corte // 3) % config.SOM_WHOOSH_VARIANTES})
        corte += 1

    for i, it in enumerate(tl["items"]):
        if i:
            whoosh_em(it["offset"], f"entra {it['take']}")
        acc = it["offset"]
        for pc in it.get("apoios", [])[:-1]:
            acc += pc["dur"]
            whoosh_em(acc, f"troca de B-roll ({pc['id']})")
        for c in it.get("cutaways", []) or []:
            whoosh_em(it["offset"] + c["at"], f"entra apoio {c['id']}")
    # entrada dos cards: um som por bloco, pelo peso do card
    cta = None
    for c in tl["cards"]:
        tipo = SOM_DO_CARD.get(c["tipo"])
        if c["tipo"] == "cta":
            if cta is None:
                cta = c["t0"]
            continue
        if tipo:
            ev.append({"t": c["t0"], "tipo": tipo, "motivo": f"card {c['tipo']}"})
    if cta is not None:
        ev.append({"t": max(0.0, cta - config.SOM_RISE_DUR), "tipo": "rise", "motivo": "antes do CTA"})
    for e in ev:
        e["t"] = snap(e["t"])
    return _densidade(ev)


def _densidade(ev: list[dict], minimo: float = config.SOM_MIN_INTERVALO,
               igual: float = config.SOM_MIN_IGUAL) -> list[dict]:
    """Limpa a trilha: nada de dois sons colados, nada de eco do mesmo som.

    São duas distâncias, e é a diferença entre uma trilha viva e uma muda: dois
    sons DIFERENTES podem ficar perto (um whoosh de corte logo antes de um whoosh
    de título é justamente o acabamento que se quer), mas dois do MESMO tipo
    precisam de espaço, senão a edição soa repetitiva. Em caso de empate, fica o
    som mais importante.
    """
    mantidos: list[dict] = []
    for e in sorted(ev, key=lambda e: (PRIORIDADE.get(e["tipo"], 9), e["t"])):
        if any(abs(e["t"] - m["t"]) < minimo for m in mantidos):
            continue
        if any(m["tipo"] == e["tipo"] and abs(e["t"] - m["t"]) < igual for m in mantidos):
            continue
        mantidos.append(e)
    return sorted(mantidos, key=lambda e: e["t"])


# ---------------------------------------------------------------- trilha
def trilha(ev: list[dict], total: float) -> np.ndarray:
    out = np.zeros(int(SR * (total + 1.0)) + 1, dtype=np.float32)
    for e in ev:
        som = gerar(e)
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
          semente: int | None = None) -> tuple[Path, list[dict]] | tuple[None, list]:
    """Gera a trilha de efeitos do vídeo. Devolve (arquivo, eventos)."""
    if not config.SOM_LIGADO:
        return None, []
    ev = eventos(tl, semente)
    if not ev:
        return None, []
    salvar(trilha(ev, tl["total"]), out)
    conta = {}
    for e in ev:
        conta[e["tipo"]] = conta.get(e["tipo"], 0) + 1
    log("Efeitos sonoros: " + ", ".join(f"{v} {k}" for k, v in sorted(conta.items())))
    return out, ev
