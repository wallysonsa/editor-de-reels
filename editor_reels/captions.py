"""Legendas: agrupa as palavras da linha do tempo, escreve o .ass e queima no vídeo.

Tudo local, zero tokens. O texto fica em `trabalhos/<nome>/legendas.json` e pode ser
corrigido na aba Legendas — corrigir uma palavra só refaz a última etapa do render.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import textwrap
from pathlib import Path

from . import config, media, memory

ARQ = "legendas.json"

# Valores de fábrica da legenda. O estilo do vídeo (est["legenda"]) entra por cima:
# o documentário usa fonte menor, bloco mais curto e mais acima na tela.
PADRAO = {
    "familia": config.LEGENDA_FAMILIA, "tam": config.LEGENDA_TAM, "cor": config.LEGENDA_COR,
    "contorno_cor": config.LEGENDA_CONTORNO_COR, "borda": config.LEGENDA_BORDA_ESTILO,
    "contorno": config.LEGENDA_CONTORNO, "sombra": config.LEGENDA_SOMBRA,
    "margem_x": config.LEGENDA_MARGEM_X, "margem_y": config.LEGENDA_MARGEM_Y,
    "max_chars": config.LEGENDA_MAX_CHARS, "max_linhas": config.LEGENDA_MAX_LINHAS,
    "max_palavras": 0,                      # 0 = sem limite de palavras por bloco
    "caixa_alta": config.LEGENDA_CAIXA_ALTA, "gap": config.LEGENDA_GAP,
    "dur_max": config.LEGENDA_DUR_MAX, "antes": config.LEGENDA_ANTES,
    "depois": config.LEGENDA_DEPOIS,
}


def spec(est: dict | None = None) -> dict:
    """Parâmetros da legenda já com o que o estilo do vídeo muda."""
    return {**PADRAO, **((est or {}).get("legenda") or {})}


# ---------------------------------------------------------------- agrupar linhas
def _pendurada(linhas: list[str]) -> bool:
    """A linha termina numa palavra que pede a seguinte ("de", "para", "que")?"""
    for l in linhas[:-1]:
        ult = re.sub(r"[^\wÀ-ÿ]", "", l.split()[-1] if l.split() else "").lower()
        if ult in config.LEGENDA_NAO_TERMINA:
            return True
    return False


def _wrap(texto: str, leg: dict | None = None) -> list[str]:
    """Quebra em até max_linhas linhas, o mais equilibradas possível.

    Entre duas quebras que cabem, prefere a que não deixa uma palavra funcional
    pendurada no fim da linha ("... PARA" / "A CASA DE").
    """
    leg = leg or PADRAO
    palavras = texto.split()
    if not palavras:
        return []
    candidatas = []
    for largura in range(leg["max_chars"], leg["max_chars"] * 2 + 1, 2):
        linhas = textwrap.wrap(texto, width=largura, break_long_words=False)
        if len(linhas) <= leg["max_linhas"]:
            candidatas.append(linhas)
            if len(candidatas) >= 4:
                break
    for linhas in candidatas:
        if not _pendurada(linhas):
            return linhas
    if candidatas:
        return candidatas[0]
    # não cabe: corta pelo número de linhas
    linhas = textwrap.wrap(texto, width=leg["max_chars"] * 2, break_long_words=False)
    return linhas[: leg["max_linhas"]]


def build_lines(words: list[dict], est: dict | None = None) -> list[dict]:
    """Palavras da linha do tempo -> blocos de legenda na ordem do vídeo.

    Fecha o bloco na pausa, na pontuação ou quando enche as duas linhas. Quando é o
    tamanho que obriga a cortar, volta até a última vírgula do bloco para não partir
    um nome no meio ("NutriMax / Forte").
    """
    leg = spec(est)
    limite = leg["max_chars"] * leg["max_linhas"]
    blocos: list[list[dict]] = []
    cur: list[dict] = []

    def texto(ws):
        return " ".join(x["w"] for x in ws)

    for w in words:
        if cur:
            pausa = w["t0"] - cur[-1]["t1"]
            fecha = (pausa >= leg["gap"]
                     or re.search(r"[.!?]$", cur[-1]["w"])
                     or (w["t1"] - cur[0]["t0"]) > leg["dur_max"]
                     or (leg["max_palavras"] and len(cur) >= leg["max_palavras"]))
            if fecha:
                blocos.append(cur)
                cur = []
            elif len(texto(cur)) + 1 + len(w["w"]) > limite:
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

    # bloco de uma palavra só, logo depois do anterior, volta para ele: "alimento."
    # sozinho na tela por meio segundo é pior do que uma linha com uma palavra a mais.
    juntos: list[list[dict]] = []
    for ws in (b for b in blocos if b):
        ant = juntos[-1] if juntos else None
        orfa = (len(ws) == 1 and ant and ws[0]["t0"] - ant[-1]["t1"] < leg["gap"]
                and len(texto(ant)) + 1 + len(ws[0]["w"]) <= limite)
        if orfa:
            ant.extend(ws)
        else:
            juntos.append(list(ws))
    out = []
    for i, ws in enumerate(juntos):
        t0 = max(0.0, ws[0]["t0"] - leg["antes"])
        t1 = ws[-1]["t1"] + leg["depois"]
        out.append({"i": i, "t0": round(t0, 3), "t1": round(t1, 3), "texto": texto(ws).strip()})
    for a, b in zip(out, out[1:]):
        if a["t1"] > b["t0"]:
            a["t1"] = round(max(a["t0"] + 0.3, b["t0"] - 0.01), 3)
    return out


def words_signature(words: list[dict], est: dict | None = None) -> str:
    """Muda quando o corte muda — ou quando o dicionário aprende uma palavra nova,
    para a legenda de um trabalho antigo também sair com o nome certo."""
    data = [(w["w"], round(w["t0"], 2)) for w in words]
    data.append(sorted(memory.corrections().items()))
    data.append(sorted((k, str(v)) for k, v in spec(est).items()))
    return hashlib.sha1(json.dumps(data, ensure_ascii=False).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- arquivo do job
def load(job_dir: Path) -> dict | None:
    p = Path(job_dir) / ARQ
    return media.load_json(p) if p.exists() else None


def save(job_dir: Path, doc: dict):
    media.save_json(doc, Path(job_dir) / ARQ)


def for_job(job_dir: Path, tl: dict, force: bool = False, est: dict | None = None) -> dict:
    """Legendas do trabalho: mantém os textos corrigidos à mão enquanto o corte não muda."""
    est = est or tl.get("estilo")
    sig = words_signature(tl["words"], est)
    doc = load(job_dir)
    if doc and not force and doc.get("sig") == sig:
        return doc
    # o dicionário também passa aqui: assim um trabalho antigo já sai com o nome certo
    palavras = [dict(w) for w in tl["words"]]
    memory.apply_corrections_words(palavras)
    novas = build_lines(palavras, est)
    if doc and not force:
        # o corte mudou: reaproveita o texto editado dos blocos que começam no mesmo ponto
        antigas = {round(l["t0"], 1): l for l in doc.get("linhas", []) if l.get("editado")}
        for l in novas:
            velha = antigas.get(round(l["t0"], 1))
            if velha:
                l["texto"] = velha["texto"]
                l["editado"] = True
    doc = {"sig": sig, "ligada": (doc or {}).get("ligada", True), "linhas": novas}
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
    h = hexa.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def write_ass(linhas: list[dict], out: Path, est: dict | None = None) -> Path:
    """Escreve o .ass e põe a fonte ao lado — o ffmpeg roda nessa pasta com fontsdir=.,
    assim nenhum caminho do Windows entra no filtro (dois-pontos e espaços dão dor de cabeça)."""
    leg = spec(est)
    L = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {config.OUT_W}", f"PlayResY: {config.OUT_H}",
         "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
         "[V4+ Styles]",
         "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
         "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
         "Alignment, MarginL, MarginR, MarginV, Encoding",
         f"Style: Legenda,{leg['familia']},{leg['tam']},"
         f"{_cor(leg['cor'])},{_cor(leg['cor'])},{_cor(leg['contorno_cor'])},"
         f"{_cor('#000000', 150)},-1,0,0,0,100,100,0,0,{leg['borda']},"
         f"{leg['contorno']},{leg['sombra']},2,{leg['margem_x']},"
         f"{leg['margem_x']},{leg['margem_y']},1", "",
         "[Events]",
         "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for l in linhas:
        if not l["texto"].strip():
            continue
        txt = l["texto"].upper() if leg["caixa_alta"] else l["texto"]
        txt = "\\N".join(_wrap(txt, leg))
        txt = txt.replace("{", "(").replace("}", ")")
        L.append(f"Dialogue: 0,{_tempo(l['t0'])},{_tempo(l['t1'])},Legenda,,0,0,0,,{txt}")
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
