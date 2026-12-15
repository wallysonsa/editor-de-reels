"""Render local: motion graphics (Chrome headless) + corte/enquadramento/mixagem (ffmpeg)."""
from __future__ import annotations

import shutil
from pathlib import Path

from . import captions, config, estilo, media, vinheta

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
def video_segments(it: dict) -> list[dict]:
    """Pedacos de VIDEO de um take em camera, na ordem em que entram.

    Cada pedaco e {"tipo": "fala", "s", "e", "box"} ou
    {"tipo": "apoio", "path", "start"}; todos trazem "frames" (contagem exata,
    calculada pelo tempo de saida) para o video nao sair de sincronia com a voz.
    """
    cuts = sorted(it.get("cutaways") or [], key=lambda c: c["at"])
    segs: list[dict] = []
    acc = 0.0                                   # tempo de saida acumulado
    for k, (s, e) in enumerate(it["intervals"]):
        box = it["boxes"][k]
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
            # com câmera lenta, cada segundo de tela consome "vel" segundos da fonte
            segs.append({"tipo": "apoio", "id": c["id"], "path": c["path"],
                         "start": c["start"] + (c0 - c["at"]) * (c.get("vel") or 1.0),
                         "out0": c0, "out1": c1,
                         **({"vel": c["vel"]} if c.get("vel") else {})})
            pos += c1 - c0
            cur_out = c1
        if fim - cur_out > 0.04:
            segs.append({"tipo": "fala", "s": pos, "e": e, "box": box, "out0": cur_out, "out1": fim})
        acc = fim
    for sg in segs:                             # frames exatos, sem arrasto
        sg["frames"] = max(2, int(round(sg["out1"] * FPS)) - int(round(sg["out0"] * FPS)))
    return segs


# Todos os pedaços de áudio saem no mesmo formato: o concat do ffmpeg recusa juntar
# um take gravado em mono com outro em estéreo, e material de celular mistura os dois.
AFORMATO = "aformat=sample_rates=48000:channel_layouts=stereo"


def _speech_audio(it: dict, idx: int, fade: float = config.AUDIO_FADE) -> list[str]:
    """Audio de um take: so os trechos escolhidos, com fade curto nas pontas."""
    a = []
    for k, (s, e) in enumerate(it["intervals"]):
        d = e - s
        a.append(f"[{idx}:a]atrim={s}:{e},asetpts=PTS-STARTPTS,"
                 f"afade=t=in:st=0:d={fade},afade=t=out:st={max(0, d - fade):.4f}:d={fade},"
                 f"{AFORMATO}[a{idx}_{k}]")
    return a


def _broll_filter(bi: int, path: str, start: float, frames: int, label: str,
                  vel: float | None = None, zoom: dict | None = None) -> str:
    """Apoio com zoom suave, recortado no centro e com contagem de frames exata.

    Com "vel" (ex.: 0.82) a peça entra em câmera lenta: o trecho lido da fonte é
    mais curto que o tempo que ela ocupa na tela, e o setpts estica os tempos.
    Com "zoom" o sentido muda: {"modo": "in"|"out", "amt": 0.12} fecha ou abre o
    enquadramento ao longo da peça — alternar os dois é o que dá ritmo ao corte mudo.
    """
    info = media.probe(Path(path))
    cw, ch, x, y = _center_box(info["width"], info["height"])
    dur = frames / FPS
    v = vel or 1.0
    pts = "PTS-STARTPTS" if not vel else f"(PTS-STARTPTS)/{v}"
    amt = float((zoom or {}).get("amt", 0.07))
    if (zoom or {}).get("modo") == "out":
        z = f"{1 + amt:.3f}-{amt:.3f}*on/{frames}"      # começa fechado e abre
    else:
        z = f"1+{amt:.3f}*on/{frames}"                  # push-in, o padrão
    return (f"[{bi}:v]trim={start}:{start + dur * v + 0.3},setpts={pts},"
            f"crop={cw}:{ch}:{x}:{y},scale={W * 2}:{H * 2}:flags=lanczos,"
            f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
            f"trim=end_frame={frames},setpts=PTS-STARTPTS,settb=AVTB,setsar=1[{label}]")


def build_base(tl: dict, out: Path, progress=lambda m, p: None, est: dict | None = None,
               log=lambda m: None) -> Path:
    """Concatena todos os segmentos (vídeo + áudio) em um único arquivo."""
    est = est or tl.get("estilo") or estilo.resolver([])
    fade = est.get("audio_fade", config.AUDIO_FADE)
    inputs, filters, afilters, vlabels, alabels = [], [], [], [], []
    vdur: list[float] = []          # tempo de cada peça (só o compilado usa)
    idx = 0
    for it in tl["items"]:
        if it["kind"] == "fala":
            inputs += ["-i", it["path"]]
            si = idx
            idx += 1
            afilters += _speech_audio(it, si, fade)
            alabels += [f"[a{si}_{k}]" for k in range(len(it["intervals"]))]
            for n, sg in enumerate(video_segments(it)):
                lbl = f"v{si}_{n}"
                if sg["tipo"] == "fala":
                    cw, ch, x, y = sg["box"]
                    filters.append(
                        f"[{si}:v]trim={sg['s']}:{sg['e'] + 0.2},setpts=PTS-STARTPTS,"
                        f"crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,fps={FPS},"
                        f"trim=end_frame={sg['frames']},setpts=PTS-STARTPTS,setsar=1[{lbl}]")
                else:
                    inputs += ["-i", sg["path"]]
                    filters.append(_broll_filter(idx, sg["path"], sg["start"], sg["frames"], lbl,
                                                 sg.get("vel")))
                    idx += 1
                vlabels.append(f"[{lbl}]")
        else:
            # áudio da narração (com os cortes) + vídeo dos apoios com push-in
            ai = idx
            inputs += ["-i", it["path"]]
            idx += 1
            if it.get("mudo"):
                # clipe sem trilha de áudio (celular no mudo, export sem som): entra em
                # silêncio, para o compilado não perder a imagem por causa disso
                d = sum(e - s for s, e in it["intervals"])
                afilters.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{d:.4f},"
                                f"asetpts=PTS-STARTPTS,{AFORMATO}[na{ai}_0]")
                alabels.append(f"[na{ai}_0]")
            else:
                parts = []
                for k, (s, e) in enumerate(it["intervals"]):
                    d = e - s
                    parts.append(f"[{ai}:a]atrim={s}:{e},asetpts=PTS-STARTPTS,"
                                 f"afade=t=in:st=0:d={fade},afade=t=out:st={max(0, d - fade):.4f}:d={fade},"
                                 f"{AFORMATO}[na{ai}_{k}]")
                afilters += parts
                alabels += [f"[na{ai}_{k}]" for k in range(len(it["intervals"]))]
            for j, pc in enumerate(it["apoios"]):
                inputs += ["-i", pc["path"]]
                bi = idx
                idx += 1
                frames = max(2, int(round(pc["dur"] * FPS)))
                filters.append(_broll_filter(bi, pc["path"], pc["start"], frames, f"bv{bi}",
                                             pc.get("vel"), pc.get("zoom")))
                vlabels.append(f"[bv{bi}]")
                vdur.append(frames / FPS)
    n = len(vlabels)
    if not n or not alabels:
        # Rede de segurança: o concat do ffmpeg exige n >= 1, e com n=0 ele falha com
        # "Result too large", que não ajuda ninguém. Quem chama já devia ter barrado.
        raise RuntimeError("Não há nenhum trecho para montar o vídeo. "
                           "Marque ao menos uma frase na aba Sequência.")
    trans = tl.get("trans") if len(vlabels) > 1 else None
    if trans and len(vdur) == len(vlabels):
        # um clipe cruza com o seguinte em vez de cortar seco: cada xfade come
        # "dur" segundos, então o offset anda sobre o que já foi montado
        d = float(trans["dur"])
        tipos = trans.get("tipos") or ["fade"]
        atual, acc = vlabels[0], vdur[0]
        for k, lbl in enumerate(vlabels[1:]):
            saida = f"[xf{k}]"
            filters.append(f"{atual}{lbl}xfade=transition={tipos[k % len(tipos)]}:"
                           f"duration={d:.3f}:offset={max(0.0, acc - d):.4f}{saida}")
            acc = acc + vdur[k + 1] - d
            atual = saida
        filters.append(f"{atual}null[vc]")
    else:
        filters.append("".join(vlabels) + f"concat=n={n}:v=1:a=0[vc]")
    afilters.append("".join(alabels) + f"concat=n={len(alabels)}:v=0:a=1[ac]")
    # imagem congelada no fim, para a vinheta entrar por dissolve e não por corte seco
    cauda = vinheta.DISSOLVE if est.get("vinheta") else 0.0
    tpad = f",tpad=stop_mode=clone:stop_duration={cauda}" if cauda else ""
    filters.append(f"[vc]{est.get('cor') or config.COLOR_FILTER}{tpad}[vout]")
    if est.get("sem_audio"):
        # entrega sem trilha: silêncio do tamanho exato do vídeo. O ffmpeg ainda
        # precisa de uma faixa de áudio para o mp4 tocar em todo lugar.
        afilters = [f"anullsrc=r=48000:cl=stereo,atrim=0:{tl['total'] + cauda:.4f},"
                    f"asetpts=PTS-STARTPTS,{AFORMATO}[aout]"]
    elif est.get("loudnorm_estatico"):
        # Mede primeiro e aplica ganho fixo: o loudnorm de uma passada tem buffer e
        # come os últimos segundos — justo onde está a fala de fecho.
        ganho = _ganho(inputs, afilters, log, ambiente=bool(tl.get("mudo")))
        corte = (f",afade=t=out:st={max(0.0, tl['total'] - 0.5):.3f}:d=0.5" if cauda else "")
        pad = f",apad=pad_dur={cauda}" if cauda else ""
        afilters.append(f"[ac]volume={ganho:.2f}dB,{config.LIMITADOR}{corte}{pad}[aout]")
    else:
        afilters.append(f"[ac]{config.LOUDNORM}[aout]")
    filters += afilters
    progress("Renderizando cortes", 0.72)
    media.run([config.FFMPEG, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filters),
               "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-preset", "medium", "-crf", "16",
               "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", str(out)])
    return out


def _ganho(inputs: list[str], afilters: list[str], log=lambda m: None,
           ambiente: bool = False) -> float:
    """Quantos dB faltam para o áudio do corte chegar ao alvo.

    Com "ambiente" (compilado sem fala) o alvo é mais baixo e o ganho tem teto: som de
    ambiente levantado demais vira chiado, e ainda vai entrar música por cima.
    """
    alvo = config.LOUDNORM_ALVO_AMBIENTE if ambiente else config.LOUDNORM_ALVO
    teto = config.GANHO_MAX_AMBIENTE if ambiente else 12.0
    import json as _json
    import re as _re
    # a medição entra no próprio filtergraph: o ffmpeg recusa -af num fluxo que já
    # vem de um filter_complex ("Simple and complex filtering cannot be used together")
    medir = afilters + ["[ac]loudnorm=print_format=json[am]"]
    cmd = [config.FFMPEG, "-v", "info", "-nostats", *inputs,
           "-filter_complex", ";".join(medir), "-map", "[am]", "-f", "null", "-"]
    r = media.run(cmd, check=False)
    txt = r.stderr.decode("utf-8", "replace")
    m = _re.findall(r"\{[^{}]*input_i[^{}]*\}", txt, _re.S)
    if not m:
        log("Não consegui medir o volume do corte; mantendo o nível de origem.")
        return 0.0
    try:
        medido = float(_json.loads(m[-1])["input_i"])
    except Exception:
        return 0.0
    ganho = max(-12.0, min(teto, alvo - medido))
    log(f"Volume medido: {medido:.1f} LUFS · ganho fixo de {ganho:+.1f} dB (alvo "
        f"{alvo:.0f} LUFS" + (", som ambiente" if ambiente else "") + ", sem loudnorm dinâmico).")
    return ganho


def _center_box(sw: int, sh: int) -> tuple[int, int, int, int]:
    if sw / sh > 9 / 16:
        ch, cw = sh, sh * 9 / 16
    else:
        cw, ch = sw, sw * 16 / 9
    ev = lambda v: int(v) // 2 * 2
    return ev(cw), ev(ch), ev((sw - cw) / 2), ev((sh - ch) / 2)


def compose(base: Path, overlays: list[tuple[float, float, Path]], out: Path,
            progress=lambda m, p: None, ass: Path | None = None, sfx: Path | None = None,
            vin: Path | None = None) -> Path:
    """Junta o vídeo base + motion graphics + legenda queimada + efeitos sonoros."""
    if not overlays and not ass and not sfx and not vin:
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
    # vinheta da logo: dissolve a partir da imagem congelada no fim do corte
    fim = None
    if vin:
        d_base = media.probe(base)["duration"]
        d_vin = media.probe(vin)["duration"]
        inputs += ["-i", str(vin)]
        vi = _n_inputs(inputs) - 1
        off = max(0.0, d_base - vinheta.DISSOLVE)
        # o xfade exige a mesma base de tempo nos dois lados (o mp4 vem com 1/15360)
        filt.append(f"[{vi}:v]fps={FPS},scale={W}:{H},setsar=1,settb=AVTB,setpts=PTS-STARTPTS[vin]")
        filt.append(f"{last}settb=AVTB,setpts=PTS-STARTPTS[vmain]")
        filt.append(f"[vmain][vin]xfade=transition=fade:duration={vinheta.DISSOLVE}:"
                    f"offset={off:.4f}[vfin]")
        last = "[vfin]"
        fim = off + d_vin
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
    if fim:
        # o áudio acaba antes da vinheta: estica com silêncio até o fim do vídeo
        src = amap if amap.startswith("[") else f"[{amap}]"
        if src == "[0:a]":
            filt.append(f"[0:a]apad[afin]")
        else:
            filt.append(f"{src}apad[afin]")
        amap = "[afin]"
    progress("Aplicando motion graphics, legenda e efeitos", 0.86)
    media.run([config.FFMPEG, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt),
               "-map", last, "-map", amap, "-c:v", "libx264", "-preset", "medium", "-crf", "18",
               "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
               *(["-t", f"{fim:.4f}"] if fim else []),
               "-movflags", "+faststart", str(out)], cwd=cwd)
    return out


def _n_inputs(inputs: list[str]) -> int:
    """Quantos -i já entraram na linha de comando."""
    return sum(1 for x in inputs if x == "-i")
