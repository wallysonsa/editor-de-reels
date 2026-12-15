"""Análise local (zero tokens): transcrição, envelope de áudio, frases, rosto, miniaturas."""
from __future__ import annotations

import re
from pathlib import Path

import cv2
import numpy as np

from . import config, media

_whisper: dict = {}


def whisper(size: str | None = None):
    size = size or config.WHISPER_MODEL
    if size not in _whisper:
        from faster_whisper import WhisperModel
        _whisper[size] = WhisperModel(config.whisper_path(size), device="cpu", compute_type="int8")
    return _whisper[size]


def transcribe(wav: Path, prompt: str | None = None, model: str | None = None) -> list[dict]:
    """Transcreve em pt-BR com o vocabulário de marcas no prompt.

    `condition_on_previous_text=False`: cada janela volta a olhar o prompt, então o
    nome da marca é reforçado do começo ao fim do take.
    """
    audio, _ = media.load_wav(wav)
    segs, _ = whisper(model).transcribe(audio, language="pt", word_timestamps=True,
                                        initial_prompt=prompt, vad_filter=False,
                                        beam_size=config.WHISPER_BEAM,
                                        condition_on_previous_text=False)
    words = []
    for s in segs:
        for w in s.words or []:
            t = w.word.strip()
            if t:
                words.append({"w": t, "s": round(w.start, 3), "e": round(w.end, 3), "p": round(w.probability, 2)})
    return words


# ---------------------------------------------------------------- envelope RMS
def rms_env(audio: np.ndarray, sr: int, win: float = 0.01) -> np.ndarray:
    n = int(sr * win)
    k = len(audio) // n
    frames = audio[: k * n].reshape(k, n)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    return 20 * np.log10(rms + 1e-9)


def threshold(env_db: np.ndarray) -> float:
    floor = np.percentile(env_db, 10)
    peak = np.percentile(env_db, 99)
    return floor + 0.35 * (peak - floor)


def refine_words(words: list[dict], env: np.ndarray, thr: float, win: float = 0.01) -> None:
    """Ajusta início/fim de cada palavra pelo envelope (Whisper erra nas bordas)."""
    loud = env > thr
    n = len(loud)
    for w in words:
        a0, a1 = int(max(0, w["s"] - 0.25) / win), int(min(n * win, w["s"] + 0.15) / win)
        idx = np.where(loud[a0:a1])[0]
        w["as"] = round((a0 + idx[0]) * win, 3) if idx.size else w["s"]
        b0, b1 = int(max(0, w["e"] - 0.15) / win), int(min(n * win, w["e"] + 0.30) / win)
        idx = np.where(loud[b0:b1])[0]
        w["ae"] = round((b0 + idx[-1] + 1) * win, 3) if idx.size else w["e"]
        if w["ae"] <= w["as"]:
            w["as"], w["ae"] = w["s"], w["e"]
    # palavras vizinhas não podem se sobrepor
    for a, b in zip(words, words[1:]):
        if a["ae"] > b["as"]:
            mid = round((max(a["e"], a["as"]) + min(b["s"], b["ae"])) / 2, 3)
            a["ae"] = max(a["as"] + 0.02, min(a["ae"], mid))
            b["as"] = min(b["ae"] - 0.02, max(b["as"], mid))


def phrases(words: list[dict], take_id: str, gap: float = 0.35) -> list[dict]:
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        end_punct = re.search(r"[.!?]$", w["w"]) is not None
        if nxt is None or end_punct or (nxt["as"] - w["ae"]) >= gap:
            out.append(cur)
            cur = []
    res = []
    for k, ws in enumerate(out, 1):
        res.append({
            "id": f"{take_id}.F{k}",
            "texto": " ".join(x["w"] for x in ws),
            "s": ws[0]["as"], "e": ws[-1]["ae"],
            "words": ws,
        })
    return res


# ---------------------------------------------------------------- rosto
_cascade = None


def face_box(src: str, duration: float) -> dict | None:
    """Mediana da posição do maior rosto em 5 frames (coordenadas normalizadas 0..1)."""
    global _cascade
    if _cascade is None:
        _cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    boxes = []
    for t in np.linspace(duration * 0.1, duration * 0.9, 5):
        img = media.grab_frame(src, float(t), 540)
        g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
        f = _cascade.detectMultiScale(g, 1.1, 5, minSize=(60, 60))
        if len(f):
            x, y, w, h = max(f, key=lambda b: b[2] * b[3])
            H, W = g.shape
            boxes.append(((x + w / 2) / W, (y + h / 2) / H, w / W, h / H))
    if not boxes:
        return None
    b = np.median(np.array(boxes), axis=0)
    return {"cx": float(b[0]), "cy": float(b[1]), "w": float(b[2]), "h": float(b[3])}


def mean_luma(src: str, duration: float) -> float:
    vals = [media.grab_frame(src, float(t), 160).mean() for t in (duration * 0.3, duration * 0.7)]
    return float(np.mean(vals))


# ---------------------------------------------------------------- contact sheet
def contact_sheet(items: list[tuple[str, str, float]], out: Path, cols: int = 4, tile_w: int = 270) -> Path:
    """items: (rótulo, arquivo, tempo). Grade com rótulo em cada miniatura."""
    tiles = []
    for label, src, t in items:
        img = media.grab_frame(src, t, tile_w)
        img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
        cv2.rectangle(img, (0, 0), (img.shape[1], 34), (0, 0, 0), -1)
        cv2.putText(img, label, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
        tiles.append(img)
    if not tiles:
        cv2.imwrite(str(out), np.zeros((tile_w * 16 // 9, tile_w, 3), np.uint8))
        return out
    th = max(t.shape[0] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, th - t.shape[0], 0, 0, cv2.BORDER_CONSTANT) for t in tiles]
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)]
    cv2.imwrite(str(out), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 82])
    return out


# ---------------------------------------------------------------- análise completa
def analyze(job_dir: Path, clips: list[media.Clip], job_name: str, progress=lambda m, p: None,
            mudo: bool = False) -> dict:
    """Transcreve e mede os takes. Com mudo=True pula a transcrição inteira.

    No estilo Sem áudio ninguém vai ler uma palavra do que foi dito: rodar o Whisper
    ali é só espera. Os takes entram sem frase, e a folha de miniaturas passa a
    mostrar TODOS os clipes, porque é por ela que o Claude escolhe a ordem.
    """
    work = job_dir / "analise"
    work.mkdir(exist_ok=True)
    cache = work / "analise.json"
    if cache.exists():
        velho = media.load_json(cache)
        # análise sem transcrição não serve para um estilo que corta pela fala (e
        # vice-versa: trocar de estilo não pode reaproveitar a análise errada)
        if bool(velho.get("mudo")) == bool(mudo):
            return velho

    from . import memory
    prompt = memory.whisper_prompt(job_name)
    takes, apoios = [], []
    spoken = [c for c in clips if c.kind in ("fala", "narracao")]
    for i, c in enumerate(spoken):
        tid = f"T{c.order}" + ("N" if c.kind == "narracao" else "")
        if mudo:
            takes.append({"id": tid, "arquivo": c.name, "path": c.path, "tipo": c.kind,
                          "dur": round(c.duration, 3), "frases": [], "rosto": None})
            continue
        progress(f"Transcrevendo {c.name}", 0.05 + 0.6 * i / max(1, len(spoken)))
        wav = media.extract_audio(c.path, work / f"{c.stem}.wav")
        words = transcribe(wav, prompt)
        memory.apply_corrections_words(words)
        audio, sr = media.load_wav(wav)
        env = rms_env(audio, sr)
        refine_words(words, env, threshold(env))
        take = {"id": tid, "arquivo": c.name, "path": c.path, "tipo": c.kind, "dur": round(c.duration, 3),
                "frases": phrases(words, tid), "rosto": None}
        if c.kind == "fala":
            take["rosto"] = face_box(c.path, c.duration)
        takes.append(take)

    for i, c in enumerate(x for x in clips if x.kind == "apoio"):
        progress(f"Analisando apoio {c.name}", 0.7 + 0.2 * i / 10)
        apoios.append({"id": f"A{c.order}", "arquivo": c.name, "path": c.path, "dur": round(c.duration, 3)})

    sheet = None
    minis = (takes + apoios) if mudo else apoios
    if minis:
        sheet = contact_sheet([(a["id"], a["path"], a["dur"] / 2) for a in minis], work / "apoios.jpg")
    res = {"takes": takes, "apoios": apoios, "apoios_sheet": str(sheet) if sheet else None,
           "mudo": bool(mudo)}
    media.save_json(res, cache)
    progress("Análise concluída", 0.95)
    return res
