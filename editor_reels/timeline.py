"""Transforma (análise + plano) em uma linha do tempo exata: trechos, zoom, apoios e cards."""
from __future__ import annotations

import re
import unicodedata

from . import captions, config, estilo

FR = 1.0 / config.FPS


def snap(t: float) -> float:
    return round(round(t / FR) * FR, 4)


def norm(w: str) -> str:
    w = unicodedata.normalize("NFD", w.lower())
    w = "".join(c for c in w if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", w)


def intervals_for(words_by_phrase: list[list[dict]], dur: float, est: dict | None = None) -> list[tuple[float, float]]:
    """Trechos a manter: corta as pausas do estilo e tudo entre frases não consecutivas."""
    est = est or estilo.resolver([])
    iv = []
    for ws in words_by_phrase:
        if not ws:
            continue
        s = max(0.0, ws[0]["as"] - est["pre_roll"])
        for a, b in zip(ws, ws[1:]):
            if b["as"] - a["ae"] >= est["gap_cut"]:
                iv.append([s, a["ae"] + est["gap_keep_after"]])
                s = b["as"] - est["gap_keep_before"]
        iv.append([s, min(dur, ws[-1]["ae"] + est["post_roll"])])
    # junta sobreposições e encaixa na grade de frames
    out = []
    for s, e in sorted(iv):
        s, e = snap(s), snap(e)
        if out and s <= out[-1][1] + 0.001:
            out[-1][1] = max(out[-1][1], e)
        elif e - s >= 2 * FR:
            out.append([s, e])
    return [tuple(x) for x in out]


def crop_box(src_w: int, src_h: int, z: float, face: dict | None) -> tuple[int, int, int, int]:
    if src_w / src_h > 9 / 16:
        bh, bw = src_h, src_h * 9 / 16
    else:
        bw, bh = src_w, src_w * 16 / 9
    cw, ch = bw / z, bh / z
    cx = (face["cx"] * src_w) if face else src_w / 2
    cy = (face["cy"] * src_h) if face else src_h * 0.4
    x = min(max(cx - cw / 2, 0), src_w - cw)
    y = min(max(cy - 0.40 * ch, 0), src_h - ch)
    ev = lambda v: int(v) // 2 * 2
    return ev(cw), ev(ch), ev(x), ev(y)


def head_top_px(src_h: int, box, face) -> float | None:
    if not face:
        return None
    cw, ch, x, y = box
    top_src = (face["cy"] - face["h"] * 0.5 - face["h"] * 0.45) * src_h
    return (top_src - y) / ch * config.OUT_H


def build(an: dict, plan: dict, clips_info: dict, est: dict | None = None,
          excluir: set | None = None) -> dict:
    est = est or estilo.resolver(plan.get("_estilo", {}).get("selecao"))
    # apoios que o plano marcou como momento emotivo: entram em câmera lenta
    lentos = {x.strip() for x in (plan.get("lentos") or []) if x and x.strip()} if est.get("lento") else set()
    takes = {t["id"]: t for t in an["takes"]}
    apoios = {a["id"]: a for a in an["apoios"]}
    items, out_words, notes = [], [], []
    offset = 0.0
    zoom_flag = False
    used_apoios: list[str] = []
    for seq in plan["sequencia"]:
        t = takes.get(seq["take"])
        if not t:
            notes.append(f"Take {seq['take']} do plano não existe; ignorado.")
            continue
        fr = {f["id"]: f for f in t["frases"]}
        fora = excluir or set()
        chosen = [fr[x] for x in seq["frases"] if x in fr and x not in fora]
        chosen.sort(key=lambda f: f["s"])
        if not chosen:
            continue
        # palavras contíguas formam um bloco; frases não consecutivas viram blocos separados
        ids = [f["id"] for f in t["frases"]]
        groups, cur = [], []
        for f in chosen:
            if cur and ids.index(f["id"]) != ids.index(cur[-1]["id"]) + 1:
                groups.append([w for x in cur for w in x["words"]])
                cur = []
            cur.append(f)
        groups.append([w for x in cur for w in x["words"]])
        iv = intervals_for(groups, t["dur"], est)
        dur = sum(e - s for s, e in iv)
        item = {"kind": t["tipo"], "take": t["id"], "path": t["path"], "intervals": iv, "offset": offset,
                "dur": round(dur, 4), "face": t.get("rosto")}
        info = clips_info[t["path"]]
        item["src_w"], item["src_h"] = info["width"], info["height"]
        if t["tipo"] == "fala":
            zs, last_z = [], None
            for s, e in iv:
                # quanto o enquadramento fecha é do ritmo: o corte rápido fecha mais
                zf = float(est.get("zoom_fala") or 1.08)
                if last_z is None:
                    z = 1.0 if not zoom_flag else zf
                elif e - s < est["min_zoom_switch"]:
                    z = last_z
                else:
                    z = zf if last_z == 1.0 else 1.0
                zs.append(z)
                last_z = z
            zoom_flag = (last_z == 1.0)
            item["zooms"] = zs
            item["boxes"] = [crop_box(info["width"], info["height"], z, t.get("rosto")) for z in zs]
            # B-roll por cima do take em camera (a voz continua tocando)
            item["cutaways"] = []
            if config.BROLL_EM_FALA and apoios:
                want = [x.strip() for x in seq.get("apoio", "").split(",") if x.strip() in apoios]
                pool = want + [a for a in sorted(apoios, key=lambda k: -apoios[k]["dur"])
                               if a not in want and a not in used_apoios]
                if not pool:
                    pool = sorted(apoios, key=lambda k: -apoios[k]["dur"])
                item["cutaways"] = cutaway_pieces(apoios, pool, dur, est, used_apoios, notes, t["id"],
                                                  lentos)
        else:
            want = [x.strip() for x in seq.get("apoio", "").split(",") if x.strip() in apoios]
            pool = want + [a for a in sorted(apoios, key=lambda k: -apoios[k]["dur"]) if a not in want and a not in used_apoios] \
                + [a for a in apoios if a not in want]
            item["apoios"] = broll_pieces(apoios, pool, want, dur, est, used_apoios, notes, t["id"],
                                          lentos)
        # mapeia palavras para o tempo de saída
        acc = 0.0
        for s, e in iv:
            for f in chosen:
                for w in f["words"]:
                    if w["as"] >= s - 0.001 and w["ae"] <= e + 0.12:
                        out_words.append({"w": w["w"], "frase": f["id"], "t0": round(offset + acc + max(0, w["as"] - s), 3),
                                          "t1": round(offset + acc + min(e, w["ae"]) - s, 3)})
            acc += e - s
        offset += dur
        items.append(item)
    out_words.sort(key=lambda w: w["t0"])
    # remove duplicatas (palavra atribuída a dois trechos)
    seen, uniq = set(), []
    for w in out_words:
        k = (w["frase"], w["w"], round(w["t0"], 1))
        if k not in seen:
            seen.add(k)
            uniq.append(w)
    tl = {"items": items, "words": uniq, "total": round(offset, 4), "notes": notes,
          "estilo": dict(est), "cortados": sorted(excluir or [])}
    tl["cards"] = place_cards(plan, tl, est)
    return tl


def cutaway_pieces(apoios: dict, pool: list[str], dur: float, est: dict,
                   used: list[str], notes: list[str], take_id: str,
                   lentos: set | None = None) -> list[dict]:
    """Entradas de B-roll por cima de um take em camera.

    Devolve [{id, path, start, dur, at}], com "at" em segundos contados do
    inicio do proprio take ja cortado. O audio da fala nao e tocado.
    """
    lo, hi = est["broll_cut_dur"]
    livre_fim = est["broll_cut_fim"]
    if not pool or dur < max(est["broll_cut_min_take"], est["broll_cut_inicio"] + lo + livre_fim):
        return []
    cada = sum(est["broll_cada"]) / 2.0
    out: list[dict] = []
    t = est["broll_cut_inicio"]
    i, tentativas = 0, 0
    while t + lo <= dur - livre_fim and tentativas < len(pool) * 3:
        aid = pool[i % len(pool)]
        i += 1
        tentativas += 1
        a = apoios[aid]
        vel = est["lento"] if (lentos and aid in lentos) else None
        # em câmera lenta a peça consome menos fonte do que ocupa na tela
        folga = (vel or 1.0)
        d = min(hi, (a["dur"] - 0.1) / folga, dur - livre_fim - t)
        if d < lo:
            continue
        tentativas = 0
        st = round(0.3 if a["dur"] > d * folga + 0.8 else 0.0, 4)
        out.append({"id": aid, "path": a["path"], "start": st, "dur": round(d, 4), "at": round(t, 4),
                    **({"vel": vel} if vel else {})})
        if aid not in used:
            used.append(aid)
        notes.append(f"Take {take_id}: apoio {aid} cobre {t:.1f}s-{t + d:.1f}s (a voz continua)"
                     + (f", em câmera lenta {vel:.2f}x." if vel else "."))
        t += d + cada
    return out


def broll_pieces(apoios: dict, pool: list[str], want: list[str], dur: float, est: dict,
                 used: list[str], notes: list[str], take_id: str,
                 lentos: set | None = None) -> list[dict]:
    """Corta o B-roll na cadência do estilo (um apoio a cada N segundos de narração)."""
    lo, hi = est["broll_cada"]
    pieces, have, i, sem_progresso = [], 0.0, 0, 0
    while have < dur - 0.05 and pool and sem_progresso < len(pool):
        aid = pool[i % len(pool)]
        i += 1
        a = apoios[aid]
        vel = est["lento"] if (lentos and aid in lentos) else None
        folga = (vel or 1.0)
        resta = dur - have
        alvo = resta if resta <= hi else max(lo, min(hi, resta - lo))
        st = 0.4 if a["dur"] > alvo * folga + 0.6 else 0.0
        take_d = min((a["dur"] - st - 0.05) / folga, alvo, resta)
        if take_d < min(0.8, resta):
            sem_progresso += 1
            continue
        sem_progresso = 0
        pieces.append({"id": aid, "path": a["path"], "start": st, "dur": round(take_d, 4),
                       **({"vel": vel} if vel else {})})
        if aid not in used:
            used.append(aid)
        have += take_d
        if aid not in want:
            notes.append(f"Narração {take_id}: apoio {aid} entrou para cobrir o áudio.")
    if have < dur - 0.001 and pieces:
        pieces[-1]["dur"] = round(pieces[-1]["dur"] + dur - have, 4)   # segura o último no fim
    return pieces


# ---------------------------------------------------------------- caber no tempo
CONECTIVOS = re.compile(r"^(ent[aã]o|a[ií]|e|mas|porque|tipo|olha|ent[aã]o assim|t[aá]|bom|beleza)[,.!? ]*$", re.I)


def prioridades(plan: dict, an: dict) -> dict:
    """Nível de cada frase: o que pode cair primeiro quando o vídeo precisa encurtar.

    Vem do plano do Claude ("prioridades"). Sem isso, só marca o que dá para
    deduzir com segurança — o resto vira "principal" e não é cortado.
    """
    niveis = {p["frase"]: p["nivel"] for p in plan.get("prioridades", []) if p.get("frase")}
    if niveis:
        return niveis
    textos = {f["id"]: f["texto"] for t in an["takes"] for f in t["frases"]}
    ordem = [fid for s in plan.get("sequencia", []) for fid in s.get("frases", [])]
    for fid in ordem:
        txt = (textos.get(fid) or "").strip()
        if CONECTIVOS.match(txt) or len(txt.split()) <= 3:
            niveis[fid] = "conectivo"
        else:
            niveis[fid] = "principal"
    for fid in ordem[:1] + ordem[-1:]:
        niveis[fid] = "principal"
    return niveis


def ajustar_duracao(an: dict, plan: dict, clips_info: dict, est: dict,
                    log=lambda m: None) -> tuple[dict, list[dict]]:
    """Monta a linha do tempo e, se passar do limite do estilo, corta na ordem combinada.

    Ordem: repetições de frase, conectivos, apoios sem função, benefícios secundários,
    B-roll sobrando. Abertura, argumento principal e CTA nunca saem. Se ainda não couber,
    avisa — o áudio não é acelerado.
    """
    tl = build(an, plan, clips_info, est)
    limite = est.get("dur_max")
    if not limite or tl["total"] <= limite - config.DUR_FOLGA:
        return tl, []
    alvo = limite - config.DUR_FOLGA
    niveis = prioridades(plan, an)
    dur_frase = {}
    for t in an["takes"]:
        for f in t["frases"]:
            dur_frase[f["id"]] = f["e"] - f["s"]
    cortes, fora = [], set()
    usadas = {fid for seq in plan.get("sequencia", []) for fid in seq.get("frases", [])}
    for nivel in ("repeticao", "conectivo", "secundario"):
        candidatos = sorted([fid for fid, n in niveis.items() if n == nivel and fid in usadas],
                            key=lambda fid: -dur_frase.get(fid, 0))
        for fid in candidatos:
            if tl["total"] <= alvo:
                break
            fora.add(fid)
            tl = build(an, plan, clips_info, est, fora)
            cortes.append({"frase": fid, "motivo": nivel, "total": tl["total"]})
        if tl["total"] <= alvo:
            break
    if cortes:
        log(f"Para caber em {limite:.0f} s, saíram {len(cortes)} trechos "
            f"({', '.join(c['frase'] for c in cortes)}).")
    if tl["total"] > limite:
        aviso = (f"Mesmo cortando o que podia, o vídeo ficou em {tl['total']:.1f} s "
                 f"(limite {limite:.0f} s). Não acelerei o áudio: tire uma frase na aba Sequência.")
        tl["notes"].append(aviso)
        log(aviso)
    return tl, cortes


def _find_word(words, frase_ids, palavra, after=0.0):
    target = norm(palavra or "")
    cands = [w for w in words if w["frase"] in frase_ids and w["t0"] >= after - 0.01]
    if target:
        for w in cands:
            if norm(w["w"]) == target:
                return w
        for w in cands:
            if target in norm(w["w"]) or (norm(w["w"]) and norm(w["w"]) in target and len(norm(w["w"])) > 2):
                return w
    return None


def faixa_legenda(est: dict | None = None) -> float:
    """Altura ocupada pela legenda no rodapé (0 quando a legenda está desligada)."""
    if not config.LEGENDA_LIGADA:
        return 0.0
    leg = captions.spec(est)
    return leg["margem_y"] + leg["max_linhas"] * leg["tam"] * 1.25 + 40


def area_at(tl: dict, t: float, est: dict | None = None) -> dict:
    est = est or tl.get("estilo") or {}
    cart = est.get("cartela")
    if cart:
        # Documentário: a cartela fica sempre no mesmo canto, acima da linha dos olhos.
        # Não acompanha o rosto nem desce para o rodapé — é uma legenda de contexto,
        # não um card de destaque.
        return {"anchor": "top", "y": cart["y"], "x": cart["x"], "align": "left",
                "maxh": 520, "doc": True}
    for it in tl["items"]:
        if it["offset"] - 0.001 <= t < it["offset"] + it["dur"]:
            if it["kind"] == "fala":
                # durante uma entrada de B-roll o rosto nao esta na tela
                local = t - it["offset"]
                if any(c["at"] - 0.05 <= local < c["at"] + c["dur"] for c in it.get("cutaways") or []):
                    return {"anchor": "top", "y": 220, "maxh": 720, "broll": True}
                acc, idx = it["offset"], 0
                for i, (s, e) in enumerate(it["intervals"]):
                    if t < acc + (e - s):
                        idx = i
                        break
                    acc += e - s
                ht = head_top_px(it["src_h"], it["boxes"][idx], it["face"])
                if ht is None or ht - 150 >= 230:
                    return {"anchor": "top", "y": 130, "maxh": (ht - 160) if ht else 700}
                # com legenda, o card de rodapé sobe para não encostar nela
                base = config.OUT_H - faixa_legenda(est) if faixa_legenda(est) else 1660
                return {"anchor": "bottom", "y": round(min(1660, base)), "maxh": 560}
            return {"anchor": "top", "y": 220, "maxh": 720, "broll": True}
    return {"anchor": "top", "y": 220, "maxh": 700}


def fonte_em(tl: dict, t: float) -> dict | None:
    """Qual bruto está na tela no tempo t do vídeo montado, e em que ponto dele.

    É o que deixa a prévia do card existir ANTES do render. Antes ela dependia do
    `base.mp4`, que só nasce renderizando — ou seja, para ver o card era preciso
    primeiro gastar o render inteiro, que é justamente o que se queria evitar. Aqui
    o quadro sai do take original, com o MESMO recorte 9:16 que o render vai usar,
    então o que se vê é onde o card vai cair de verdade.

    Devolve o caminho do arquivo, o tempo dentro dele, o recorte (quando há) e o
    tamanho da fonte, para quem for recortar saber em que escala a caixa está.
    """
    for it in tl.get("items") or []:
        if not (it["offset"] - 0.001 <= t < it["offset"] + it["dur"]):
            continue
        local = t - it["offset"]
        base = {"src_w": it.get("src_w"), "src_h": it.get("src_h")}
        # B-roll por cima da fala: quem está na tela é a peça de apoio, não o rosto
        for c in it.get("cutaways") or []:
            if c["at"] - 0.001 <= local < c["at"] + c["dur"]:
                vel = float(c.get("vel") or 1.0)
                return {**base, "path": c["path"], "box": None,
                        "t": c["start"] + (local - c["at"]) * vel}
        # take de narração/apoio: as peças entram uma depois da outra
        if it.get("apoios"):
            acc = 0.0
            for pc in it["apoios"]:
                if local < acc + pc["dur"]:
                    vel = float(pc.get("vel") or 1.0)
                    return {**base, "path": pc["path"], "box": None,
                            "t": pc["start"] + (local - acc) * vel}
                acc += pc["dur"]
        # take em câmera: achar o trecho e o recorte daquele trecho
        acc = 0.0
        for i, (s, e) in enumerate(it.get("intervals") or []):
            if local < acc + (e - s):
                caixas = it.get("boxes") or []
                return {**base, "path": it["path"], "t": s + (local - acc),
                        "box": caixas[i] if i < len(caixas) else None}
            acc += e - s
        if it.get("intervals"):
            s, e = it["intervals"][-1]
            caixas = it.get("boxes") or []
            return {**base, "path": it["path"], "t": max(s, e - 0.05),
                    "box": caixas[-1] if caixas else None}
    return None


def place_cards(plan: dict, tl: dict, est: dict | None = None) -> list[dict]:
    est = est or tl.get("estilo") or {}
    words = tl["words"]
    order = []  # frases na ordem de saída
    for w in words:
        if w["frase"] not in order:
            order.append(w["frase"])
    phrase_end = {}
    for w in words:
        phrase_end[w["frase"]] = max(phrase_end.get(w["frase"], 0), w["t1"])
    cards = []
    for c in plan.get("cards", []):
        if c["frase"] not in order:
            tl["notes"].append(f"Card '{c.get('titulo') or c.get('pilula')}' ignorado: a frase {c['frase']} saiu do corte.")
            continue
        w = _find_word(words, {c["frase"]}, c["palavra"])
        if not w:
            w = next(x for x in words if x["frase"] == c["frase"])
            tl["notes"].append(f"Palavra '{c['palavra']}' não achada em {c['frase']}; card entra no início da frase.")
        t0 = w["t0"]
        i0 = order.index(c["frase"])
        nxt = set(order[i0:i0 + 3])
        itens_t = []
        for k, pw in enumerate(c.get("palavras_itens", []) or []):
            hit = _find_word(words, nxt, pw, after=t0) if pw else None
            itens_t.append(hit["t0"] if hit else round(t0 + 0.25 * k, 3))
        end_ph = c.get("ate_frase") or c["frase"]
        t1 = phrase_end.get(end_ph, phrase_end[c["frase"]]) + 0.35
        t1 = max(t1, t0 + 1.6, (max(itens_t) + 1.2) if itens_t else 0)
        cards.append({**c, "t0": round(t0, 3), "t1": round(min(t1, tl["total"]), 3), "itens_t": itens_t})
    cards.sort(key=lambda c: c["t0"])
    cards = _rarear(cards, tl, est)
    for a, b in zip(cards, cards[1:]):
        if a["t1"] > b["t0"] - 0.02:
            a["t1"] = round(max(a["t0"] + 0.5, b["t0"] - 0.02), 3)
    for c in cards:
        c["area"] = com_posicao(area_at(tl, c["t0"] + 0.05, est), c.get("pos"))
    return cards


# A conta automática põe o card acima da cabeça de quem fala, lendo o rosto no frame
# do começo. Quando o rosto se mexe no meio da frase, ou quando são duas pessoas na
# cena, o card cai bem no rosto mesmo assim. Por isso a pessoa pode mover o card na
# aba Cards, e o que ela escolher vale por cima da conta — por card, guardado no
# plano.json em "pos", e não no código: é escolha de um trabalho, não de formato.
MARGEM_POS = 60           # o card nunca encosta na borda do vídeo
ALTURA_MIN = 200          # e nunca fica com menos altura do que isto para caber


def com_posicao(area: dict, pos: dict | None) -> dict:
    """A área do card com a posição escolhida à mão por cima, se houver.

    `y` é sempre medido do topo do vídeo: com `anchor` "top" é a borda de cima do
    card, com "bottom" é a de baixo (é assim que o motion.html lê). O limite guarda
    `maxh` em pelo menos ALTURA_MIN — parar o card a 20 px da borda com altura livre
    zerada o fazia transbordar para fora do quadro em vez de encolher.
    """
    if not pos:
        return area
    a = dict(area)
    a["anchor"] = pos.get("anchor") or a.get("anchor") or "top"
    y = int(round(float(pos.get("y", a.get("y", 220)))))
    if a["anchor"] == "top":
        a["y"] = max(MARGEM_POS, min(config.OUT_H - MARGEM_POS - ALTURA_MIN, y))
        a["maxh"] = config.OUT_H - a["y"] - MARGEM_POS
    else:
        a["y"] = max(MARGEM_POS + ALTURA_MIN, min(config.OUT_H - MARGEM_POS, y))
        a["maxh"] = a["y"] - MARGEM_POS
    if pos.get("x") is not None and a.get("align") == "left":
        a["x"] = max(MARGEM_POS, min(config.OUT_W - 200, int(round(float(pos["x"])))))
    a["manual"] = True
    return a


def _rarear(cards: list[dict], tl: dict, est: dict) -> list[dict]:
    """No documentário, poucas cartelas e bem espaçadas (no máximo 5 em 100 s).

    O que passa do limite sai pelo fim: a abertura e a chamada final são as que
    importam, e cartela demais transforma o documentário em vídeo de produto.
    """
    cart = (est or {}).get("cartela")
    if not cart or not cards:
        return cards
    limite = max(2, int(round(tl["total"] / 100.0 * cart["por_100s"])))
    nome = lambda c: c.get("titulo") or c.get("subtitulo") or c.get("pilula") or c["tipo"]
    # a abertura e o fecho são as duas que não podem faltar; o meio disputa o que sobra
    fixas = [cards[0]]
    if len(cards) > 1 and cards[-1]["t0"] - cards[0]["t0"] >= cart["min_gap"] / 2:
        fixas.append(cards[-1])
    mantidos = list(fixas)
    for c in cards:
        if c in fixas or len(mantidos) >= limite:
            continue
        if all(abs(c["t0"] - m["t0"]) >= cart["min_gap"] for m in mantidos):
            mantidos.append(c)
    mantidos.sort(key=lambda c: c["t0"])
    for c in cards:
        if c not in mantidos:
            tl["notes"].append(
                f"Cartela '{nome(c)}' ({c['t0']:.1f}s) saiu: o documentário leva no máximo "
                f"{cart['por_100s']} cartelas a cada 100 s, uma a cada {cart['min_gap']:.0f}s.")
    return mantidos


# ---------------------------------------------------------------- compilado sem fala
# Um evento nem sempre tem depoimento: às vezes são três clipes do dia, com o som do
# ambiente e mais nada. O caminho normal não serve, porque ele corta a partir das
# palavras transcritas — sem fala, não há palavra, e não sobra nada para montar.
# Aqui a ordem é a dos arquivos, cada clipe entra com o próprio som e com push-in.
CLIPE_MAX = 10.0          # nenhum clipe sozinho segura o vídeo mais do que isso
CLIPE_MIN = 1.5           # nem fica curto demais quando é preciso encurtar
CLIPE_INICIO = 0.3        # pula o tranco do começo da gravação


def sem_fala(an: dict) -> bool:
    """Nenhuma palavra foi transcrita em nenhum take."""
    return not any(f.get("words") for t in an.get("takes", []) for f in t.get("frases", []))


def clipes(an: dict) -> list[dict]:
    """Todos os arquivos que podem entrar no compilado, na ordem em que foram lidos."""
    out = []
    for t in an.get("takes", []):
        out.append({"id": t["id"], "arquivo": t["arquivo"], "path": t["path"], "dur": t["dur"]})
    for a in an.get("apoios", []):
        out.append({"id": a["id"], "arquivo": a["arquivo"], "path": a["path"], "dur": a["dur"]})
    return out


def _ordem(an: dict, plan: dict) -> list[dict]:
    """Os clipes na ordem do plano, sem os que ele deixou de fora."""
    pecas = {c["id"]: c for c in clipes(an)}
    fora = set(plan.get("fora") or [])
    ordem = [i for i in (plan.get("ordem") or []) if i in pecas and i not in fora]
    ordem += [i for i in pecas if i not in ordem and i not in fora]
    return [pecas[i] for i in ordem]


# Ritmo do estilo sem áudio: os clipes do meio não podem ter todos o mesmo tempo,
# senão o vídeo vira um relógio. Este ciclo alterna longo/curto/médio/curto.
RITMO = (1.0, 0.58, 0.80, 0.64)


def _duracoes_rapidas(pecas: list[dict], plan: dict, est: dict) -> list[float]:
    """Um tempo para cada clipe: abertura e fecho respiram, o meio alterna."""
    lo, hi = est["clipe_dur"]
    destaques = set(plan.get("destaques") or [])
    n = len(pecas)
    out = []
    for i, c in enumerate(pecas):
        if i == 0 and n > 1:
            d = est.get("clipe_abertura", hi)
        elif i == n - 1 and n > 2:
            d = est.get("clipe_fecho", hi)
        else:
            d = lo + (hi - lo) * RITMO[i % len(RITMO)]
        if c["id"] in destaques:
            d += 0.8                      # o clipe que o plano destacou fica mais na tela
        out.append(max(lo, d))
    return out


def build_mudo(an: dict, plan: dict, clips_info: dict, est: dict | None = None) -> dict:
    """Linha do tempo de um compilado: um clipe por vez, na ordem do plano.

    Serve a dois estilos. No Evento sem fala cada clipe entra inteiro (até 10 s) com o
    som do ambiente. No estilo Sem áudio o corte é rápido: clipes curtos com tempos
    alternados, zoom trocando de sentido a cada um e dissolve entre eles.
    """
    est = est or estilo.resolver(["evento"])
    pecas = _ordem(an, plan)
    rapido = bool(est.get("clipe_dur"))
    trans = float(est.get("transicao") or 0.0) if rapido else 0.0
    if not pecas:
        return {"items": [], "words": [], "total": 0.0, "notes": ["Nenhum vídeo na pasta."],
                "estilo": dict(est), "cortados": [], "cards": []}

    notes = []
    if rapido:
        duracoes = _duracoes_rapidas(pecas, plan, est)
    else:
        duracoes = []
        for c in pecas:
            ini = CLIPE_INICIO if c["dur"] > 4 else 0.0
            duracoes.append(max(0.5, min(c["dur"] - ini - 0.05, CLIPE_MAX)))
    # o tempo na tela de n clipes com dissolve é a soma menos as emendas
    limite = est.get("dur_max")
    if limite and sum(duracoes) - trans * (len(duracoes) - 1) > limite - config.DUR_FOLGA:
        alvo = limite - config.DUR_FOLGA + trans * (len(duracoes) - 1)
        fator = alvo / sum(duracoes)
        duracoes = [max(CLIPE_MIN, d * fator) for d in duracoes]
        notes.append(f"Compilado encurtado para caber em {limite:.0f}s: cada clipe ficou com "
                     f"{sum(duracoes) / len(duracoes):.1f}s em média.")

    lentos = set(plan.get("lentos") or [])
    vel = est.get("lento") if rapido else None
    items, offset, fim = [], 0.0, 0.0
    for i, (c, d) in enumerate(zip(pecas, duracoes)):
        info = clips_info.get(c["path"]) or {"width": config.OUT_H, "height": config.OUT_W}
        v = vel if (vel and c["id"] in lentos) else None
        ini = CLIPE_INICIO if c["dur"] > 4 else 0.0
        # em câmera lenta a tela mostra mais tempo do que o trecho lido da fonte
        sobra = max(0.0, c["dur"] - ini - 0.05)
        d = snap(min(d, sobra / (v or 1.0)))
        if d < (CLIPE_MIN if rapido else 0.5):
            notes.append(f"{c['arquivo']} ficou de fora: é curto demais para este corte.")
            continue
        emenda = trans if items else 0.0          # o primeiro não tem com quem cruzar
        offset = max(0.0, fim - emenda)
        items.append({"kind": "narracao", "take": c["id"], "arquivo": c["arquivo"],
                      "path": c["path"], "intervals": [(snap(ini), snap(ini + d))],
                      "offset": round(offset, 4), "dur": d, "face": None,
                      "src_w": info["width"], "src_h": info["height"],
                      "mudo": not info.get("audio", True),
                      "apoios": [{"id": c["id"], "path": c["path"], "start": ini, "dur": d,
                                  **({"vel": v} if v else {}),
                                  **({"zoom": _zoom(i, est)} if rapido else {})}]})
        if not info.get("audio", True) and not est.get("sem_audio"):
            notes.append(f"{c['arquivo']} não tem trilha de áudio: entra em silêncio.")
        fim = offset + d
    tl = {"items": items, "words": [], "total": round(fim, 4), "notes": notes,
          "estilo": dict(est), "cortados": [], "mudo": True}
    if trans and len(items) > 1:
        tipos = est.get("transicoes") or ("fade",)
        tl["trans"] = {"dur": trans,
                       "tipos": [tipos[k % len(tipos)] for k in range(len(items) - 1)]}
        notes.append(f"{len(items)} clipes com {trans:.2f}s de transição entre eles "
                     f"({', '.join(dict.fromkeys(tl['trans']['tipos']))}).")
    if est.get("sem_audio"):
        notes.append("Sem áudio e sem legenda: ponha a trilha no CapCut.")
    tl["cards"] = cards_mudo(plan, tl, est)
    return tl


def _zoom(i: int, est: dict) -> dict:
    """Sentido do zoom deste clipe: entra fechando, o seguinte abrindo."""
    return {"modo": "in" if i % 2 == 0 else "out", "amt": float(est.get("zoom") or 0.07)}


def cards_mudo(plan: dict, tl: dict, est: dict) -> list[dict]:
    """Cartelas do compilado: marcadas por tempo, já que não há palavra em que entrar."""
    cards = []
    for c in plan.get("cards", []):
        if not (c.get("titulo") or c.get("pilula")):
            continue
        t0 = float(c.get("t", 0.6))
        if t0 < 0:                      # negativo conta do fim ("-4" = 4 s antes de acabar)
            t0 = max(0.0, tl["total"] + t0)
        t0 = min(t0, max(0.0, tl["total"] - 1.5))
        cards.append({**c, "t0": round(t0, 3), "t1": round(min(t0 + 3.4, tl["total"]), 3),
                      "itens_t": [], "frase": c.get("frase", ""), "palavra": c.get("palavra", "")})
    cards.sort(key=lambda c: c["t0"])
    cards = _rarear(cards, tl, est)
    for c in cards:
        c["area"] = area_at(tl, c["t0"] + 0.05, est)
    return cards
