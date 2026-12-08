"""Plano criativo: 1 chamada ao Claude (pela assinatura) ou regras locais (modo offline)."""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import time
from difflib import SequenceMatcher
from pathlib import Path

import cv2
import numpy as np

from . import config, conta, estilo, media, memory

CARD_TYPES = ["titulo", "pilula", "carimbo", "equacao", "selos", "chips", "destaque", "cta"]

_str = {"type": "string"}
_arr = {"type": "array", "items": {"type": "string"}}
PLAN_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["produto", "loja", "paleta", "sequencia", "cards", "prioridades",
                 "palavras_fortes", "correcoes", "removidos", "observacoes"],
    "properties": {
        "produto": _str, "loja": _str, "observacoes": _str,
        "paleta": {"type": "object", "additionalProperties": False, "required": ["primaria", "secundaria"],
                   "properties": {"primaria": _str, "secundaria": _str}},
        "sequencia": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["take", "frases", "apoio"],
            "properties": {"take": _str, "frases": _arr, "apoio": _str}}},
        "cards": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["tipo", "frase", "palavra", "pilula", "titulo", "destaque", "itens", "palavras_itens", "ate_frase"],
            "properties": {"tipo": {"type": "string", "enum": CARD_TYPES}, "frase": _str, "palavra": _str,
                           "pilula": _str, "titulo": _str, "destaque": _str, "itens": _arr,
                           "palavras_itens": _arr, "ate_frase": _str}}},
        "prioridades": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["frase", "nivel"],
            "properties": {"frase": _str, "nivel": {"type": "string",
                           "enum": ["abertura", "principal", "secundario", "conectivo", "repeticao", "cta"]}}}},
        "palavras_fortes": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["frase", "palavra"],
            "properties": {"frase": _str, "palavra": _str}}},
        "correcoes": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["errado", "certo"],
            "properties": {"errado": _str, "certo": _str}}},
        "removidos": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["frase", "motivo"],
            "properties": {"frase": _str, "motivo": _str}}},
    },
}

SYSTEM = """Você é o diretor criativo de Reels verticais de apresentação de produto (padrão aprovado pelo cliente). Um programa local já transcreveu os takes e vai executar exatamente o plano JSON que você devolver. Você NÃO edita vídeo; só decide.

ENTRADA: takes de fala (T1, T3...: apresentador em câmera), takes de narração (T2N...: só áudio, toca sobre um vídeo de apoio) e vídeos de apoio (A1, A2...: B-roll do produto, veja a imagem com as miniaturas rotuladas). Cada take vem dividido em frases com id (T1.F1...).

SEQUÊNCIA (ordem = número do take):
- Inclua as frases boas na ordem. Se uma frase aparece repetida (tropeço no fim de um take e regravação no seguinte), mantenha só a melhor versão (preferir a versão em câmera ou a mais completa). Remova frases truncadas, falsos começos e conectivos soltos.
- Toda narração (T#N) precisa de "apoio" (escolha pelo conteúdo da fala e pela miniatura; não repita apoio se houver outros; dê preferência a apoios com duração >= duração do áudio).
- Takes de fala (em câmera) também usam B-roll: em "apoio" liste, separados por vírgula, os apoios que entram por cima da imagem enquanto a voz continua (ex.: "A2,A4"), na ordem em que devem aparecer, escolhidos pelo que a pessoa está dizendo. Deixe "" só se nenhum apoio combinar. O programa decide os instantes exatos e a duração de cada entrada.
- Liste cada remoção em "removidos" com o motivo.

CARDS (motion graphics; o produto é o protagonista; harmônico e sem exagero). A fala
também sai LEGENDADA no vídeo, em blocos curtos, e a legenda acende em cor a palavra
forte de cada bloco — então o card não precisa repetir o que a legenda já diz:
- tipos: titulo (pilula pequena + titulo grande itálico; "destaque" = palavra do título na cor da marca), pilula (só a pílula), carimbo (titulo em estilo carimbo, 1-3 palavras), equacao (2 itens com "+" no meio, ex.: ["2 DISPLAYS","+1 GRÁTIS"]), selos (selos circulares, ex.: ["ZERO AÇÚCAR","ZERO LACTOSE"]), chips (pilula + lista de itens, ex.: ativos da fórmula/benefícios), destaque (selo inclinado com seta, ex.: "MAIOR ABSORÇÃO"), cta (pilula com a loja + titulo + itens[0] opcional como pílula extra).
- Cada card entra SINCRONIZADO com a palavra falada: "frase" = id da frase, "palavra" = a palavra exata (como transcrita) onde o card entra. "palavras_itens" = para cada item, a palavra (da mesma frase ou da frase seguinte) em que ele entra ("" = entra junto com o card).
- "ate_frase" = id da frase em cujo fim o card sai ("" = sai no fim da própria frase). Nunca dois cards principais ao mesmo tempo.
- Abertura: titulo com produto/campanha (+ pilula da loja/marca). Fechamento: cta com a loja, se ela for citada.
- Textos curtos, CAIXA ALTA, sem emoji. Corrija nos cards erros de transcrição de nomes e ingredientes; registre cada correção em "correcoes" (errado como transcrito -> certo). As correções também entram na LEGENDA queimada no vídeo, então: o "certo" vai escrito como deve aparecer na tela (acentuado, maiúsculas só onde a marca usa, ex.: "NutriMax") e o "errado" pode ter várias palavras ("nutri maxi"). Corrija todo nome de marca ou produto errado na transcrição, mesmo que não vire card. Se não tiver certeza de um nome, deixe-o fora do card e explique em "observacoes".
- Média de 1 card a cada 3-5 s. Narrações sobre B-roll também ganham cards.

PRIORIDADES: classifique em "prioridades" TODA frase que você manteve na sequência, com o nível:
- "abertura" (o gancho inicial), "principal" (o argumento que vende), "cta" (a chamada final) — essas NUNCA são cortadas;
- "secundario" (benefício de apoio, informação que o vídeo sobrevive sem), "conectivo" (ligação sem conteúdo), "repeticao" (repete o que já foi dito).
É por essa lista que o programa encurta o vídeo quando passa do limite de tempo.

PALAVRAS FORTES: em "palavras_fortes" liste de 1 a 3 palavras por frase mantida — o
substantivo ou número que carrega o argumento daquela frase (nome do produto, ativo,
benefício, preço, quantidade). Use a palavra EXATAMENTE como foi transcrita. É nelas
que a legenda acende a cor da marca e que o corte ganha um empurrão de zoom, então
escolha a palavra que você destacaria lendo a frase em voz alta. Não liste conectivos.

PALETA: hex tirados da embalagem/marca (miniaturas). primaria = cor forte da marca, secundaria = tom mais escuro dela.
Responda só com o JSON do esquema."""


def system_prompt(est: dict | None = None) -> str:
    """O prompt base + o ritmo escolhido nos botões."""
    est = est or estilo.resolver([])
    lo, hi = est.get("card_cada", (3.0, 5.0))
    if est.get("dur_max"):
        extra = (f"\n\nRITMO: o vídeo tem de caber em {est['dur_max']:.0f} SEGUNDOS no total "
                 "(o programa corta as pausas, mas o texto precisa caber). Monte a sequência já dentro "
                 f"disso: escolha as frases mais fortes, corte repetição e conectivo, e deixe 1 card a "
                 f"cada {lo:.0f}-{hi:.0f} s. Mantenha abertura, argumento principal e CTA.")
    else:
        extra = (f"\n\nRITMO: sem limite de duração; mantenha o vídeo enxuto, "
                 f"com 1 card a cada {lo:.0f}-{hi:.0f} s.")
    if est.get("tipo") == "evento":
        extra += ("\n\nTIPO: evento (recap). Ordem cronológica dos takes, o momento é o protagonista; "
                  "cards mais curtos e menos frequentes, e a legenda é discreta.")
    else:
        extra += ("\n\nTIPO: legendas / cortes dinâmicos. A legenda queimada é parte do visual: "
                  "cards fortes e curtos nos pontos de virada, sem competir com a legenda. "
                  "Varie os tipos de card ao longo do vídeo — não repita o mesmo tipo duas vezes seguidas.")
    return SYSTEM + extra


def _compact_input(job_name: str, an: dict) -> str:
    lines = [f"VÍDEO: {job_name}"]
    hit = memory.brand_for(job_name)
    if hit:
        lines.append(f"MARCA CONHECIDA: {hit[0]} paleta {hit[1].get('primaria')} / {hit[1].get('secundaria')} (use esta)")
    corr = memory.corrections()
    if corr:
        lines.append("CORREÇÕES JÁ CONHECIDAS: " + "; ".join(f"{k}->{v}" for k, v in list(corr.items())[:40]))
    for ex in memory.recent_examples(2):
        cards = [{k: c[k] for k in ("tipo", "pilula", "titulo", "itens") if c.get(k)} for c in ex["cards"]][:8]
        lines.append(f"EXEMPLO APROVADO ({ex['job']}): " + json.dumps(cards, ensure_ascii=False))
    lines.append("\nTAKES:")
    for t in an["takes"]:
        kind = "NARRAÇÃO (só áudio)" if t["tipo"] == "narracao" else "FALA (câmera)"
        lines.append(f"{t['id']} [{t['arquivo']}] {kind} {t['dur']:.1f}s")
        for f in t["frases"]:
            lines.append(f"  {f['id']} ({f['s']:.2f}-{f['e']:.2f}s): {f['texto']}")
    if an["apoios"]:
        lines.append("\nAPOIOS: " + ", ".join(f"{a['id']} {a['dur']:.1f}s" for a in an["apoios"]))
    return "\n".join(lines)


def plan_with_claude(job_dir: Path, job_name: str, an: dict, log=print,
                     est: dict | None = None) -> dict:
    """Pede o plano criativo pelo caminho que esta máquina tem (assinatura ou chave da API)."""
    caminho, detalhe = conta.resolver()
    if caminho == "offline":
        raise RuntimeError(f"Claude não disponível: {detalhe}. "
                           "Cadastre sua conta nas configurações ou use o modo offline.")
    prompt = _compact_input(job_name, an)
    sheet = an.get("apoios_sheet")
    (job_dir / "analise" / "prompt.txt").write_text(prompt, encoding="utf-8")
    t0 = time.time()
    log(f"Pedindo o plano criativo ao Claude ({conta.descrever()})...")
    if caminho == "api":
        plan, tokens = _plano_via_api(detalhe, prompt, sheet, est, job_dir)
    else:
        plan, tokens = _plano_via_claude_code(detalhe, prompt, sheet, est, job_dir)
    plan["_origem"] = {"fonte": caminho, "modelo": config.CLAUDE_MODEL, "tokens": tokens,
                       "segundos": round(time.time() - t0, 1)}
    log(f"Plano recebido ({tokens:,} tokens, {time.time() - t0:.0f}s).".replace(",", "."))
    return plan


def _plano_via_claude_code(exe: str, prompt: str, sheet: str | None, est: dict | None,
                           job_dir: Path) -> tuple[dict, int]:
    """Caminho da assinatura: o Claude Code logado nesta máquina."""
    tools = []
    if sheet:
        prompt += f"\n\nAntes de decidir, leia a imagem com as miniaturas dos apoios: {sheet}"
        tools = ["Read"]
    (job_dir / "analise" / "prompt.txt").write_text(prompt, encoding="utf-8")
    cmd = [exe, "-p", "--model", config.CLAUDE_MODEL, "--system-prompt", system_prompt(est),
           "--tools", ",".join(tools) if tools else "", "--strict-mcp-config", "--disable-slash-commands",
           "--setting-sources", "", "--no-session-persistence", "--exclude-dynamic-system-prompt-sections",
           "--output-format", "json", "--json-schema", json.dumps(PLAN_SCHEMA)]
    if tools:
        cmd += ["--allowedTools", "Read", "--add-dir", str(job_dir)]
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "ANTHROPIC_API_KEY")}
    r = subprocess.run(cmd, input=prompt.encode("utf-8"), capture_output=True, cwd=str(job_dir), env=env,
                       timeout=900, creationflags=media.NO_WINDOW)
    raw = r.stdout.decode("utf-8", "replace")
    (job_dir / "analise" / "claude_resposta.json").write_text(raw, encoding="utf-8")
    try:
        d = json.loads(raw)
    except json.JSONDecodeError:
        raise RuntimeError(f"Resposta inválida do Claude: {raw[:400]} {r.stderr.decode('utf-8','replace')[:400]}")
    if d.get("is_error") or not d.get("structured_output"):
        raise RuntimeError(f"Claude não devolveu o plano: {str(d.get('result'))[:400]}")
    u = d.get("usage", {})
    tokens = sum(u.get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens",
                                       "cache_read_input_tokens", "output_tokens"))
    return d["structured_output"], tokens


def _plano_via_api(chave: str, prompt: str, sheet: str | None, est: dict | None,
                   job_dir: Path) -> tuple[dict, int]:
    """Caminho da chave: a Messages API, com o esquema do plano garantido pela própria API."""
    import anthropic

    conteudo: list[dict] = []
    if sheet and Path(sheet).exists():
        imagem = base64.standard_b64encode(Path(sheet).read_bytes()).decode("ascii")
        conteudo.append({"type": "image", "source": {"type": "base64",
                                                     "media_type": "image/jpeg", "data": imagem}})
        prompt += "\n\nAs miniaturas rotuladas dos apoios estão na imagem anexada."
    conteudo.append({"type": "text", "text": prompt})

    cliente = anthropic.Anthropic(api_key=chave, timeout=900.0, max_retries=2)
    r = cliente.messages.create(
        model=config.CLAUDE_MODEL,
        max_tokens=16000,
        system=system_prompt(est),
        output_config={"effort": "high",
                       "format": {"type": "json_schema", "schema": PLAN_SCHEMA}},
        messages=[{"role": "user", "content": conteudo}],
    )
    (job_dir / "analise" / "claude_resposta.json").write_text(r.to_json(), encoding="utf-8")
    if r.stop_reason == "refusal":
        motivo = getattr(r.stop_details, "explanation", "") or ""
        raise RuntimeError(f"O Claude recusou o pedido. {motivo[:300]}")
    if r.stop_reason == "max_tokens":
        raise RuntimeError("O plano veio truncado (max_tokens). Tente de novo ou use menos takes.")
    texto = next((b.text for b in r.content if b.type == "text"), "")
    if not texto.strip():
        raise RuntimeError("O Claude não devolveu o plano (resposta vazia).")
    u = r.usage
    tokens = sum(int(getattr(u, k, 0) or 0) for k in ("input_tokens", "cache_creation_input_tokens",
                                                      "cache_read_input_tokens", "output_tokens"))
    return json.loads(texto), tokens


# ------------------------------------------------------------------ modo offline
def _sim(a: str, b: str) -> float:
    norm = lambda s: re.sub(r"[^\w ]", "", s.lower())
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def dominant_colors(an: dict) -> tuple[str, str]:
    px = []
    for a in an["apoios"][:6]:
        img = media.grab_frame(a["path"], a["dur"] / 2, 160)
        hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV).reshape(-1, 3)
        rgb = img.reshape(-1, 3)
        m = (hsv[:, 1] > 120) & (hsv[:, 2] > 90)
        px.append(rgb[m])
    px = np.vstack(px) if px else np.zeros((0, 3))
    if len(px) < 50:
        return "#FF1F8E", "#C2006A"
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, lab, cen = cv2.kmeans(px.astype(np.float32), 4, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    c = cen[np.bincount(lab.ravel()).argmax()].astype(int)
    dark = (c * 0.72).astype(int)
    hx = lambda v: "#" + "".join(f"{int(x):02X}" for x in v)
    return hx(c), hx(dark)


def plan_offline(job_name: str, an: dict, est: dict | None = None) -> dict:
    takes = an["takes"]
    allf = [(t, f) for t in takes for f in t["frases"]]
    removed, keep = [], set()
    for i, (t, f) in enumerate(allf):
        later = [g for (_, g) in allf[i + 1:i + 6]]
        if any(_sim(f["texto"], g["texto"]) > 0.78 for g in later) or len(f["texto"].split()) < 2 and f["e"] - f["s"] < 0.5:
            removed.append({"frase": f["id"], "motivo": "repetida mais adiante ou fragmento"})
        else:
            keep.add(f["id"])
    apoios = sorted(an["apoios"], key=lambda a: -a["dur"])
    used, seq = [], []
    for t in takes:
        fr = [f["id"] for f in t["frases"] if f["id"] in keep]
        if not fr:
            continue
        ap = ""
        if t["tipo"] == "narracao" and apoios:
            free = [a for a in apoios if a["id"] not in used] or apoios
            ap = free[0]["id"]
            used.append(ap)
        seq.append({"take": t["id"], "frases": fr, "apoio": ap})
    p1, p2 = dominant_colors(an)
    hit = memory.brand_for(job_name)
    if hit:
        p1, p2 = hit[1].get("primaria", p1), hit[1].get("secundaria", p2)
    cards = []
    kept = [(t, f) for (t, f) in allf if f["id"] in keep]
    if kept:
        f0 = kept[0][1]
        cards.append(_card("titulo", f0, f0["words"][0]["w"], titulo=job_name.upper()))
    rules = [(r"gr[aá]tis", "carimbo", "GRÁTIS"), (r"compre", "carimbo", None), (r"zero", "selos", None),
             (r"novo|lançamento", "pilula", "NOVIDADE")]
    for t, f in kept[1:]:
        txt = f["texto"].lower()
        for pat, tipo, label in rules:
            m = re.search(pat, txt)
            if not m:
                continue
            w = next((w["w"] for w in f["words"] if re.search(pat, w["w"].lower())), f["words"][0]["w"])
            if tipo == "selos":
                itens = [("ZERO " + x.upper()) for x in re.findall(r"zero\s+(\w+)", txt)]
                cards.append(_card("selos", f, w, itens=itens))
            elif tipo == "carimbo" and label is None:
                cards.append(_card("carimbo", f, w, titulo=" ".join(f["texto"].upper().split()[:4]).strip(".,!")))
            else:
                cards.append(_card(tipo, f, w, pilula=label, titulo=label if tipo == "carimbo" else ""))
            break
    ordem = [fid for x in seq for fid in x["frases"]]
    txt = {f["id"]: f["texto"] for t in takes for f in t["frases"]}
    prio = []
    for i, fid in enumerate(ordem):
        if i == 0:
            nivel = "abertura"
        elif i == len(ordem) - 1:
            nivel = "cta"
        elif len(txt.get(fid, "").split()) <= 3:
            nivel = "conectivo"
        else:
            nivel = "principal"
        prio.append({"frase": fid, "nivel": nivel})
    # palavras fortes do modo offline: a palavra mais longa de cada frase mantida,
    # que é o palpite razoável sem nenhum entendimento do texto
    fortes = []
    for t, f in kept:
        cand = sorted((w["w"] for w in f["words"]), key=lambda w: -len(w))
        if cand and len(cand[0]) >= 5:
            fortes.append({"frase": f["id"], "palavra": cand[0]})
    return {"produto": job_name, "loja": "", "paleta": {"primaria": p1, "secundaria": p2}, "sequencia": seq,
            "cards": cards, "prioridades": prio, "palavras_fortes": fortes,
            "correcoes": [], "removidos": removed,
            "observacoes": "Plano gerado por regras locais (modo offline). Revise os cards.",
            "_origem": {"fonte": "offline", "tokens": 0}}


def _card(tipo, f, palavra, pilula="", titulo="", itens=None):
    itens = itens or []
    return {"tipo": tipo, "frase": f["id"], "palavra": palavra, "pilula": pilula, "titulo": titulo,
            "destaque": "", "itens": itens, "palavras_itens": [""] * len(itens), "ate_frase": ""}
