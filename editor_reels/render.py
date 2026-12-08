"""Render local: motion graphics (Chrome headless) + corte/enquadramento/mixagem (ffmpeg)."""
from __future__ import annotations

import shutil
from pathlib import Path

from . import captions, config, media

W, H, FPS = config.OUT_W, config.OUT_H, config.FPS


# ------------------------------------------------------------------ overlay PNG
def render_overlay(cards: list[dict], paleta: dict, total: float, out_dir: Path,
                   progress=lambda m, p: None, est: dict | None = None) -> list[tuple[float, float, Path]]:
    """Renderiza só as janelas de tempo com card. Devolve [(t0, t1, pasta de frames)]."""
    if not cards:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright

    windows, cur = [], None
    for c in sorted(cards, key=lambda c: c["t0"]):
        if cur and c["t0"] <= cur[1] + 0.2:
            cur[1] = max(cur[1], c["t1"])
        else:
            cur = [c["t0"], c["t1"]]
            windows.append(cur)
    total_frames = sum(int((b - a) * FPS) + 1 for a, b in windows)
    done = 0
    res = []
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=config.CHROME, args=["--no-sandbox", "--force-device-scale-factor=1",
                                                                    "--disable-lcd-text", "--font-render-hinting=none"])
        pg = br.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        pg.goto((config.ASSETS_DIR / "motion.html").as_uri())
        pg.evaluate("d => build(d)", {"cards": cards, "paleta": paleta, "estilo": est or {}})
        pg.wait_for_timeout(300)
        for wi, (a, b) in enumerate(windows):
            d = out_dir / f"w{wi}"
            if d.exists():
                shutil.rmtree(d)
            d.mkdir()
            n = int(round((b - a) * FPS)) + 1
            for i in range(n):
                t = a + i / FPS
                pg.evaluate("t => render(t)", t)
                pg.screenshot(path=str(d / f"{i:05d}.png"), omit_background=True)
                done += 1
                if done % 20 == 0:
                    progress(f"Motion graphics {done}/{total_frames}", 0.45 + 0.25 * done / max(1, total_frames))
            res.append((a, b, d))
        br.close()
    return res


# ------------------------------------------------------------------ vídeo base
def _speech_filters(it: dict, idx: int) -> tuple[list[str], list[str], int]:
    """Filtros para um take em câmera: corta trechos, recorta e escala."""
    v, a = [], []
    for k, (s, e) in enumerate(it["intervals"]):
        cw, ch, x, y = it["boxes"][k]
        v.append(f"[{idx}:v]trim={s}:{e},setpts=PTS-STARTPTS,crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,"
                 f"fps={FPS},setsar=1[v{idx}_{k}]")
        d = e - s
        a.append(f"[{idx}:a]atrim={s}:{e},asetpts=PTS-STARTPTS,"
                 f"afade=t=in:st=0:d={config.AUDIO_FADE},afade=t=out:st={max(0, d - config.AUDIO_FADE):.4f}:d={config.AUDIO_FADE}[a{idx}_{k}]")
    return v, a, len(it["intervals"])


def build_base(tl: dict, out: Path, progress=lambda m, p: None) -> Path:
    """Concatena todos os segmentos (vídeo + áudio) em um único arquivo."""
    inputs, filters, vlabels, alabels = [], [], [], []
    idx = 0
    for it in tl["items"]:
        if it["kind"] == "fala":
            inputs += ["-i", it["path"]]
            v, a, n = _speech_filters(it, idx)
            filters += v + a
            vlabels += [f"[v{idx}_{k}]" for k in range(n)]
            alabels += [f"[a{idx}_{k}]" for k in range(n)]
            idx += 1
        else:
            # áudio da narração (com os cortes) + vídeo dos apoios com push-in
            ai = idx
            inputs += ["-i", it["path"]]
            idx += 1
            parts = []
            for k, (s, e) in enumerate(it["intervals"]):
                d = e - s
                parts.append(f"[{ai}:a]atrim={s}:{e},asetpts=PTS-STARTPTS,"
                             f"afade=t=in:st=0:d={config.AUDIO_FADE},afade=t=out:st={max(0, d - config.AUDIO_FADE):.4f}:d={config.AUDIO_FADE}[na{ai}_{k}]")
            filters += parts
            alabels += [f"[na{ai}_{k}]" for k in range(len(it["intervals"]))]
            for j, pc in enumerate(it["apoios"]):
                inputs += ["-i", pc["path"]]
                bi = idx
                idx += 1
                info = media.probe(Path(pc["path"]))
                cw, ch, x, y = _center_box(info["width"], info["height"])
                frames = max(2, int(round(pc["dur"] * FPS)))
                filters.append(
                    f"[{bi}:v]trim={pc['start']}:{pc['start'] + pc['dur'] + 0.2},setpts=PTS-STARTPTS,"
                    f"crop={cw}:{ch}:{x}:{y},scale={W * 2}:{H * 2}:flags=lanczos,"
                    f"zoompan=z='1+0.07*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
                    f"trim=end_frame={frames},setpts=PTS-STARTPTS,setsar=1[bv{bi}]")
                vlabels.append(f"[bv{bi}]")
    n = len(vlabels)
    if not n or not alabels:
        # Rede de segurança: o concat do ffmpeg exige n >= 1, e com n=0 ele falha com
        # "Result too large", que não ajuda ninguém. Quem chama já devia ter barrado.
        raise RuntimeError("Não há nenhum trecho para montar o vídeo. "
                           "Marque ao menos uma frase na aba Sequência.")
    filters.append("".join(vlabels) + f"concat=n={n}:v=1:a=0[vc]")
    filters.append("".join(alabels) + f"concat=n={len(alabels)}:v=0:a=1[ac]")
    filters.append(f"[vc]{config.COLOR_FILTER}[vout]")
    filters.append(f"[ac]{config.LOUDNORM}[aout]")
    progress("Renderizando cortes", 0.72)
    media.run([config.FFMPEG, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filters),
               "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-preset", "medium", "-crf", "16",
               "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", str(out)])
    return out


def _center_box(sw: int, sh: int) -> tuple[int, int, int, int]:
    if sw / sh > 9 / 16:
        ch, cw = sh, sh * 9 / 16
    else:
        cw, ch = sw, sw * 16 / 9
    ev = lambda v: int(v) // 2 * 2
    return ev(cw), ev(ch), ev((sw - cw) / 2), ev((sh - ch) / 2)


def compose(base: Path, overlays: list[tuple[float, float, Path]], out: Path,
            progress=lambda m, p: None, ass: Path | None = None, sfx: Path | None = None) -> Path:
    """Junta o vídeo base + motion graphics + legenda queimada + efeitos sonoros."""
    if not overlays and not ass and not sfx:
        shutil.copy(base, out)
        return out
    inputs, filt, last = ["-i", str(base)], [], "[0:v]"
    for i, (a, _b, d) in enumerate(overlays, start=1):
        inputs += ["-framerate", str(FPS), "-start_number", "0", "-i", str(d / "%05d.png")]
        lbl = f"[o{i}]"
        filt.append(f"[{i}:v]setpts=PTS-STARTPTS+{a:.4f}/TB[ov{i}];{last}[ov{i}]overlay=0:0:eof_action=pass{lbl}")
        last = lbl
    cwd = None
    if ass:
        # o ffmpeg roda na pasta do .ass: nome curto no filtro, sem escapar o caminho do trabalho
        cwd = str(ass.parent)
        filt.append(f"{last}{captions.filtro(ass.name)}[sub]")
        last = "[sub]"
    if last == "[0:v]":
        filt.append("[0:v]null[v]")
        last = "[v]"
    # áudio: voz + efeitos. Os efeitos abaixam sozinhos quando a voz entra (sidechain)
    # e o loudnorm final volta a cravar os -14 LUFS depois da mistura.
    amap = "0:a"
    if sfx:
        inputs += ["-i", str(sfx)]
        si = _n_inputs(inputs) - 1          # índice da entrada da trilha
        d = config.SOM_DUCK
        filt.append(f"[0:a]asplit=2[voz][lado]")
        filt.append(f"[{si}:a][lado]sidechaincompress=threshold={d['threshold']}:ratio={d['ratio']}:"
                    f"attack={d['attack']}:release={d['release']}[efx]")
        filt.append("[voz][efx]amix=inputs=2:normalize=0:duration=first:dropout_transition=0[mix]")
        filt.append(f"[mix]{config.LOUDNORM}[aout]")
        amap = "[aout]"
    progress("Aplicando motion graphics, legenda e efeitos", 0.86)
    media.run([config.FFMPEG, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt),
               "-map", last, "-map", amap, "-c:v", "libx264", "-preset", "medium", "-crf", "18",
               "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
               "-movflags", "+faststart", str(out)], cwd=cwd)
    return out


def _n_inputs(inputs: list[str]) -> int:
    """Quantos -i já entraram na linha de comando."""
    return sum(1 for x in inputs if x == "-i")
