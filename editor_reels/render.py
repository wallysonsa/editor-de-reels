"""Render local: motion graphics (Chrome headless) + corte/enquadramento/mixagem (ffmpeg)."""
from __future__ import annotations

import shutil
from pathlib import Path

from . import captions, config, estilo, media, vinheta

W, H, FPS = config.OUT_W, config.OUT_H, config.FPS


# ------------------------------------------------------------------ overlay PNG
def render_overlay(cards: list[dict], paleta: dict, total: float, out_dir: Path,
                   progress=lambda m, p: None, est: dict | None = None,
                   fonte: str | None = None) -> list[tuple[float, float, Path]]:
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
        pg.evaluate("d => build(d)", {"cards": cards, "paleta": paleta, "estilo": est or {},
                                      "fonte": fonte})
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
                    progress(f"Motion graphics {done}/{total_frames}", done / max(1, total_frames))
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
# O loudnorm do ffmpeg entrega 192 kHz na saída, sempre. Sem isto o AAC grava a 96 kHz
# (o teto dele), dobrando a taxa do arquivo a troco de nada — e o Instagram
# reamostra de volta na hora do upload.
ARESAMPLE = "aresample=48000"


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
    # O setpts da câmera lenta só estica os TEMPOS: ele não cria frame nenhum, e o
    # zoompan logo abaixo re-crava o stream no fps dele, jogando o esticamento fora.
    # A peça saía curta — 66 frames onde o plano pediu 76, a 0,75x. No Evento isso
    # encolhia o apoio em silêncio; no estilo com transição era pior, porque os
    # offsets do xfade foram calculados com o número cheio: a cadeia truncava e o
    # vídeo congelava no meio. Este fps gera os frames que o esticamento pede.
    estica = f"fps={FPS}," if vel else ""
    amt = float((zoom or {}).get("amt", 0.07))
    if (zoom or {}).get("modo") == "out":
        z = f"{1 + amt:.3f}-{amt:.3f}*on/{frames}"      # começa fechado e abre
    else:
        z = f"1+{amt:.3f}*on/{frames}"                  # push-in, o padrão
    # O zoompan trabalha melhor com folga de pixels em volta, mas essa folga só existe
    # se a fonte tiver. O código pedia W*2 fixo: numa fonte 4K isso é no-op, e numa
    # 1080p é inventar 4x os pixels com lanczos para jogar fora no fim — medido em
    # 3,3x mais tempo por peça, para detalhe que não existe. Então nunca passamos do
    # que a fonte tem, nem do que o zoom consegue usar.
    teto = min(2.0, 1.0 + amt + 0.05)
    sw = min(cw, _par(W * teto))
    sh = min(ch, _par(H * teto))
    escala = "" if (sw, sh) == (cw, ch) else f"scale={sw}:{sh}:flags=lanczos,"
    return (f"[{bi}:v]trim={start}:{start + dur * v + 0.3},setpts={pts},{estica}"
            f"crop={cw}:{ch}:{x}:{y},{escala}"
            f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
            f"trim=end_frame={frames},setpts=PTS-STARTPTS,settb=AVTB,setsar=1[{label}]")


def _par(v: float) -> int:
    """Inteiro par: o yuv420p não aceita largura ou altura ímpar."""
    return max(2, int(v) // 2 * 2)


def _descrever(tl: dict, est: dict, fade: float) -> tuple[list[dict], list[dict]]:
    """O que entra no vídeo e no áudio, como descrição, antes de virar comando.

    Separar a descrição da montagem é o que deixa o render ser feito em lotes: as
    peças de vídeo podem ir para chamadas diferentes do ffmpeg, cada uma com seus
    próprios índices de entrada, sem fatiar o áudio junto (que é barato e continua
    numa passada só). Em cada "tpl", @I@ é o índice da entrada e @L@ o rótulo da
    saída — quem monta o lote é que sabe os números.
    """
    v: list[dict] = []
    a: list[dict] = []
    for it in tl["items"]:
        if it["kind"] == "fala":
            a.append({"path": it["path"], "intervals": it["intervals"]})
            for sg in video_segments(it):
                if sg["tipo"] == "fala":
                    cw, ch, x, y = sg["box"]
                    v.append({"path": it["path"], "frames": sg["frames"], "tpl": (
                        f"[@I@:v]trim={sg['s']}:{sg['e'] + 0.2},setpts=PTS-STARTPTS,"
                        f"crop={cw}:{ch}:{x}:{y},scale={W}:{H}:flags=lanczos,fps={FPS},"
                        f"trim=end_frame={sg['frames']},setpts=PTS-STARTPTS,setsar=1[@L@]")})
                else:
                    v.append({"path": sg["path"], "frames": sg["frames"],
                              "tpl": _broll_filter("@I@", sg["path"], sg["start"],
                                                   sg["frames"], "@L@", sg.get("vel"))})
        else:
            if it.get("mudo"):
                # clipe sem trilha de áudio (celular no mudo, export sem som): entra em
                # silêncio, para o compilado não perder a imagem por causa disso
                a.append({"path": it["path"],
                          "silencio": round(sum(e - s for s, e in it["intervals"]), 4)})
            else:
                a.append({"path": it["path"], "intervals": it["intervals"]})
            for pc in it["apoios"]:
                frames = max(2, int(round(pc["dur"] * FPS)))
                v.append({"path": pc["path"], "frames": frames, "apoio": True,
                          "tpl": _broll_filter("@I@", pc["path"], pc["start"], frames,
                                               "@L@", pc.get("vel"), pc.get("zoom"))})
    return v, a


def _junta(labels: list[str], durs: list[float], trans: dict | None,
           tipos: list[str] | None = None) -> tuple[list[str], float]:
    """Emenda as peças de um lote: corte seco (concat) ou cruzado (xfade).

    Devolve os filtros e quantos segundos o lote dura — cada xfade come "dur"
    segundos, então o offset do seguinte anda sobre o que já foi montado.

    "tipos" é o efeito de cada emenda DESTA cadeia, já recortado da sequência
    inteira. Tem de vir recortado: numerar de zero dentro de cada lote reiniciaria
    o ciclo de efeitos a cada quatro clipes, e a variedade das transições é
    justamente o que o estilo quer.
    """
    n = len(labels)
    if not trans or n == 1:
        return ([f"{''.join(labels)}concat=n={n}:v=1:a=0[vc]"] if n > 1
                else [f"{labels[0]}null[vc]"]), sum(durs)
    d = float(trans["dur"])
    tipos = tipos or trans.get("tipos") or ["fade"]
    filtros = []
    atual, acc = labels[0], durs[0]
    for k, lbl in enumerate(labels[1:]):
        saida = f"[xf{k}]"
        filtros.append(f"{atual}{lbl}xfade=transition={tipos[k % len(tipos)]}:"
                       f"duration={d:.3f}:offset={max(0.0, acc - d):.4f}{saida}")
        acc = acc + durs[k + 1] - d
        atual = saida
    filtros.append(f"{atual}null[vc]")
    return filtros, acc


def _render_video(vpecas: list[dict], tl: dict, est: dict, work: Path,
                  progress=lambda m, p: None, log=lambda m: None) -> list[str]:
    """Monta o vídeo em lotes e devolve como o ffmpeg deve lê-lo depois.

    Devolve argumentos de entrada, não um arquivo: sem transição os lotes não
    precisam virar um vídeo só antes de receber o áudio — a lista do concat entra
    direto na hora de juntar os dois, e isso poupa escrever o vídeo inteiro mais
    uma vez em disco.

    Um lote é uma chamada do ffmpeg: é o que limita quantos decodificadores ficam
    vivos ao mesmo tempo, e portanto o pico de memória. Com transição, o lote já sai
    com os xfades internos e os lotes são cruzados entre si no fim — como o xfade é
    associativo ao longo do tempo, dobrar em dois níveis dá o mesmo resultado
    (conferido: mesma contagem de frames e mesma duração da cadeia inteira).
    """
    trans = tl.get("trans") if len(vpecas) > 1 and all(p.get("apoio") for p in vpecas) else None
    tam = config.RENDER_LOTE_XFADE if trans else config.RENDER_LOTE
    lotes = [vpecas[i:i + tam] for i in range(0, len(vpecas), tam)]
    cauda = vinheta.DISSOLVE if est.get("vinheta") else 0.0
    total = sum(p["frames"] for p in vpecas)
    feito = 0
    partes: list[Path] = []
    durs: list[float] = []
    feito_pecas = 0
    bordas: list[int] = []
    todos = (trans or {}).get("tipos") or []
    # Dentro desta etapa os lotes ocupam até 0,80 quando ainda vem o cruzamento das
    # transições depois; sem transição eles são a etapa inteira. Onde isto cai no
    # progresso total quem decide é o pipeline, com media.faixa.
    faixa = 0.80 if trans else 1.0
    if len(lotes) > 1:
        log(f"Vídeo em {len(lotes)} lotes de até {tam} peças "
            f"(um grafo único com {len(vpecas)} peças estouraria a memória).")
    for li, lote in enumerate(lotes):
        ultimo = li == len(lotes) - 1
        inputs: list[str] = []
        indice: dict[str, int] = {}
        filtros: list[str] = []
        labels: list[str] = []
        for n, pc in enumerate(lote):
            if pc["path"] not in indice:
                # -an: o lote não lê áudio nenhum, só imagem. Mesmo arquivo repetido
                # entra uma vez só — o ffmpeg divide o stream sozinho.
                indice[pc["path"]] = len(indice)
                inputs += ["-an", "-i", pc["path"]]
            lbl = f"v{n}"
            filtros.append(pc["tpl"].replace("@I@", str(indice[pc["path"]])).replace("@L@", lbl))
            labels.append(f"[{lbl}]")
        # as emendas de dentro deste lote, na numeração da sequência inteira
        emenda, dur = _junta(labels, [p["frames"] / FPS for p in lote], trans,
                             todos[feito_pecas:feito_pecas + len(lote) - 1] or None)
        filtros += emenda
        # A imagem congelada do fim (é dela que a vinheta sai por dissolve) entra só
        # no último lote. Com transição ela fica para o cruzamento final — a não ser
        # que tudo tenha cabido num lote só, e aí não há cruzamento nenhum depois.
        tpad = (f",tpad=stop_mode=clone:stop_duration={cauda}"
                if cauda and ultimo and (not trans or len(lotes) == 1) else "")
        filtros.append(f"[vc]{est.get('cor') or config.COLOR_FILTER}{tpad}[vout]")
        parte = work / f"v{li:03d}.mp4"
        frames_lote = max(1, int(round(dur * FPS)) + (int(round(cauda * FPS)) if tpad else 0))
        fatia = faixa * sum(p["frames"] for p in lote) / max(1, total)
        inicio = faixa * feito / max(1, total)
        progress(f"Renderizando cortes · lote {li + 1} de {len(lotes)}", inicio)
        media.run_prog([config.FFMPEG, "-y", "-v", "error", *inputs,
                        "-filter_complex", ";".join(filtros), "-map", "[vout]",
                        "-c:v", "libx264", "-preset", config.PRESET_BASE,
                        "-crf", str(config.CRF_BASE), "-pix_fmt", "yuv420p",
                        "-r", str(FPS), str(parte)],
                       frames_lote,
                       lambda f, i=inicio, s=fatia, li=li, n=len(lotes):
                           progress(f"Renderizando cortes · lote {li + 1} de {n}", i + s * f))
        feito += sum(p["frames"] for p in lote)
        feito_pecas += len(lote)
        if not ultimo:
            bordas.append(feito_pecas - 1)   # emenda entre este lote e o próximo
        partes.append(parte)
        durs.append(dur)
    if len(partes) == 1:
        return ["-i", str(partes[0])]
    if trans:
        alvo = work / "video.mp4"
        # os lotes também se cruzam: o xfade do fim de um com o começo do outro é o
        # mesmo que estaria na cadeia única, porque é sempre entre as mesmas duas peças
        inputs = []
        for pt in partes:
            inputs += ["-an", "-i", str(pt)]
        # e as emendas ENTRE lotes são as que ficaram de fora acima: a que une o
        # último clipe de um lote ao primeiro do seguinte
        filtros, dur = _junta([f"[{i}:v]" for i in range(len(partes))], durs, trans,
                              [todos[j] for j in bordas] or None)
        tpad = f",tpad=stop_mode=clone:stop_duration={cauda}" if cauda else ""
        filtros.append(f"[vc]null{tpad}[vout]")
        progress("Cruzando as transições", 0.80)
        media.run_prog([config.FFMPEG, "-y", "-v", "error", *inputs,
                        "-filter_complex", ";".join(filtros), "-map", "[vout]",
                        "-c:v", "libx264", "-preset", config.PRESET_BASE,
                        "-crf", str(config.CRF_BASE), "-pix_fmt", "yuv420p",
                        "-r", str(FPS), str(alvo)],
                       max(1, int(round((dur + cauda) * FPS))),
                       lambda f: progress("Cruzando as transições", 0.80 + 0.20 * f))
        return ["-i", str(alvo)]
    # Sem transição os lotes só se enfileiram, sem reencodar nada. Só o nome do
    # arquivo na lista: o concat resolve o caminho relativo à pasta da lista, e assim
    # um apóstrofo no nome da pasta do trabalho (nome de cliente) não quebra nada.
    lista = work / "lotes.txt"
    lista.write_text("".join(f"file '{p.name}'\n" for p in partes), encoding="utf-8")
    return ["-f", "concat", "-safe", "0", "-i", str(lista)]


def _render_audio(apecas: list[dict], tl: dict, est: dict, work: Path, fade: float,
                  log=lambda m: None) -> Path:
    """Monta o áudio numa passada só.

    Não precisa de lote: sem imagem, decodificar o áudio de todos os takes juntos
    custou 211 MB de pico nos mesmos 24 takes que estouravam 10,5 GB com o vídeo.
    """
    alvo = work / "audio.m4a"
    cauda = vinheta.DISSOLVE if est.get("vinheta") else 0.0
    inputs: list[str] = []
    afilters: list[str] = []
    alabels: list[str] = []
    if est.get("sem_audio"):
        # entrega sem trilha: silêncio do tamanho exato do vídeo. O ffmpeg ainda
        # precisa de uma faixa de áudio para o mp4 tocar em todo lugar.
        afilters = [f"anullsrc=r=48000:cl=stereo,atrim=0:{tl['total'] + cauda:.4f},"
                    f"asetpts=PTS-STARTPTS,{AFORMATO}[aout]"]
    else:
        for ai, pc in enumerate(apecas):
            sil = pc.get("silencio")
            # -vn no que tem áudio para ler: é o que mantém o pico baixo nesta passada
            inputs += (["-i", pc["path"]] if sil else ["-vn", "-i", pc["path"]])
            if sil:
                afilters.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{sil:.4f},"
                                f"asetpts=PTS-STARTPTS,{AFORMATO}[a{ai}_0]")
                alabels.append(f"[a{ai}_0]")
            else:
                for k, (s, e) in enumerate(pc["intervals"]):
                    d = e - s
                    afilters.append(
                        f"[{ai}:a]atrim={s}:{e},asetpts=PTS-STARTPTS,"
                        f"afade=t=in:st=0:d={fade},afade=t=out:st={max(0, d - fade):.4f}:d={fade},"
                        f"{AFORMATO}[a{ai}_{k}]")
                    alabels.append(f"[a{ai}_{k}]")
        afilters.append("".join(alabels) + f"concat=n={len(alabels)}:v=0:a=1[ac]")
        if est.get("loudnorm_estatico"):
            # Mede primeiro e aplica ganho fixo: o loudnorm de uma passada tem buffer e
            # come os últimos segundos — justo onde está a fala de fecho.
            ganho = _ganho(inputs, afilters, log, ambiente=bool(tl.get("mudo")))
            corte = (f",afade=t=out:st={max(0.0, tl['total'] - 0.5):.3f}:d=0.5" if cauda else "")
            pad = f",apad=pad_dur={cauda}" if cauda else ""
            afilters.append(f"[ac]volume={ganho:.2f}dB,{config.LIMITADOR}{corte}{pad},{ARESAMPLE}[aout]")
        else:
            afilters.append(f"[ac]{config.LOUDNORM},{ARESAMPLE}[aout]")
    media.run([config.FFMPEG, "-y", "-v", "error", *inputs,
               "-filter_complex", ";".join(afilters), "-map", "[aout]",
               "-c:a", "aac", "-b:a", "192k", str(alvo)])
    return alvo


def build_base(tl: dict, out: Path, progress=lambda m, p: None, est: dict | None = None,
               log=lambda m: None) -> Path:
    """Monta o vídeo base: imagem em lotes, áudio numa passada, e junta os dois.

    O vídeo e o áudio saem em arquivos separados e são unidos por cópia no fim. Isso
    mantém a contagem de frames idêntica à do grafo único e evita o priming do AAC em
    cada emenda, que apareceria se o áudio fosse fatiado junto com a imagem.
    """
    est = est or tl.get("estilo") or estilo.resolver([])
    fade = est.get("audio_fade", config.AUDIO_FADE)
    vpecas, apecas = _descrever(tl, est, fade)
    if not vpecas or not (apecas or est.get("sem_audio")):
        # Rede de segurança: o concat do ffmpeg exige n >= 1, e com n=0 ele falha com
        # "Result too large", que não ajuda ninguém. Quem chama já devia ter barrado.
        raise RuntimeError("Não há nenhum trecho para montar o vídeo. "
                           "Marque ao menos uma frase na aba Sequência.")
    work = out.parent / "partes"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    try:
        progress("Renderizando cortes", 0.0)
        v = _render_video(vpecas, tl, est, work, media.faixa(progress, 0.0, 0.85), log)
        progress("Montando o áudio do corte", 0.85)
        a = _render_audio(apecas, tl, est, work, fade, log)
        media.run([config.FFMPEG, "-y", "-v", "error", *v, "-i", str(a),
                   "-c", "copy", "-movflags", "+faststart", str(out)])
    finally:
        shutil.rmtree(work, ignore_errors=True)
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
        filt.append(f"[mix]{config.LOUDNORM},{ARESAMPLE}[aout]")
        amap = "[aout]"
    if fim:
        # o áudio acaba antes da vinheta: estica com silêncio até o fim do vídeo
        src = amap if amap.startswith("[") else f"[{amap}]"
        if src == "[0:a]":
            filt.append(f"[0:a]apad[afin]")
        else:
            filt.append(f"{src}apad[afin]")
        amap = "[afin]"
    progress("Aplicando motion graphics, legenda e efeitos", 0.0)
    # este é o encode que o usuário recebe, então aqui o preset continua sendo o bom.
    # Com -progress ele diz onde está: antes ficava mudo até o fim, e era nesse trecho
    # que a previsão de término congelava.
    dur = fim if fim else media.probe(base)["duration"]
    media.run_prog([config.FFMPEG, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt),
                    "-map", last, "-map", amap, "-c:v", "libx264",
                    "-preset", config.PRESET_FINAL, "-crf", str(config.CRF_FINAL),
                    "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
                    *(["-t", f"{fim:.4f}"] if fim else []),
                    "-movflags", "+faststart", str(out)],
                   max(1, int(round(dur * FPS))),
                   lambda f: progress("Aplicando motion graphics, legenda e efeitos", f),
                   cwd=cwd)
    return out


def _n_inputs(inputs: list[str]) -> int:
    """Quantos -i já entraram na linha de comando."""
    return sum(1 for x in inputs if x == "-i")
