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
        pg.evaluate("() => fontesProntas()")      # medir com a Montserrat, não com a fonte de reserva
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
def video_segments(it: dict) -> list[dict]:
    """Pedacos de VIDEO de um take em camera, na ordem em que entram.

    Cada pedaco e {"tipo": "fala", "s", "e", "box"} ou
    {"tipo": "apoio", "path", "start"}; todos trazem "frames" (contagem exata,
    calculada pelo tempo de saida) para o video nao sair de sincronia com a voz.
    """
    cuts = sorted(it.get("cutaways") or [], key=lambda c: c["at"])
    punches = it.get("punches") or []
    segs: list[dict] = []
    acc = 0.0                                   # tempo de saida acumulado
    for k, (s, e) in enumerate(it["intervals"]):
        box = it["boxes"][k]
        n_antes = len(segs)                     # para marcar o punch no 1o pedaco
        ini, fim = acc, acc + (e - s)           # janela deste trecho na saida
        cur_out, pos = ini, s                   # onde estamos na saida / na fonte
        for c in cuts:
            c0, c1 = max(c["at"], cur_out), min(c["at"] + c["dur"], fim)
            if c1 - c0 < 0.25:
                continue
            if c0 - cur_out > 0.08:
                segs.append({"tipo": "fala", "s": pos, "e": pos + (c0 - cur_out), "box": box,
                             "out0": cur_out, "out1": c0})
            elif c0 > cur_out:
                c0 = cur_out                    # sobra minuscula: o apoio comeca antes
            pos += c0 - cur_out
            segs.append({"tipo": "apoio", "id": c["id"], "path": c["path"],
                         "start": c["start"] + (c0 - c["at"]), "out0": c0, "out1": c1})
            pos += c1 - c0
            cur_out = c1
        if fim - cur_out > 0.04:
            segs.append({"tipo": "fala", "s": pos, "e": e, "box": box, "out0": cur_out, "out1": fim})
        # o punch pertence ao corte, entao vai no primeiro pedaco de fala do trecho
        if k < len(punches) and punches[k]:
            primeiro = next((g for g in segs[n_antes:] if g["tipo"] == "fala"), None)
            if primeiro is not None:
                primeiro["punch"] = True
        acc = fim
    for sg in segs:                             # frames exatos, sem arrasto
        sg["frames"] = max(2, int(round(sg["out1"] * FPS)) - int(round(sg["out0"] * FPS)))
    return segs


def _speech_audio(it: dict, idx: int) -> list[str]:
    """Audio de um take: so os trechos escolhidos, com fade curto nas pontas."""
    a = []
    for k, (s, e) in enumerate(it["intervals"]):
        d = e - s
        a.append(f"[{idx}:a]atrim={s}:{e},asetpts=PTS-STARTPTS,"
                 f"afade=t=in:st=0:d={config.AUDIO_FADE},afade=t=out:st={max(0, d - config.AUDIO_FADE):.4f}:d={config.AUDIO_FADE}[a{idx}_{k}]")
    return a


def _broll_filter(bi: int, path: str, start: float, frames: int, label: str) -> str:
    """Apoio com push-in suave, recortado no centro e com contagem de frames exata."""
    info = media.probe(Path(path))
    cw, ch, x, y = _center_box(info["width"], info["height"])
    dur = frames / FPS
    return (f"[{bi}:v]trim={start}:{start + dur + 0.3},setpts=PTS-STARTPTS,"
            f"crop={cw}:{ch}:{x}:{y},scale={W * 2}:{H * 2}:flags=lanczos,"
            f"zoompan=z='1+0.07*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
            f"trim=end_frame={frames},setpts=PTS-STARTPTS,setsar=1[{label}]")


def _fala_filter(si: int, sg: dict, label: str) -> str:
    """Um pedaco de take em camera, com ou sem punch de zoom no corte.

    Sem punch e o de sempre: recorta, escala para 1080x1920 e trava a contagem
    de frames. Com punch, o recorte e escalado 6% maior e um zoompan parte desse
    6% ate 1,0 em quatro frames — como a janela visivel nunca passa do tamanho do
    recorte, o punch nao amplia pixel nenhum alem do que ja seria ampliado.
    """
    cw, ch, x, y = sg["box"]
    base = (f"[{si}:v]trim={sg['s']}:{sg['e'] + 0.2},setpts=PTS-STARTPTS,"
            f"crop={cw}:{ch}:{x}:{y},")
    if not sg.get("punch"):
        return (base + f"scale={W}:{H}:flags=lanczos,fps={FPS},"
                f"trim=end_frame={sg['frames']},setpts=PTS-STARTPTS,setsar=1[{label}]")
    pz, pf = config.PUNCH_Z, config.PUNCH_FRAMES
    w2, h2 = int(W * pz) // 2 * 2, int(H * pz) // 2 * 2
    # as virgulas ficam dentro das aspas simples do zoompan, entao o filtergraph
    # nao as confunde com separador de filtro
    z = f"if(lt(on,{pf}),1+{pz - 1:.4f}*pow(1-on/{pf},2),1)"
    return (base + f"scale={w2}:{h2}:flags=lanczos,fps={FPS},"
            f"trim=end_frame={sg['frames']},setpts=PTS-STARTPTS,"
            f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
            f"setsar=1[{label}]")


def build_base(tl: dict, out: Path, progress=lambda m, p: None) -> Path:
    """Concatena todos os segmentos (vídeo + áudio) em um único arquivo."""
    inputs, filters, vlabels, alabels = [], [], [], []
    idx = 0
    for it in tl["items"]:
        if it["kind"] == "fala":
            inputs += ["-i", it["path"]]
            si = idx
            idx += 1
            filters += _speech_audio(it, si)
            alabels += [f"[a{si}_{k}]" for k in range(len(it["intervals"]))]
            for n, sg in enumerate(video_segments(it)):
                lbl = f"v{si}_{n}"
                if sg["tipo"] == "fala":
                    filters.append(_fala_filter(si, sg, lbl))
                else:
                    inputs += ["-i", sg["path"]]
                    filters.append(_broll_filter(idx, sg["path"], sg["start"], sg["frames"], lbl))
                    idx += 1
                vlabels.append(f"[{lbl}]")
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
                frames = max(2, int(round(pc["dur"] * FPS)))
                filters.append(_broll_filter(bi, pc["path"], pc["start"], frames, f"bv{bi}"))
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
