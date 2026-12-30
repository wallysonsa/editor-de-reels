"""Memória local: tudo o que o programa aprende com as suas correções (zero tokens).

dados/correcoes.json   {"laquetose": "lactose", ...}  aplicado em toda transcrição
                       a chave pode ter várias palavras: {"nutri maxi": "NutriMax"}
dados/vocabulario.json ["NutriMax", "creatina", ...]  vai no prompt do Whisper
dados/marcas.json      {"nutrimax": {"primaria": "#F0262F", "secundaria": "#B5121A", "termos": [...]}}
dados/exemplos.jsonl   planos finais aprovados (os mais recentes vão como exemplo ao Claude)
"""
from __future__ import annotations

import json
import re
import time

from . import config

CORR = config.DATA_DIR / "correcoes.json"
BRANDS = config.DATA_DIR / "marcas.json"
EXAMPLES = config.DATA_DIR / "exemplos.jsonl"
VOCAB = config.DATA_DIR / "vocabulario.json"

# Termos que o Whisper precisa ver escritos certo (acentuados, como saem na legenda).
# Só os genéricos do ramo: os nomes das marcas com que VOCÊ trabalha entram sozinhos
# em dados/vocabulario.json quando você corrige uma legenda, e ficam nesta máquina.
VOCAB_PADRAO = [
    "creatina", "whey protein", "colágeno", "cafeína", "glutamina", "pré-treino", "termogênico",
    "retenção de líquido", "compulsão alimentar", "maçã verde", "sem lactose", "sem glúten",
    "lojista", "estoque", "brinde", "irresistível", "suplemento",
]


def _load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


# ------------------------------------------------------------ correções de palavras
# Palavra comum nunca vira correção: um "você -> ser" que serviu num vídeo estraga
# todos os outros, inclusive a legenda. Só nome próprio, marca e termo técnico entram.
COMUNS = {
    "a", "o", "e", "é", "de", "da", "do", "das", "dos", "em", "no", "na", "nos", "nas", "um", "uma",
    "uns", "umas", "para", "pra", "por", "com", "sem", "que", "se", "ser", "ter", "tem", "você",
    "vocês", "eu", "ele", "ela", "nós", "isso", "isto", "esse", "essa", "este", "esta", "aqui",
    "ali", "lá", "já", "mais", "menos", "muito", "pouco", "não", "sim", "mas", "ou", "então",
    "quando", "como", "porque", "até", "também", "todo", "toda", "todos", "todas", "agora", "hoje",
    "vem", "vai", "foi", "está", "tá", "estou", "to", "tô", "fica", "faz", "dar", "dá", "aquele",
    "aquela", "nosso", "nossa", "meu", "minha", "seu", "sua", "bem", "bom", "boa",
}


def risky(chave: str) -> bool:
    """Chave formada só por palavras comuns: perigosa como regra global."""
    partes = [x for x in re.split(r"[^\wÀ-ÿ+]+", chave.lower()) if x]
    return bool(partes) and all(x in COMUNS for x in partes)


def corrections() -> dict:
    return _load(CORR, {})


def corrections_ativas() -> dict:
    """As correções que o programa aplica: sem as de palavra comum (ficam no arquivo,
    só não são usadas) e sem par invertido (A->B junto com B->A)."""
    c = corrections()
    out = {}
    for k, v in c.items():
        if risky(k):
            continue
        if k.lower() != v.lower() and c.get(v.lower(), "").lower() == k.lower():
            continue                                        # A->B junto com B->A: ignora os dois
        out[k] = v
    return out


def add_corrections(pairs: dict) -> list[str]:
    """Guarda os pares novos. Devolve os que foram recusados, para avisar."""
    c = corrections()
    recusadas = []
    for k, v in pairs.items():
        k, v = k.strip(), v.strip()
        if not k or not v or k == v:
            continue
        if risky(k) or (k.lower() != v.lower() and c.get(v.lower(), "").lower() == k.lower()):
            recusadas.append(f"{k} → {v}")
            continue
        c[k.lower()] = v
    _save(CORR, c)
    return recusadas


def match_case(original: str, replacement: str) -> str:
    """Os cards são em CAIXA ALTA; na transcrição a palavra volta ao caso original."""
    if replacement.isupper() and not original.isupper():
        return replacement.capitalize() if original[:1].isupper() else replacement.lower()
    return replacement


def fala_case(original: str, novo: str) -> str:
    """Correções antigas estão em CAIXA ALTA (vinham dos cards). Na fala e na legenda
    o nome volta ao jeito de marca: "MP LINHA PURA" → "MP Linha Pura"."""
    if not novo.isupper() or original.isupper():
        return novo
    return " ".join(p.lower() if p.lower() in COMUNS else (p if len(p) <= 3 else p.capitalize())
                    for p in novo.split())


def fix_text(t: str) -> str:
    for wrong, right in corrections_ativas().items():
        t = re.sub(rf"\b{re.escape(wrong)}\b", lambda m: match_case(m.group(0), right), t, flags=re.I)
    return t


def _core(s: str) -> str:
    return re.sub(r"[^\wÀ-ÿ+-]", "", s)


def apply_corrections_words(words: list[dict]) -> int:
    """Aplica as correções nas palavras transcritas, inclusive as de várias palavras.

    "nutri maxi forte" → "NutriMax Forte": as três palavras viram três
    (ou menos, juntando os tempos), mantendo a sincronia do trecho.
    """
    c = corrections_ativas()
    if not c or not words:
        return 0
    feitas = 0
    # chaves com mais palavras primeiro (mais específicas)
    for wrong in sorted(c, key=lambda k: -len(k.split())):
        alvo = [_core(x).lower() for x in wrong.split() if _core(x)]
        if not alvo:
            continue
        n = len(alvo)
        i = 0
        while i + n <= len(words):
            trecho = words[i:i + n]
            if [_core(w["w"]).lower() for w in trecho] == alvo:
                novo = c[wrong]
                if n == 1:
                    core = _core(words[i]["w"])
                    certo = fala_case(core, novo) if len(novo.split()) > 1 else match_case(core, novo)
                    words[i]["w"] = words[i]["w"].replace(core, certo)
                else:
                    words[i:i + n] = _spread(trecho, fala_case(trecho[0]["w"], novo))
                feitas += 1
                i += len(novo.split()) if n > 1 else 1
            else:
                i += 1
    return feitas


def _spread(trecho: list[dict], novo: str) -> list[dict]:
    """Distribui o texto corrigido pelas palavras do trecho, preservando os tempos."""
    partes = novo.split()
    if len(partes) >= len(trecho):                 # sobra texto: junta no último
        partes = partes[:len(trecho) - 1] + [" ".join(partes[len(trecho) - 1:])]
    out = []
    for k, p in enumerate(partes):
        base = dict(trecho[k])
        base["w"] = p
        if k == len(partes) - 1:                   # o último herda o fim do trecho
            for campo in ("e", "ae"):
                if campo in trecho[-1]:
                    base[campo] = trecho[-1][campo]
        out.append(base)
    return out


# ------------------------------------------------------------ marcas / paletas
def brands() -> dict:
    return _load(BRANDS, {})


def brand_for(job_name: str) -> tuple[str, dict] | None:
    n = job_name.lower()
    for k, v in brands().items():
        if k in n:
            return k, v
    return None


def save_brand(name: str, primaria: str, secundaria: str, termos: list[str] | None = None):
    b = brands()
    cur = b.get(name.lower(), {})
    cur.update({"primaria": primaria, "secundaria": secundaria})
    if termos:
        cur["termos"] = sorted(set(cur.get("termos", []) + termos))
    b[name.lower()] = cur
    _save(BRANDS, b)


# ------------------------------------------------------------ vocabulário do Whisper
def vocabulary() -> list[str]:
    """Nomes de marca e produto que o Whisper precisa ver escritos certo."""
    if not VOCAB.exists():
        _save(VOCAB, VOCAB_PADRAO)
        return list(VOCAB_PADRAO)
    termos = _load(VOCAB, [])
    return termos if isinstance(termos, list) else list(VOCAB_PADRAO)


def add_vocabulary(termos: list[str]):
    atual = vocabulary()
    for t in termos:
        t = " ".join(t.split())
        if t and not any(t.lower() == x.lower() for x in atual):
            atual.append(t)
    _save(VOCAB, atual)


def whisper_prompt(job_name: str) -> str:
    """Prompt do Whisper: nomes próprios acentuados, no jeito que devem sair na legenda.

    A forma do prompt contagia a saída — por isso tudo aqui vai acentuado e com
    pontuação, senão o modelo devolve "cafeina" e "compulsao".
    """
    partes: list[str] = [job_name]
    hit = brand_for(job_name)
    if hit:
        partes += hit[1].get("termos", [])
    partes += vocabulary()
    for v in corrections_ativas().values():                     # o certo de cada correção
        partes.append(fala_case(v.lower(), v))
    vistos, lim = [], 60
    for p in partes:
        p = " ".join(str(p).split())
        if p and not any(p.lower() == x.lower() for x in vistos):
            vistos.append(p)
    return ", ".join(vistos[:lim]) + "."


# ------------------------------------------------------------ exemplos aprovados
def add_example(job_name: str, plan: dict, edits: int):
    rec = {"quando": time.strftime("%Y-%m-%d"), "job": job_name, "edicoes_usuario": edits,
           "cards": plan.get("cards", []), "paleta": plan.get("paleta")}
    with EXAMPLES.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def recent_examples(n: int = 2) -> list[dict]:
    if not EXAMPLES.exists():
        return []
    lines = EXAMPLES.read_text(encoding="utf-8").strip().splitlines()
    return [json.loads(x) for x in lines[-n:]]


# ============================================================ lições do seu ajuste
# O que você muda nas abas entre o plano e o botão de criar o vídeo é o gabarito:
# ali você está dizendo, sem escrever nada, o que o programa deveria ter feito.
# Antes isso virava só um contador (`edits`) e era jogado fora.
#
# dados/licoes.json   o acumulado de todos os vídeos desta máquina. Fora do Git.
#
# Só entra aqui o que TRANSFERE para o próximo vídeo. "Este take ficou melhor com o
# apoio A3" vale para um trabalho e mais nenhum; "você apaga quase todo card de
# selos" vale para todos. Lição de um vídeo só nunca manda em nada: toda regra
# espera repetição (MIN_*) antes de passar a valer.
LICOES = config.DATA_DIR / "licoes.json"

MIN_REPETICOES = 3      # quantas vezes a mesma coisa precisa acontecer para virar regra
MIN_CONFIANCA = 0.70    # e em que proporção das vezes em que teve a chance

VAZIO = {"videos": 0, "aberturas": {}, "cards": {}, "pos": {}, "paleta": {}}


def licoes() -> dict:
    d = _load(LICOES, {})
    return {**VAZIO, **d} if isinstance(d, dict) else dict(VAZIO)


def _abertura(texto: str) -> str:
    """Assinatura transferível de uma frase: as duas primeiras palavras.

    O texto inteiro é de um vídeo só. O começo não: "então", "aí gente", "beleza"
    reaparecem em todo material do mesmo apresentador, e é no começo que mora o
    conectivo solto que o padrão de edição manda tirar.
    """
    palavras = [p for p in re.split(r"[^\wÀ-ÿ]+", texto.lower()) if p]
    return " ".join(palavras[:2])


def _cont(d: dict, chave: str, campo: str, quanto: int = 1):
    alvo = d.setdefault(chave, {})
    alvo[campo] = alvo.get(campo, 0) + quanto


# ------------------------------------------------------------ gravar a lição
def aprender(job_name: str, original: dict, final: dict, an: dict | None = None) -> list[str]:
    """Compara o plano como nasceu com o plano que você mandou renderizar.

    Devolve as lições em português, para o Registro mostrar o que foi aprendido —
    aprendizado que ninguém vê é aprendizado em que ninguém confia.
    """
    if not original or not final:
        return []
    d = licoes()
    d["videos"] = d.get("videos", 0) + 1
    recado = []

    texto = {}
    for t in (an or {}).get("takes", []):
        for f in t.get("frases", []):
            texto[f["id"]] = f.get("texto", "")

    # ---------------------------------------------- frases que você tirou (e as que devolveu)
    def frases(plan):
        return {fid for s in plan.get("sequencia", []) for fid in s.get("frases", [])}

    antes, depois = frases(original), frases(final)
    for fid in antes - depois:                       # o plano manteve, você tirou
        ab = _abertura(texto.get(fid, ""))
        if ab:
            _cont(d["aberturas"], ab, "fora")
    for fid in antes & depois:                       # o plano manteve e você deixou
        ab = _abertura(texto.get(fid, ""))
        if ab:
            _cont(d["aberturas"], ab, "ficou")
    for fid in depois - antes:                       # o plano tirou e você devolveu
        ab = _abertura(texto.get(fid, ""))
        if ab:
            _cont(d["aberturas"], ab, "devolvida")
    tirou = len(antes - depois)
    if tirou:
        recado.append(f"{tirou} frase(s) que o plano manteve e você tirou")

    # ---------------------------------------------- cards apagados, por tipo
    def por_tipo(plan):
        c = {}
        for card in plan.get("cards", []):
            c[card.get("tipo", "?")] = c.get(card.get("tipo", "?"), 0) + 1
        return c

    ca, cd = por_tipo(original), por_tipo(final)
    for tipo in set(ca) | set(cd):
        nasceram, sobraram = ca.get(tipo, 0), cd.get(tipo, 0)
        if nasceram:
            _cont(d["cards"], tipo, "gerados", nasceram)
        if nasceram > sobraram:
            _cont(d["cards"], tipo, "removidos", nasceram - sobraram)
            recado.append(f"{nasceram - sobraram} card(s) de {tipo} apagados")

    # ---------------------------------------------- onde você põe cada tipo de card
    for card in final.get("cards", []):
        pos = card.get("pos") or {}
        if "y" not in pos:
            continue
        p = d["pos"].setdefault(card.get("tipo", "?"), {"y": 0, "n": 0})
        p["y"] = round((p["y"] * p["n"] + pos["y"]) / (p["n"] + 1))
        p["n"] += 1
        recado.append(f"posição do card de {card.get('tipo')} em y={pos['y']}")

    # ---------------------------------------------- cor que você escolheu à mão
    pa, pf = original.get("paleta") or {}, final.get("paleta") or {}
    if pf.get("primaria") and pf != pa:
        marca = (brand_for(job_name) or [None])[0] or job_name.lower()
        d["paleta"][marca] = pf
        save_brand(marca, pf.get("primaria", ""), pf.get("secundaria", ""))
        recado.append(f"a cor de {marca} é {pf.get('primaria')}")

    _save(LICOES, d)
    return recado


# ------------------------------------------------------------ usar a lição
def corta_abertura(texto: str) -> bool:
    """Esta frase começa de um jeito que você já tirou várias vezes?

    Protegida pelo "devolvida": se alguma vez você trouxe de volta uma frase com
    este começo, ela nunca mais é cortada sozinha. Errar tirando é muito pior do
    que errar deixando — o que fica sobrando você vê na revisão; o que foi cortado
    sozinho, não.
    """
    ab = _abertura(texto)
    if not ab:
        return False
    v = licoes()["aberturas"].get(ab)
    if not v or v.get("devolvida"):
        return False
    fora, ficou = v.get("fora", 0), v.get("ficou", 0)
    return fora >= MIN_REPETICOES and fora / max(1, fora + ficou) >= MIN_CONFIANCA


def card_rejeitado(tipo: str) -> bool:
    """Você apaga quase todo card deste tipo? Então ele não nasce mais no plano local."""
    v = licoes()["cards"].get(tipo)
    if not v:
        return False
    ger, rem = v.get("gerados", 0), v.get("removidos", 0)
    return ger >= MIN_REPETICOES and rem / max(1, ger) >= MIN_CONFIANCA


def pos_preferida(tipo: str) -> dict | None:
    """Onde você costuma pôr o card deste tipo (None enquanto não houver repetição)."""
    v = licoes()["pos"].get(tipo)
    if not v or v.get("n", 0) < MIN_REPETICOES:
        return None
    return {"anchor": "top", "y": int(v["y"])}


def resumo_para_prompt() -> str:
    """As lições em uma linha para o Claude — é o que faz ele errar menos da próxima vez."""
    d = licoes()
    if d.get("videos", 0) < MIN_REPETICOES:
        return ""
    partes = []
    recusados = [t for t in d["cards"] if card_rejeitado(t)]
    if recusados:
        partes.append("o usuário quase sempre apaga cards do tipo " + ", ".join(recusados)
                      + " — não use esses tipos")
    cortadas = [a for a in d["aberturas"] if corta_abertura(a)]
    if cortadas:
        partes.append("ele sempre corta frases que começam com: "
                      + ", ".join(f'"{a}"' for a in cortadas[:8]))
    if not partes:
        return ""
    return ("O QUE ESTE USUÁRIO CORRIGE (aprendido em "
            f"{d['videos']} vídeos): " + "; ".join(partes) + ".")
