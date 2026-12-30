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


# Valores que o preset acrescenta e o PADRAO não tem.
EXTRA = {"destaque": False, "tam_destaque": 0, "cor_destaque": None,
         "ttf": None,            # arquivo da fonte; None = o de config.LEGENDA_TTF
         "web": None,            # mesma família no motion.html, para o card combinar
         "escala": 1.0,          # corrige a altura da maiúscula entre as famílias
         "bold": True}


def preset_nome(est: dict | None = None, doc: dict | None = None) -> str:
    """Qual preset vale: o que você escolheu no trabalho, senão o do estilo do vídeo."""
    if doc and doc.get("preset") in config.PRESETS_LEGENDA:
        return doc["preset"]
    # o ritmo pode sugerir um; a escolha na aba Legendas continua mandando nele
    if (est or {}).get("preset_legenda") in config.PRESETS_LEGENDA:
        return est["preset_legenda"]
    return config.PRESET_LEGENDA_PADRAO


def spec(est: dict | None = None, preset: str | None = None) -> dict:
    """Parâmetros da legenda: o padrão, o que o estilo do vídeo muda, e o preset por cima.

    O preset é a FONTE, e vem por último de propósito: escolher Poppins num vídeo de
    evento tem de ganhar da família que o acabamento documentário traria. O tamanho e a
    posição continuam sendo do acabamento — o preset só os reescala (`escala`).
    """
    leg = {**PADRAO, **EXTRA, **((est or {}).get("legenda") or {})}
    if preset:
        p = {k: v for k, v in config.PRESETS_LEGENDA.get(preset, {}).items()
             if k not in ("nome", "descricao")}
        # o acabamento documentário manda no tamanho e na posição; o preset, só na fonte
        leg.update(p)
    # o corpo é do acabamento; a escala é da fonte. Multiplicar no fim deixa o
    # documentário continuar menor que o produto em qualquer uma das três.
    k = float(leg.get("escala") or 1.0)
    if k != 1.0:
        leg["tam"] = round(leg["tam"] * k)
        if leg.get("tam_destaque"):
            leg["tam_destaque"] = round(leg["tam_destaque"] * k)
    return leg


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


def build_lines(words: list[dict], leg: dict | None = None) -> list[dict]:
    """Palavras da linha do tempo -> blocos de legenda na ordem do vídeo.

    Fecha o bloco na pausa, na pontuação ou quando enche as duas linhas. Quando é o
    tamanho que obriga a cortar, volta até a última vírgula do bloco para não partir
    um nome no meio ("NutriMax / Forte").
    """
    leg = leg or {**PADRAO, **EXTRA}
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
        # as palavras com o tempo de cada uma ficam no bloco: é delas que sai a
        # palavra destacada, e sem isso o preset dinâmico não teria o que ampliar
        out.append({"i": i, "t0": round(t0, 3), "t1": round(t1, 3), "texto": texto(ws).strip(),
                    "palavras": [{"w": x["w"], "t0": round(x["t0"], 3), "t1": round(x["t1"], 3)}
                                 for x in ws]})
    for a, b in zip(out, out[1:]):
        if a["t1"] > b["t0"]:
            a["t1"] = round(max(a["t0"] + 0.3, b["t0"] - 0.01), 3)
    return out


def words_signature(words: list[dict], est: dict | None = None, preset: str | None = None) -> str:
    """Muda quando o corte muda — ou quando o dicionário aprende uma palavra nova,
    para a legenda de um trabalho antigo também sair com o nome certo."""
    data = [(w["w"], round(w["t0"], 2)) for w in words]
    data.append(sorted(memory.corrections().items()))
    data.append(sorted((k, str(v)) for k, v in spec(est, preset).items()))
    return hashlib.sha1(json.dumps(data, ensure_ascii=False).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- arquivo do job
def load(job_dir: Path) -> dict | None:
    p = Path(job_dir) / ARQ
    return media.load_json(p) if p.exists() else None


def save(job_dir: Path, doc: dict):
    media.save_json(doc, Path(job_dir) / ARQ)


def for_job(job_dir: Path, tl: dict, force: bool = False, est: dict | None = None,
            preset: str | None = None) -> dict:
    """Legendas do trabalho: mantém os textos corrigidos à mão enquanto o corte não muda."""
    est = est or tl.get("estilo")
    doc = load(job_dir)
    preset = preset or preset_nome(est, doc)
    sig = words_signature(tl["words"], est, preset)
    if doc and not force and doc.get("sig") == sig and doc.get("preset") == preset:
        return doc
    # o dicionário também passa aqui: assim um trabalho antigo já sai com o nome certo
    palavras = [dict(w) for w in tl["words"]]
    memory.apply_corrections_words(palavras)
    novas = build_lines(palavras, spec(est, preset))
    if doc and not force:
        # o corte mudou: reaproveita o texto editado dos blocos que começam no mesmo ponto
        antigas = {round(l["t0"], 1): l for l in doc.get("linhas", []) if l.get("editado")}
        for l in novas:
            velha = antigas.get(round(l["t0"], 1))
            if velha:
                l["texto"] = velha["texto"]
                l["editado"] = True
    doc = {"sig": sig, "preset": preset, "ligada": (doc or {}).get("ligada", True),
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
    h = hexa.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _c1(hexa: str) -> str:
    """#RRGGBB -> &HBBGGRR& — a forma que vai DENTRO da linha, em \\1c."""
    h = (hexa or "#FFFFFF").lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


# Palavra que não merece ser a destacada: artigo, preposição, verbo de ligação.
# Destacar "que" em letra garrafal faz o bloco inteiro parecer erro.
_FRACAS = set(config.LEGENDA_NAO_TERMINA) | {
    "é", "eu", "ele", "ela", "isso", "isto", "esse", "essa", "este", "esta", "aqui",
    "ali", "lá", "já", "não", "sim", "também", "tem", "ter", "ser", "está", "tá",
    "vai", "foi", "vem", "você", "vocês", "nós", "meu", "minha", "seu", "sua",
}


def _nucleo(t: str) -> str:
    return re.sub(r"[^\wÀ-ÿ]", "", t).lower()


def _destaque_idx(palavras: list[dict]) -> int:
    """Qual palavra do bloco ganha o tamanho grande.

    Quem fala segura a palavra que quer enfatizar. Então a medida é o tempo gasto
    POR LETRA: "plantio" dito em 0,6 s pesa mais que "da" dito em 0,2 s, e a conta
    não premia palavra comprida só por ser comprida. Artigo e preposição ficam fora.

    Sem tempo por palavra (texto corrigido à mão), vale a mais comprida: pior
    critério, mas nunca destaca um "de".
    """
    fortes = [i for i, w in enumerate(palavras)
              if len(_nucleo(w["w"])) >= 4 and _nucleo(w["w"]) not in _FRACAS]
    if not fortes:
        fortes = list(range(len(palavras)))
    if not fortes:
        return 0
    tem_tempo = any(float(w.get("t1", 0)) - float(w.get("t0", 0)) > 0.02 for w in palavras)
    if tem_tempo:
        return max(fortes, key=lambda i: (float(palavras[i].get("t1", 0))
                                          - float(palavras[i].get("t0", 0)))
                   / max(1, len(_nucleo(palavras[i]["w"]))))
    return max(fortes, key=lambda i: len(_nucleo(palavras[i]["w"])))


def _palavras_do_bloco(l: dict) -> list[dict]:
    """As palavras com tempo — mas só se ainda forem as deste texto.

    Corrigir a legenda à mão muda "texto" e não mexe em "palavras". Usar a lista
    velha aqui escreveria na tela o texto ANTIGO, jogando a correção fora sem
    avisar. Quando as duas não batem, o texto corrigido manda, e o destaque passa
    a sair do tamanho da palavra.
    """
    pal = l.get("palavras") or []
    texto = l.get("texto", "")
    if pal and _nucleo("".join(w["w"] for w in pal)) == _nucleo(texto):
        return pal
    return [{"w": w, "t0": 0.0, "t1": 0.0} for w in texto.split()]


def _quebrar(pecas: list[tuple], leg: dict) -> list[list[tuple]]:
    """Quebra em linhas contando a LARGURA de cada palavra, não os caracteres.

    Com dois tamanhos no mesmo bloco, contar caractere mente: "plantio" em 104 px
    ocupa quase o dobro de "questão" em 56 px. A conta aqui é len x tamanho.
    """
    teto = leg["max_chars"] * leg["tam"]
    linhas, atual, larg = [], [], 0
    for txt, tam, cor in pecas:
        w = len(txt) * tam
        if atual and larg + w > teto:
            linhas.append(atual)
            atual, larg = [], 0
            if len(linhas) >= leg["max_linhas"]:
                break
        atual.append((txt, tam, cor))
        larg += w + tam * 0.4
    if atual and len(linhas) < leg["max_linhas"]:
        linhas.append(atual)
    return linhas or [pecas]


def _texto_ass(l: dict, leg: dict, cor_dest: str) -> str:
    """O texto de um bloco já com as marcações de tamanho e cor por palavra."""
    def limpa(t):
        return t.replace("{", "(").replace("}", ")")

    palavras = _palavras_do_bloco(l)
    caixa = leg["caixa_alta"]
    if not (leg.get("destaque") and len(palavras) > 1):
        txt = l["texto"].upper() if caixa else l["texto"]
        return "\\N".join(_wrap(limpa(txt), leg))

    k = _destaque_idx(palavras)
    base_tam, base_cor = leg["tam"], leg["cor"]
    alvo_tam = leg.get("tam_destaque") or int(base_tam * 1.8)
    pecas = []
    for i, w in enumerate(palavras):
        t = w["w"].upper() if caixa else w["w"]
        grande = (i == k)
        pecas.append((limpa(t), alvo_tam if grande else base_tam,
                      cor_dest if grande else base_cor))

    saida = []
    for linha in _quebrar(pecas, leg):
        partes = []
        for txt, tam, cor in linha:
            partes.append(f"{{\\fs{tam}\\1c{_c1(cor)}}}{txt}")
        saida.append(" ".join(partes))
    return "\\N".join(saida)


def write_ass(linhas: list[dict], out: Path, est: dict | None = None,
              preset: str | None = None, paleta: dict | None = None) -> Path:
    """Escreve o .ass e põe a fonte ao lado — o ffmpeg roda nessa pasta com fontsdir=.,
    assim nenhum caminho do Windows entra no filtro (dois-pontos e espaços dão dor de cabeça)."""
    leg = spec(est, preset)
    # cor_destaque None = a cor da marca deste vídeo. É o que impede o preset de
    # entregar o mesmo vídeo para dois clientes diferentes.
    cor_dest = leg.get("cor_destaque") or (paleta or {}).get("primaria") or leg["cor"]
    L = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {config.OUT_W}", f"PlayResY: {config.OUT_H}",
         "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
         "[V4+ Styles]",
         "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
         "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
         "Alignment, MarginL, MarginR, MarginV, Encoding",
         f"Style: Legenda,{leg['familia']},{leg['tam']},"
         f"{_cor(leg['cor'])},{_cor(leg['cor'])},{_cor(leg['contorno_cor'])},"
         f"{_cor('#000000', 150)},{-1 if leg.get('bold', True) else 0},0,0,0,100,100,0,0,{leg['borda']},"
         f"{leg['contorno']},{leg['sombra']},2,{leg['margem_x']},"
         f"{leg['margem_x']},{leg['margem_y']},1", "",
         "[Events]",
         "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for l in linhas:
        if not l["texto"].strip():
            continue
        txt = _texto_ass(l, leg, cor_dest)
        L.append(f"Dialogue: 0,{_tempo(l['t0'])},{_tempo(l['t1'])},Legenda,,0,0,0,,{txt}")
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    # a fonte vai junto do .ass: o ffmpeg roda nessa pasta com fontsdir=. e nenhum
    # caminho do Windows (dois-pontos, espaços) precisa ser escapado no filtro
    origem = ttf_do(leg)
    destino = out.parent / origem.name
    if origem.exists() and (not destino.exists()
                            or destino.stat().st_size != origem.stat().st_size):
        shutil.copy(origem, destino)
    return out


def ttf_do(leg: dict) -> Path:
    """O arquivo da fonte deste preset. Só ele vai para a pasta do .ass.

    Uma fonte por pasta de propósito: o libass acha a família pelo nome de dentro do
    arquivo, e deixar as três ali ao lado é convidar a errada a ganhar quando dois
    arquivos se declaram da mesma família.
    """
    nome = leg.get("ttf")
    return (config.FONTS_DIR / nome) if nome else config.LEGENDA_TTF


# ---------------------------------------------------------------- filtro ffmpeg
def filtro(ass_rel: str = "legendas.ass") -> str:
    """Filtro `subtitles`. Rode o ffmpeg com cwd na pasta do .ass (e da fonte)."""
    return f"subtitles=filename={ass_rel}:fontsdir=."


def fonte_ok(leg: dict | None = None) -> bool:
    return (ttf_do(leg) if leg else config.LEGENDA_TTF).exists()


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
