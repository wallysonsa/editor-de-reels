"""Leitura de mídia: ffprobe, extração de áudio, frames, inventário da pasta."""
from __future__ import annotations

import functools
import json
import re
import subprocess
from dataclasses import dataclass, asdict, field
from pathlib import Path

import numpy as np

from . import config

# O que o ffprobe abre e costuma sair de celular, câmera e tela gravada. Faltavam
# .mts/.m2ts (AVCHD das filmadoras), .webm (gravador de tela) e .3gp — arquivos que
# a pasta engolia em silêncio, deixando quem usa achando que o programa não viu.
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".mkv", ".avi", ".webm", ".mts", ".m2ts",
             ".ts", ".wmv", ".flv", ".mpg", ".mpeg", ".3gp"}
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: não abre console no Windows


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    kw.setdefault("capture_output", True)
    kw.setdefault("creationflags", NO_WINDOW)
    r = subprocess.run(cmd, **kw)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace") if isinstance(r.stderr, bytes) else r.stderr
        raise RuntimeError(f"Falhou: {' '.join(map(str, cmd[:6]))}...\n{(err or '')[-1500:]}")
    return r


def faixa(progress, a: float, b: float):
    """Um progresso que ocupa só o pedaço [a, b] do progresso de fora.

    Cada etapa diz quanto fez de 0 a 1 e não sabe onde cai no total: quem chama é que
    decide a fatia. Antes cada etapa trazia a fatia cravada dentro de si, e como a
    ordem de execução não batia com a ordem dos números, a barra andava para trás — o
    render subia a 92%, voltava a 45% nos motion graphics e subia de novo. Daí a
    previsão de término nunca se cumprir.
    """
    return lambda m, f: progress(m, a + (b - a) * max(0.0, min(1.0, f)))


def run_prog(cmd: list[str], frames: int, progress=lambda f: None, **kw) -> None:
    """Roda o ffmpeg contando os frames que ele já escreveu.

    O ffmpeg só diz onde está se pedirem: com "-progress pipe:1" ele escreve
    "frame=N" na saída padrão a cada segundo. Sem isso, as duas chamadas longas do
    render ficavam mudas por minutos — a barra parava em 72% e a previsão de término
    congelava com o último número que tinha, que é o que parecia um travamento.

    "frames" é quantos frames o comando deve escrever; "progress" recebe a fração
    feita (0 a 1). O stderr vai para arquivo porque ler dois canos ao mesmo tempo
    trava o processo quando um enche.
    """
    import tempfile
    kw.setdefault("creationflags", NO_WINDOW)
    cmd = [cmd[0], "-progress", "pipe:1", "-nostats", *cmd[1:]]
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, **kw)
        for linha in p.stdout:
            linha = linha.decode("utf-8", "replace").strip()
            if linha.startswith("frame=") and frames > 0:
                try:
                    progress(min(1.0, int(linha.split("=", 1)[1]) / frames))
                except ValueError:
                    pass
        p.wait()
        if p.returncode != 0:
            err.seek(0)
            msg = err.read().decode("utf-8", "replace")
            raise RuntimeError(f"Falhou: {' '.join(map(str, cmd[:6]))}...\n{msg[-1500:]}")


def probe(path: Path) -> dict:
    """Dados do arquivo. O resultado fica em cache: o render perguntava o mesmo
    arquivo uma vez por peça de B-roll, e cada pergunta é um processo novo."""
    p = Path(path)
    try:
        st = p.stat()
        # cópia: quem chamar não mexe no que ficou guardado para a próxima pergunta
        return dict(_probe_cache(str(p), st.st_mtime_ns, st.st_size))
    except OSError:
        return _probe(p)


@functools.lru_cache(maxsize=512)
def _probe_cache(path: str, mtime: int, size: int) -> dict:
    return _probe(Path(path))


def _probe(path: Path) -> dict:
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


APOIO_PAT = re.compile(r"apoio|b-?\s?roll|cutaway|cut-?away|detalhe|close-?\s?up|insert|sem\s*[aá]udio|mudo", re.I)
NARRA_PAT = re.compile(r"narra|voz\s?off|vo{2,}ff|locu[çc]", re.I)
SILENCIO_DB = -50.0      # abaixo disso o arquivo é tratado como sem áudio
SILENCIO_AMOSTRA = 25    # segundos analisados para decidir


def classify(name: str, has_audio: bool | None = None, silent: bool | None = None) -> str:
    """fala | narracao | apoio. Sem trilha de áudio (ou trilha muda) = apoio."""
    if has_audio is False or silent is True:
        return "apoio"
    if APOIO_PAT.search(name):
        return "apoio"
    if NARRA_PAT.search(name):
        return "narracao"
    return "fala"


def is_silent(path: Path, seconds: int = SILENCIO_AMOSTRA) -> bool:
    """Trilha de áudio praticamente muda (apoio exportado com áudio vazio)."""
    try:
        r = subprocess.run([config.FFMPEG, "-hide_banner", "-v", "info", "-t", str(seconds),
                            "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
                           capture_output=True, creationflags=NO_WINDOW)
        err = r.stderr.decode("utf-8", "replace")
        m = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?) dB", err)
        return m is not None and float(m.group(1)) < SILENCIO_DB
    except Exception:
        return False


def ignorados(folder: Path) -> list[str]:
    """Arquivos da pasta que o inventário deixou de fora, para poder avisar.

    Sem isto, um vídeo com extensão fora da lista (ou guardado numa subpasta) sumia
    sem dizer nada: o registro falava "1 arquivos" e quem pôs três não tinha como
    saber o que houve.
    """
    fora = []
    for p in sorted(folder.iterdir()):
        if p.is_dir():
            if any(f.suffix.lower() in VIDEO_EXT for f in p.rglob("*") if f.is_file()):
                fora.append(f"{p.name}\\ (subpasta: o programa só olha a pasta escolhida)")
        elif p.suffix.lower() not in VIDEO_EXT:
            fora.append(f"{p.name} (extensão {p.suffix or 'nenhuma'} não é de vídeo)")
    return fora


def inventory(folder: Path) -> list[Clip]:
    clips = []
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() not in VIDEO_EXT or not p.is_file():
            continue
        info = probe(p)
        muda = False if not info["has_audio"] else is_silent(p)
        kind = classify(p.name, info["has_audio"], muda)
        clips.append(Clip(name=p.name, path=str(p), kind=kind, order=_number(p.name),
                          duration=info["duration"], width=info["width"], height=info["height"],
                          fps=info["fps"], created=info["created"],
                          extra={"has_audio": info["has_audio"], "muda": muda}))
    clips.sort(key=lambda c: ({"fala": 0, "narracao": 0, "apoio": 1}[c.kind], c.order, c.name))
    # numera de novo: o nome do arquivo pode não ter número (ou repetir), e cada
    # take/apoio precisa de um id único (T1, T2N, A1...).
    for grupo in (("fala", "narracao"), ("apoio",)):
        n = 0
        for c in clips:
            if c.kind in grupo:
                n += 1
                c.order = n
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


def _frame_bruto(src: str, t: float, width: int) -> np.ndarray | None:
    """Um frame no tempo t, ou None quando o ffmpeg não escreveu nada."""
    try:
        r = run([config.FFMPEG, "-v", "error", "-ss", f"{max(t, 0):.3f}", "-i", src, "-frames:v", "1",
                 "-vf", f"scale={width}:-2", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"])
    except RuntimeError:
        return None
    raw = np.frombuffer(r.stdout, np.uint8)
    h = raw.size // (width * 3)
    return raw[: h * width * 3].reshape(h, width, 3) if h else None


def grab_frame(src: str, t: float, width: int = 540) -> np.ndarray:
    """Frame RGB (já rotacionado) no tempo t. Nunca devolve imagem vazia.

    Pedir um frame em cima do fim do vídeo (ou depois dele) faz o ffmpeg não
    escrever byte nenhum, e aí o array vazio estourava lá adiante no OpenCV com
    "(-215:Assertion failed) !_src.empty() in function cv::cvtColor" — um erro
    que não dizia nada a quem estava usando o programa. Acontece de verdade: a
    duração que o ffprobe lê é a do contêiner, que num .MOV costuma ser um
    pouco maior que a do vídeo, e um take de meio segundo não tem frame nenhum
    depois de 0,47 s.

    Então aqui se insiste: o tempo pedido, um pouco antes, e por fim o primeiro
    frame. Se nem assim vier imagem (arquivo quebrado, codec que o ffmpeg não
    abre), devolve um frame preto no formato do vídeo — um quadro preto na
    contact sheet diz muito mais do que o programa morrer.
    """
    vistos = []
    for tt in (max(t, 0.0), max(t - 0.35, 0.0), max(t - 1.0, 0.0), 0.0):
        if tt in vistos:
            continue
        vistos.append(tt)
        img = _frame_bruto(src, tt, width)
        if img is not None and img.size:
            return img
    try:
        info = probe(Path(src))
        alt = int(round(width * info["height"] / max(1, info["width"]))) // 2 * 2
    except Exception:
        alt = width * 16 // 9 // 2 * 2
    return np.zeros((max(2, alt), width, 3), np.uint8)


def save_json(obj, path: Path):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=lambda o: asdict(o)), encoding="utf-8")


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))
