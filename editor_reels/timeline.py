"""Transforma (análise + plano) em uma linha do tempo exata: trechos, zoom, apoios e cards."""
from __future__ import annotations

import random
import re
import unicodedata

from . import config, estilo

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
        s = max(0.0, ws[0]["as"] - config.PRE_ROLL)
        for a, b in zip(ws, ws[1:]):
            if b["as"] - a["ae"] >= est["gap_cut"]:
                iv.append([s, a["ae"] + est["gap_keep_after"]])
                s = b["as"] - est["gap_keep_before"]
        iv.append([s, min(dur, ws[-1]["ae"] + config.POST_ROLL)])
    # junta sobreposições e encaixa na grade de frames
    out = []
    for s, e in sorted(iv):
        s, e = snap(s), snap(e)
        if out and s <= out[-1][1] + 0.001:
            out[-1][1] = max(out[-1][1], e)
        elif e - s >= 2 * FR:
            out.append([s, e])
    return [tuple(x) for x in out]


def fortes_do_plano(plan: dict) -> set[str]:
    """Palavras que o plano marcou como importantes, já normalizadas.

    São as mesmas que a legenda acende: a palavra de sincronia de cada card, o
    destaque, e o que o Claude listar em "palavras_fortes". Aqui elas servem para
    decidir onde cai o punch de zoom — corte e legenda marcam a mesma palavra.
    """
    from . import captions
    return captions.palavras_fortes(plan)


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
    takes = {t["id"]: t for t in an["takes"]}
    apoios = {a["id"]: a for a in an["apoios"]}
    items, out_words, notes = [], [], []
    offset = 0.0
    used_apoios: list[str] = []
    zooms = list(est.get("zooms") or (1.0, 1.08))
    prox_zoom = int(est.get("semente") or 1) % max(1, len(zooms))
    ultimo_z = None
    fortes = fortes_do_plano(plan) if est.get("punch") else set()
    ultimo_punch = -99.0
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
            # Zoom: percorre os níveis do estilo sem repetir o anterior, e segura o
            # mesmo plano em trecho curto. Punch: nos cortes que caem numa palavra
            # forte, a imagem entra um pouco maior e assenta em 4 frames.
            zs, punches = [], []
            acc_saida = offset
            for s, e in iv:
                if ultimo_z is not None and e - s < est["min_zoom_switch"]:
                    z = ultimo_z
                else:
                    opts = [x for x in zooms if x != ultimo_z] or zooms
                    z = opts[prox_zoom % len(opts)]
                    prox_zoom += 1
                zs.append(z)
                ultimo_z = z
                pw = next((w for f in chosen for w in f["words"]
                           if s - 0.05 <= w["as"] <= s + config.PUNCH_JANELA), None)
                bate = bool(fortes) and pw is not None and norm(pw["w"]) in fortes
                # o primeiro frame do vídeo não é um corte: não há de onde o punch
                # vir, e ele só faria a abertura nascer torta
                ok = (bate and acc_saida > 0.05
                      and (acc_saida - ultimo_punch) >= config.PUNCH_MIN_INTERVALO)
                punches.append(ok)
                if ok:
                    ultimo_punch = acc_saida
                    notes.append(f"Punch de zoom em {acc_saida:.1f}s (palavra \u201c{pw['w']}\u201d).")
                acc_saida += e - s
            item["zooms"] = zs
            item["punches"] = punches
            item["boxes"] = [crop_box(info["width"], info["height"], z, t.get("rosto")) for z in zs]
            # B-roll por cima do take em camera (a voz continua tocando)
            item["cutaways"] = []
            if config.BROLL_EM_FALA and apoios:
                want = [x.strip() for x in seq.get("apoio", "").split(",") if x.strip() in apoios]
                pool = want + [a for a in sorted(apoios, key=lambda k: -apoios[k]["dur"])
                               if a not in want and a not in used_apoios]
                if not pool:
                    pool = sorted(apoios, key=lambda k: -apoios[k]["dur"])
                item["cutaways"] = cutaway_pieces(apoios, pool, dur, est, used_apoios, notes, t["id"])
        else:
            want = [x.strip() for x in seq.get("apoio", "").split(",") if x.strip() in apoios]
            pool = want + [a for a in sorted(apoios, key=lambda k: -apoios[k]["dur"]) if a not in want and a not in used_apoios] \
                + [a for a in apoios if a not in want]
            item["apoios"] = broll_pieces(apoios, pool, want, dur, est, used_apoios, notes, t["id"])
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
    guardar = ("id", "nome", "tipo", "selecao", "card_in", "card_out", "dur_max",
               "semente", "legenda", "ritmo", "punch")
    tl = {"items": items, "words": uniq, "total": round(offset, 4), "notes": notes,
          "estilo": {k: est.get(k) for k in guardar},
          "cortados": sorted(excluir or [])}
    tl["cards"] = place_cards(plan, tl)
    return tl


def cutaway_pieces(apoios: dict, pool: list[str], dur: float, est: dict,
                   used: list[str], notes: list[str], take_id: str) -> list[dict]:
    """Entradas de B-roll por cima de um take em camera.

    Devolve [{id, path, start, dur, at}], com "at" em segundos contados do
    inicio do proprio take ja cortado. O audio da fala nao e tocado.
    """
    lo, hi = config.BROLL_CUT_DUR
    livre_fim = config.BROLL_CUT_FIM
    if not pool or dur < max(config.BROLL_CUT_MIN_TAKE, config.BROLL_CUT_INICIO + lo + livre_fim):
        return []
    # A cadência e a duração de cada entrada saem da semente do trabalho, dentro
    # da faixa do estilo. Sem isto todo apoio entrava a cada N segundos exatos e
    # dois vídeos diferentes tinham o mesmo pulso.
    rnd = random.Random(f"{est.get('semente', 1)}|{take_id}")
    out: list[dict] = []
    t = config.BROLL_CUT_INICIO + rnd.uniform(-0.4, 0.6)
    i, tentativas = 0, 0
    while t + lo <= dur - livre_fim and tentativas < len(pool) * 3:
        aid = pool[i % len(pool)]
        i += 1
        tentativas += 1
        a = apoios[aid]
        cada = rnd.uniform(*est["broll_cada"])
        d = min(rnd.uniform(lo, hi), a["dur"] - 0.1, dur - livre_fim - t)
        if d < lo:
            continue
        tentativas = 0
        st = round(0.3 if a["dur"] > d + 0.8 else 0.0, 4)
        out.append({"id": aid, "path": a["path"], "start": st, "dur": round(d, 4), "at": round(t, 4)})
        if aid not in used:
            used.append(aid)
        notes.append(f"Take {take_id}: apoio {aid} cobre {t:.1f}s-{t + d:.1f}s (a voz continua).")
        t += d + cada
    return out


def broll_pieces(apoios: dict, pool: list[str], want: list[str], dur: float, est: dict,
                 used: list[str], notes: list[str], take_id: str) -> list[dict]:
    """Corta o B-roll na cadência do estilo (um apoio a cada N segundos de narração)."""
    lo, hi = est["broll_cada"]
    rnd = random.Random(f"{est.get('semente', 1)}|n|{take_id}")
    pieces, have, i, sem_progresso = [], 0.0, 0, 0
    while have < dur - 0.05 and pool and sem_progresso < len(pool):
        aid = pool[i % len(pool)]
        i += 1
        a = apoios[aid]
        resta = dur - have
        alvo = resta if resta <= hi else max(lo, min(hi, rnd.uniform(lo, hi)))
        st = 0.4 if a["dur"] > alvo + 0.6 else 0.0
        take_d = min(a["dur"] - st - 0.05, alvo, resta)
        if take_d < min(0.8, resta):
            sem_progresso += 1
            continue
        sem_progresso = 0
        pieces.append({"id": aid, "path": a["path"], "start": st, "dur": round(take_d, 4)})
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
    """Altura ocupada pela legenda no rodapé (0 quando a legenda está desligada).

    Depende do preset: a legenda palavra-por-palavra é bem mais alta que a de
    bloco, e é essa altura que decide até onde um card de rodapé pode descer.
    """
    if not config.LEGENDA_LIGADA:
        return 0.0
    pres = config.legenda_preset((est or {}).get("legenda"))
    return pres["margem_y"] + pres["max_linhas"] * pres["tam"] * 1.25 + 40


def area_at(tl: dict, t: float) -> dict:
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
                faixa = faixa_legenda(tl.get("estilo"))
                base = config.OUT_H - faixa if faixa else 1660
                return {"anchor": "bottom", "y": round(min(1660, base)), "maxh": 560}
            return {"anchor": "top", "y": 220, "maxh": 720, "broll": True}
    return {"anchor": "top", "y": 220, "maxh": 700}


def place_cards(plan: dict, tl: dict) -> list[dict]:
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
    for a, b in zip(cards, cards[1:]):
        if a["t1"] > b["t0"] - 0.02:
            a["t1"] = round(max(a["t0"] + 0.5, b["t0"] - 0.02), 3)
    for c in cards:
        c["area"] = area_at(tl, c["t0"] + 0.05)
    return cards
