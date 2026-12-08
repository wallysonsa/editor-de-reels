"""Legendas: agrupa as palavras da linha do tempo, escreve o .ass e queima no vídeo.

Tudo local, zero tokens. O texto fica em `trabalhos/<nome>/legendas.json` e pode ser
corrigido na aba Legendas — corrigir uma palavra só refaz a última etapa do render.

A legenda tem presets (config.LEGENDA_PRESETS). O que muda de um para o outro é o
tamanho do bloco, o corpo da fonte e o DESTAQUE:

- "nenhum": bloco branco, como sempre foi;
- "chave":  o bloco inteiro aparece e a palavra forte sai na cor da marca;
- "ativa":  o bloco é reescrito a cada palavra e a palavra falada acende, maior.

A entrada de cada bloco é animada pelo próprio libass (`\\fad`, `\\fscx` + `\\t`),
sem custo de render.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import unicodedata
from pathlib import Path

from . import config, media, memory

ARQ = "legendas.json"

# palavras que nunca viram destaque (não carregam sentido sozinhas)
VAZIAS = {
    "a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das", "em", "no",
    "na", "nos", "nas", "por", "para", "pra", "pro", "com", "sem", "que", "e", "ou", "mas", "se",
    "ao", "aos", "pelo", "pela", "ele", "ela", "eles", "elas", "eu", "voce", "vocês", "voces",
    "nos", "isso", "isto", "esse", "essa", "este", "esta", "aqui", "ali", "la", "ja", "mais",
    "muito", "tambem", "entao", "assim", "como", "quando", "porque", "sobre", "ate", "tem",
    "ter", "ser", "sao", "foi", "era", "vai", "vou", "esta", "estao", "tudo", "todo", "toda",
}


def _nk(w: str) -> str:
    w = unicodedata.normalize("NFD", (w or "").lower())
    w = "".join(c for c in w if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", w)


# ---------------------------------------------------------------- palavras fortes
def palavras_fortes(plan: dict | None) -> set[str]:
    """Palavras que o plano já marcou como importantes.

    São as mesmas que disparam um card (a palavra de sincronia, o destaque, o texto
    do título e dos itens) mais o que o Claude listar em "palavras_fortes". A legenda
    acende a mesma palavra que o motion graphic marca — é isso que dá a sensação de
    que legenda e card são uma coisa só.
    """
    out: set[str] = set()
    if not plan:
        return out
    for c in plan.get("cards", []) or []:
        for campo in ("palavra", "destaque"):
            if c.get(campo):
                out.add(_nk(c[campo]))
        for texto in [c.get("titulo") or "", c.get("pilula") or "", *(c.get("itens") or [])]:
            for p in str(texto).split():
                if len(_nk(p)) >= 4:
                    out.add(_nk(p))
    for f in plan.get("palavras_fortes", []) or []:
        if isinstance(f, dict) and f.get("palavra"):
            out.add(_nk(f["palavra"]))
        elif isinstance(f, str):
            out.add(_nk(f))
    out.discard("")
    return out


def _chave(palavras: list[dict], fortes: set[str]) -> int:
    """Índice da palavra que recebe o destaque no bloco (-1 = nenhuma)."""
    cands = [(i, _nk(p["w"])) for i, p in enumerate(palavras)]
    for i, k in cands:
        if k and k in fortes and k not in VAZIAS:
            return i
    uteis = [(i, k) for i, k in cands if len(k) >= 5 and k not in VAZIAS]
    if uteis:
        return max(uteis, key=lambda x: len(x[1]))[0]
    return -1


# ---------------------------------------------------------------- agrupar linhas
def _wrap_palavras(palavras: list[dict], pres: dict) -> list[list[int]]:
    """Distribui as palavras do bloco em até max_linhas linhas equilibradas.

    Quebra por palavra (não por string pronta) porque o texto final leva marcações
    do libass no meio, e contar caractere de marcação estouraria a linha.
    """
    nl = max(1, int(pres["max_linhas"]))
    larg = int(pres["max_chars"])
    txt = [p["w"] for p in palavras]
    if nl == 1:
        return [list(range(len(txt)))]
    linhas: list[list[int]] = [[]]
    for i, w in enumerate(txt):
        atual = linhas[-1]
        tam = sum(len(txt[j]) for j in atual) + len(atual) + len(w)
        if atual and tam > larg and len(linhas) < nl:
            linhas.append([i])
        else:
            atual.append(i)
    return [l for l in linhas if l]


def build_lines(words: list[dict], pres: dict | None = None,
                fortes: set[str] | None = None) -> list[dict]:
    """Palavras da linha do tempo -> blocos de legenda na ordem do vídeo.

    Fecha o bloco na pausa, na pontuação, no número de palavras do preset, na
    largura das linhas ou na duração máxima. Quando é o tamanho que obriga a
    cortar, volta até a última vírgula para não partir um nome no meio.
    """
    pres = pres or config.legenda_preset()
    fortes = fortes or set()
    limite_chars = int(pres["max_chars"]) * int(pres["max_linhas"])
    limite_palavras = int(pres["max_palavras"])
    blocos: list[list[dict]] = []
    cur: list[dict] = []

    def texto(ws):
        return " ".join(x["w"] for x in ws)

    for w in words:
        if cur:
            pausa = w["t0"] - cur[-1]["t1"]
            fecha = (pausa >= pres["gap"] or re.search(r"[.!?]$", cur[-1]["w"])
                     or (w["t1"] - cur[0]["t0"]) > pres["dur_max"]
                     or len(cur) >= limite_palavras)
            if fecha:
                blocos.append(cur)
                cur = []
            elif len(texto(cur)) + 1 + len(w["w"]) > limite_chars:
                corte = len(cur)
                for k in range(len(cur) - 1, max(0, int(len(cur) * 0.35)) - 1, -1):
                    if re.search(r"[,;:…]$", cur[k]["w"]):
                        corte = k + 1
                        break
                blocos.append(cur[:corte])
                cur = cur[corte:]
        cur.append(w)
    if cur:
        blocos.append(cur)

    out = []
    for i, ws in enumerate(b for b in blocos if b):
        t0 = max(0.0, ws[0]["t0"] - pres["antes"])
        t1 = ws[-1]["t1"] + pres["depois"]
        pal = [{"w": x["w"], "t0": round(x["t0"], 3), "t1": round(x["t1"], 3)} for x in ws]
        out.append({"i": i, "t0": round(t0, 3), "t1": round(t1, 3), "texto": texto(ws).strip(),
                    "palavras": pal, "chave": _chave(pal, fortes)})
    for a, b in zip(out, out[1:]):
        if a["t1"] > b["t0"]:
            a["t1"] = round(max(a["t0"] + 0.3, b["t0"] - 0.01), 3)
    return out


def remapear(linha: dict, fortes: set[str] | None = None) -> dict:
    """Depois de uma edição manual, redistribui o tempo entre as palavras novas.

    A edição mexe só no texto; sem isto a legenda palavra-por-palavra acenderia a
    palavra errada. Reparte a duração do bloco na proporção do tamanho de cada
    palavra, que é o bastante para o destaque cair no lugar.
    """
    txt = (linha.get("texto") or "").split()
    velhas = linha.get("palavras") or []
    if not txt:
        linha["palavras"], linha["chave"] = [], -1
        return linha
    if len(txt) == len(velhas):
        for p, w in zip(velhas, txt):
            p["w"] = w
    else:
        t0, t1 = linha["t0"], linha["t1"]
        pesos = [len(w) + 1 for w in txt]
        soma = sum(pesos) or 1
        acc, novas = t0, []
        for w, pz in zip(txt, pesos):
            d = (t1 - t0) * pz / soma
            novas.append({"w": w, "t0": round(acc, 3), "t1": round(acc + d, 3)})
            acc += d
        linha["palavras"] = novas
    linha["chave"] = _chave(linha["palavras"], fortes or set())
    return linha


def words_signature(words: list[dict], pres: dict | None = None,
                    fortes: set[str] | None = None) -> str:
    """Muda quando o corte muda, quando o preset muda — ou quando o dicionário
    aprende uma palavra nova, para a legenda de um trabalho antigo também sair
    com o nome certo."""
    data = [(w["w"], round(w["t0"], 2)) for w in words]
    data.append(sorted(memory.corrections().items()))
    data.append((pres or config.legenda_preset())["id"])
    data.append(sorted(fortes or []))
    return hashlib.sha1(json.dumps(data, ensure_ascii=False).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- arquivo do job
def load(job_dir: Path) -> dict | None:
    p = Path(job_dir) / ARQ
    return media.load_json(p) if p.exists() else None


def save(job_dir: Path, doc: dict):
    media.save_json(doc, Path(job_dir) / ARQ)


def for_job(job_dir: Path, tl: dict, force: bool = False, pres: dict | None = None,
            fortes: set[str] | None = None) -> dict:
    """Legendas do trabalho: mantém os textos corrigidos à mão enquanto o corte não muda."""
    pres = pres or config.legenda_preset((tl.get("estilo") or {}).get("legenda"))
    fortes = fortes or set()
    sig = words_signature(tl["words"], pres, fortes)
    doc = load(job_dir)
    if doc and not force and doc.get("sig") == sig:
        return doc
    # o dicionário também passa aqui: assim um trabalho antigo já sai com o nome certo
    palavras = [dict(w) for w in tl["words"]]
    memory.apply_corrections_words(palavras)
    novas = build_lines(palavras, pres, fortes)
    if doc and not force:
        # o corte mudou: reaproveita o texto editado dos blocos que começam no mesmo ponto
        antigas = {round(l["t0"], 1): l for l in doc.get("linhas", []) if l.get("editado")}
        for l in novas:
            velha = antigas.get(round(l["t0"], 1))
            if velha:
                l["texto"] = velha["texto"]
                l["editado"] = True
                remapear(l, fortes)
    doc = {"sig": sig, "preset": pres["id"], "ligada": (doc or {}).get("ligada", True),
           "linhas": novas}
    save(job_dir, doc)
    return doc


# ---------------------------------------------------------------- .ass
def _tempo(t: float) -> str:
    t = max(0.0, t)
    h, resto = divmod(t, 3600)
    m, s = divmod(resto, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _cor(hexa: str, alpha: int = 0) -> str:
    """#RRGGBB -> &HAABBGGRR (ASS)."""
    h = (hexa or "#FFFFFF").lstrip("#")
    if len(h) != 6:
        h = "FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _entrada(pres: dict, primeiro: bool = True) -> str:
    """Marcação de entrada do bloco, feita pelo próprio libass."""
    if not primeiro:
        return ""
    ms = int(pres["anim_dur"] * 1000)
    if pres["anim"] == "pop":
        return f"\\fad(60,60)\\fscx86\\fscy86\\t(0,{ms},\\fscx100\\fscy100)"
    if pres["anim"] == "subir":
        return f"\\fad(60,60)\\move(0,0,0,0,0,{ms})"
    return "\\fad(70,70)"


def _palavra(w: str, caixa: bool) -> str:
    w = (w or "").replace("{", "(").replace("}", ")")
    return w.upper() if caixa else w


def _render_bloco(linha: dict, pres: dict, cor_d: str, ativa: int | None) -> str:
    """Texto do bloco já com as marcações: destaque na palavra certa e quebra de linha."""
    pal = linha.get("palavras") or [{"w": x} for x in (linha.get("texto") or "").split()]
    alvo = ativa if ativa is not None else linha.get("chave", -1)
    if pres["destaque"] == "nenhum":
        alvo = -1
    esc = int(pres["destaque_escala"])
    normal = _cor(pres["cor"])
    linhas = []
    for grupo in _wrap_palavras(pal, pres):
        peças = []
        for i in grupo:
            t = _palavra(pal[i]["w"], pres["caixa_alta"])
            if i == alvo:
                if pres["destaque"] == "ativa":
                    peças.append(f"{{\\c{cor_d}\\fscx{esc}\\fscy{esc}}}{t}{{\\c{normal}\\fscx100\\fscy100}}")
                else:
                    peças.append(f"{{\\c{cor_d}}}{t}{{\\c{normal}}}")
            else:
                peças.append(t)
        linhas.append(" ".join(peças))
    return "\\N".join(linhas)


def write_ass(linhas: list[dict], out: Path, pres: dict | None = None,
              cor_destaque: str | None = None) -> Path:
    """Escreve o .ass e põe a fonte ao lado — o ffmpeg roda nessa pasta com fontsdir=.,
    assim nenhum caminho do Windows entra no filtro (dois-pontos e espaços dão dor de cabeça)."""
    pres = pres or config.legenda_preset()
    cor_d = _cor(pres["destaque_cor"] or cor_destaque or "#FF1F8E")
    L = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {config.OUT_W}", f"PlayResY: {config.OUT_H}",
         "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
         "[V4+ Styles]",
         "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
         "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
         "Alignment, MarginL, MarginR, MarginV, Encoding",
         f"Style: Legenda,{config.LEGENDA_FAMILIA},{pres['tam']},"
         f"{_cor(pres['cor'])},{_cor(pres['cor'])},{_cor(pres['contorno_cor'])},"
         f"{_cor('#000000', 150)},-1,0,0,0,100,100,0,0,{pres['borda_estilo']},"
         f"{pres['contorno']},{pres['sombra']},2,{pres['margem_x']},"
         f"{pres['margem_x']},{pres['margem_y']},1", "",
         "[Events]",
         "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]

    def ev(t0: float, t1: float, texto: str, pres_entrada: str):
        if t1 - t0 < 0.02 or not texto.strip():
            return
        L.append(f"Dialogue: 0,{_tempo(t0)},{_tempo(t1)},Legenda,,0,0,0,,"
                 f"{('{' + pres_entrada + '}') if pres_entrada else ''}{texto}")

    for l in linhas:
        if not (l.get("texto") or "").strip():
            continue
        if pres["destaque"] == "ativa" and (l.get("palavras") or []):
            pal = l["palavras"]
            for k, p in enumerate(pal):
                t0 = l["t0"] if k == 0 else p["t0"]
                t1 = pal[k + 1]["t0"] if k + 1 < len(pal) else l["t1"]
                ev(t0, t1, _render_bloco(l, pres, cor_d, k), _entrada(pres, k == 0))
        else:
            ev(l["t0"], l["t1"], _render_bloco(l, pres, cor_d, None), _entrada(pres, True))
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    # a fonte vai junto do .ass: o ffmpeg roda nessa pasta com fontsdir=. e nenhum
    # caminho do Windows (dois-pontos, espaços) precisa ser escapado no filtro
    destino = out.parent / config.LEGENDA_TTF.name
    if config.LEGENDA_TTF.exists() and (not destino.exists()
                                        or destino.stat().st_size != config.LEGENDA_TTF.stat().st_size):
        shutil.copy(config.LEGENDA_TTF, destino)
    return out


# ---------------------------------------------------------------- filtro ffmpeg
def filtro(ass_rel: str = "legendas.ass") -> str:
    """Filtro `subtitles`. Rode o ffmpeg com cwd na pasta do .ass (e da fonte)."""
    return f"subtitles=filename={ass_rel}:fontsdir=."


def fonte_ok() -> bool:
    return config.LEGENDA_TTF.exists()


# ---------------------------------------------------------------- aprender com a correção
def _nu(t: str) -> str:
    return re.sub(r"[^\wÀ-ÿ+-]+$", "", t)


def learn(antes: str, depois: str) -> dict:
    """O que mudou de um texto de legenda para o outro, em pares errado -> certo.

    Serve para o dicionário: o que você corrige aqui o programa já escreve certo no
    próximo vídeo. Mudança só de pontuação não vira correção.
    """
    from difflib import SequenceMatcher
    a, b = antes.split(), depois.split()
    pares = {}
    sm = SequenceMatcher(None, a, b)      # compara com as maiúsculas: "nutrimax" -> "NutriMax" conta
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "replace" or i2 - i1 > 4 or j2 - j1 > 4:
            continue
        errado = _nu(" ".join(a[i1:i2]).strip())
        certo = _nu(" ".join(b[j1:j2]).strip())
        if not errado or not certo or errado == certo or len(errado) <= 2:
            continue
        if errado.lower() != certo.lower() and errado.lower() in certo.lower():
            continue          # você acrescentou texto, não corrigiu uma palavra
        pares[errado] = certo
    return pares
