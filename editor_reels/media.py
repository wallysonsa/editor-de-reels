"""Leitura de mídia: ffprobe, extração de áudio, frames, inventário da pasta."""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, asdict, field
from pathlib import Path

import numpy as np

from . import config

VIDEO_EXT = {".mov", ".mp4", ".m4v", ".mkv", ".avi"}
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: não abre console no Windows


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    kw.setdefault("capture_output", True)
    kw.setdefault("creationflags", NO_WINDOW)
    r = subprocess.run(cmd, **kw)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace") if isinstance(r.stderr, bytes) else r.stderr
        raise RuntimeError(f"Falhou: {' '.join(map(str, cmd[:6]))}...\n{(err or '')[-1500:]}")
    return r


def probe(path: Path) -> dict:
    r = run([config.FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    d = json.loads(r.stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    rot = 0
    if v:
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd:
                rot = int(sd["rotation"])
        rot = int(v.get("tags", {}).get("rotate", rot))
    w, h = (v["width"], v["height"]) if v else (0, 0)
    if abs(rot) % 180 == 90:
        w, h = h, w
    fr = v.get("r_frame_rate", "30/1") if v else "30/1"
    num, den = fr.split("/")
    created = d["format"].get("tags", {}).get("creation_time")
    return {
        "duration": float(d["format"]["duration"]),
        "width": w, "height": h,
        "fps": float(num) / float(den or 1),
        "has_audio": a is not None,
        "created": created,
    }


@dataclass
class Clip:
    name: str          # nome do arquivo
    path: str
    kind: str          # fala | narracao | apoio
    order: int
    duration: float
    width: int
    height: int
    fps: float
    created: str | None = None
    extra: dict = field(default_factory=dict)

    @property
    def stem(self) -> str:
        return Path(self.name).stem


def _number(name: str) -> int:
    m = re.search(r"\((\d+)\)", name) or re.search(r"(\d+)", name)
    return int(m.group(1)) if m else 9999


def classify(name: str) -> str:
    n = name.lower()
    if "apoio" in n or "b-roll" in n or "broll" in n:
        return "apoio"
    if "narra" in n:
        return "narracao"
    return "fala"


def inventory(folder: Path) -> list[Clip]:
    clips = []
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() not in VIDEO_EXT or not p.is_file():
            continue
        info = probe(p)
        clips.append(Clip(name=p.name, path=str(p), kind=classify(p.name), order=_number(p.name),
                          duration=info["duration"], width=info["width"], height=info["height"],
                          fps=info["fps"], created=info["created"]))
    clips.sort(key=lambda c: ({"fala": 0, "narracao": 0, "apoio": 1}[c.kind], c.order, c.name))
    return clips


def detect_job_type(clips: list[Clip]) -> str:
    """produto: takes nomeados (take N / apoio). evento: nomes de câmera."""
    named = sum(1 for c in clips if re.search(r"take|apoio|narra", c.name, re.I))
    return "produto" if named >= max(1, len(clips) // 2) else "evento"


def guess_type(folder: Path) -> str:
    """Palpite do tipo só pelos nomes dos arquivos (sem abrir vídeo), para pré-marcar o botão."""
    nomes = [x.name for x in Path(folder).iterdir()
             if x.is_file() and x.suffix.lower() in VIDEO_EXT]
    if not nomes:
        return "produto"
    named = sum(1 for n in nomes if re.search(r"take|apoio|narra", n, re.I))
    return "produto" if named >= max(1, len(nomes) // 2) else "evento"


def extract_audio(src: str, dst: Path, sr: int = 16000) -> Path:
    if not dst.exists():
        run([config.FFMPEG, "-y", "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", str(sr),
             "-c:a", "pcm_s16le", str(dst)])
    return dst


def load_wav(path: Path) -> tuple[np.ndarray, int]:
    import wave
    with wave.open(str(path)) as w:
        sr = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0
    return a, sr


def grab_frame(src: str, t: float, width: int = 540) -> np.ndarray:
    """Frame RGB (já rotacionado) no tempo t."""
    r = run([config.FFMPEG, "-v", "error", "-ss", f"{max(t, 0):.3f}", "-i", src, "-frames:v", "1",
             "-vf", f"scale={width}:-2", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"])
    raw = np.frombuffer(r.stdout, np.uint8)
    h = raw.size // (width * 3)
    return raw[: h * width * 3].reshape(h, width, 3)


def save_json(obj, path: Path):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=lambda o: asdict(o)), encoding="utf-8")


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))
