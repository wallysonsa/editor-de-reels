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

CARD_TYPES = ["titulo", "pilula", "carimbo", "equacao", "selos", "chips", "destaque", "cta", "cartela"]
# Os únicos tipos que o acabamento documentário aceita (o resto vira cartela).
CARD_TYPES_DOC = ["cartela"]

_str = {"type": "string"}
_arr = {"type": "array", "items": {"type": "string"}}
PLAN_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["produto", "loja", "paleta", "sequencia", "cards", "prioridades", "correcoes",
                 "removidos", "observacoes", "lentos"],
    "properties": {
        "produto": _str, "loja": _str, "observacoes": _str,
        # apoios que mostram o momento emotivo e entram em câmera lenta (só no documentário)
        "lentos": _arr,
        "paleta": {"type": "object", "additionalProperties": False, "required": ["primaria", "secundaria"],
                   "properties": {"primaria": _str, "secundaria": _str}},
        "sequencia": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["take", "frases", "apoio"],
            "properties": {"take": _str, "frases": _arr, "apoio": _str}}},
        "cards": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["tipo", "frase", "palavra", "pilula", "titulo", "subtitulo", "destaque",
                         "itens", "palavras_itens", "ate_frase"],
            "properties": {"tipo": {"type": "string", "enum": CARD_TYPES}, "frase": _str, "palavra": _str,
                           "pilula": _str, "titulo": _str, "subtitulo": _str, "destaque": _str,
                           "itens": _arr, "palavras_itens": _arr, "ate_frase": _str}}},
        "prioridades": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["frase", "nivel"],
            "properties": {"frase": _str, "nivel": {"type": "string",
                           "enum": ["abertura", "principal", "secundario", "conectivo", "repeticao", "cta"]}}}},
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

CARDS (motion graphics, sem legenda; o produto é o protagonista; harmônico e sem exagero):
- tipos: titulo (pilula pequena + titulo grande itálico; "destaque" = palavra do título na cor da marca), pilula (só a pílula), carimbo (titulo em estilo carimbo, 1-3 palavras), equacao (2 itens com "+" no meio, ex.: ["2 DISPLAYS","+1 GRÁTIS"]), selos (selos circulares, ex.: ["ZERO AÇÚCAR","ZERO LACTOSE"]), chips (pilula + lista de itens, ex.: ativos da fórmula/benefícios), destaque (selo inclinado com seta, ex.: "MAIOR ABSORÇÃO"), cta (pilula com a loja + titulo + itens[0] opcional como pílula extra).
- Cada card entra SINCRONIZADO com a palavra falada: "frase" = id da frase, "palavra" = a palavra exata (como transcrita) onde o card entra. "palavras_itens" = para cada item, a palavra (da mesma frase ou da frase seguinte) em que ele entra ("" = entra junto com o card).
- "ate_frase" = id da frase em cujo fim o card sai ("" = sai no fim da própria frase). Nunca dois cards principais ao mesmo tempo.
- Abertura: titulo com produto/campanha (+ pilula da loja/marca). Fechamento: cta com a loja, se ela for citada.
- Textos curtos, CAIXA ALTA, sem emoji. Corrija nos cards erros de transcrição de nomes e ingredientes; registre cada correção em "correcoes" (errado como transcrito -> certo). As correções também entram na LEGENDA queimada no vídeo, então: o "certo" vai escrito como deve aparecer na tela (acentuado, maiúsculas só onde a marca usa, ex.: "NutriMax") e o "errado" pode ter várias palavras ("nutri maxi"). Corrija todo nome de marca ou produto errado na transcrição, mesmo que não vire card. Se não tiver certeza de um nome, deixe-o fora do card e explique em "observacoes".
- Média de 1 card a cada 3-5 s. Narrações sobre B-roll também ganham cards.

COPY DOS CARDS (é aqui que o vídeo prende ou perde quem está passando o dedo):
- O card ACRESCENTA, nunca repete. Se o texto do card é o que está sendo dito naquele segundo, ele não está fazendo nada: a legenda já diz. Ponha o que a fala deixou implícito — o número, o prazo, a consequência, o nome do ativo.
- 1 a 4 palavras. Mais que isso vira parágrafo, e ninguém lê parágrafo em vídeo vertical. Sem ponto final.
- Abertura é gancho, não crachá. "PRONUTRI" é um crachá; "30G DE PROTEÍNA" é um gancho. Quem está passando o dedo não conhece a marca e não para por causa dela — para pelo que ganha, pelo número, pela promessa ou pela tensão. O nome da marca cabe na pílula pequena, não no título.
- Número cru ganha de adjetivo: "ABSORVE 2X MAIS" > "ALTA ABSORÇÃO". "EM 15 DIAS" > "RÁPIDO". Se o material dá um número, ele vira card.
- Verbo no imperativo ou no presente; nada de gerúndio nem de "nós oferecemos".
- Proibidos por serem vazios: QUALIDADE, EXCELÊNCIA, O MELHOR, INOVAÇÃO, SOLUÇÃO COMPLETA, VEM CONFERIR, NÃO PERCA. Só use palavra dessas se ela vier com um número ou um prazo ao lado.
- Não invente dado que o material não disse. Na dúvida entre um card fraco e nenhum card, fique sem card: tela limpa é melhor que tela com encheção.

PRIORIDADES: classifique em "prioridades" TODA frase que você manteve na sequência, com o nível:
- "abertura" (o gancho inicial), "principal" (o argumento que vende), "cta" (a chamada final) — essas NUNCA são cortadas;
- "secundario" (benefício de apoio, informação que o vídeo sobrevive sem), "conectivo" (ligação sem conteúdo), "repeticao" (repete o que já foi dito).
É por essa lista que o programa encurta o vídeo quando passa do limite de tempo.

PALETA: hex tirados da embalagem/marca (miniaturas). primaria = cor forte da marca, secundaria = tom mais escuro dela.
Responda só com o JSON do esquema."""


DOC = """

TIPO: EVENTO. Esqueça o vídeo de produto: aqui a protagonista é a história do dia, não a mercadoria. Pode ser ação social, institucional, inauguração, feira, workshop, aula, confraternização, bastidor. Material típico: alguém falando para a câmera e uma pasta de B-roll e fotos do dia. Leia o que os takes mostram e conte AQUILO: não force um roteiro que o material não tem, e não invente papéis (marca, instituição, patrocinador) que ninguém diz no áudio.

ORDEM: a que o material entrega. Em geral: a cena que situa o evento -> as falas na ordem que faz sentido -> o momento mais forte perto do fim -> a fala de encerramento, se houver. A vinheta da logo o programa põe sozinho no fim; não crie card para ela.
- Junte toda a fala de uma mesma pessoa num bloco só quando ela tiver abertura e fecho: fica mais natural do que espalhar.
- NUNCA corte uma fala no meio para caber no tempo. Se a fala é boa, ela fica inteira — o programa remove só os silêncios. Em "removidos" entram apenas tropeço, falso começo e frase repetida; depoimento bom nunca é cortado por tamanho.
- Procure a cena forte escondida num take de apoio (alguém recitando, cantando, agradecendo): se houver fala boa ali, use-a.

CARDS: use SOMENTE o tipo "cartela" — barra fina na cor da marca + "titulo" discreto no canto superior esquerdo, com "subtitulo" opcional (caixa alta, 2 a 4 palavras). NÃO use pilula, carimbo, selos, equacao, chips, destaque nem cta: pílula colorida e título em itálico gigante não combinam com documentário.
- No máximo 5 cartelas em 100 s (uma a cada ~20 s), sempre sincronizadas com a palavra falada: identificação da marca e da ação, o local, a chamada de ação e o fecho.
- Nunca escreva o nome das pessoas numa cartela, nem cargo, nem ano.

"lentos": liste os apoios (A1, A2...) que mostram o momento emotivo — abraço, mãos, dança, close de rosto, criança, entrega — e que devem entrar em câmera lenta. Só os emotivos; deixe [] se nenhum for.

PRIORIDADES: a fala de quem viveu o evento e o momento humano são "principal". Nunca marque um depoimento como "secundario" ou "repeticao" para encurtar o vídeo.

PALETA: a cor que domina o dia (camiseta, logo, material, ambiente). Ela pinta a barra da cartela e o fundo da vinheta final — escolha um tom que funcione atrás de uma logo branca."""


def system_prompt(est: dict | None = None) -> str:
    """O prompt base + o ritmo escolhido nos botões."""
    est = est or estilo.resolver([])
    if est["id"] == "dinamico":
        extra = (f"\n\nRITMO: dinâmico. O vídeo tem de caber em {est['dur_max']:.0f} SEGUNDOS no total "
                 "(o programa corta as pausas, mas o texto precisa caber). Monte a sequência já dentro "
                 "disso: escolha as frases mais fortes, corte repetição e conectivo, e deixe 1 card a "
                 "cada 2-4 s. Mantenha abertura, argumento principal e CTA.")
    else:
        extra = ("\n\nRITMO: padrão. Sem limite de duração; mantenha o vídeo enxuto, com 1 card a cada 3-5 s.")
    if est.get("doc"):
        extra += DOC
    elif est.get("tipo") == "evento":
        extra += ("\n\nTIPO: evento (recap). Ordem cronológica dos takes, o momento é o protagonista; "
                  "cards mais curtos e menos frequentes.")
    return SYSTEM + extra


def _compact_input(job_name: str, an: dict) -> str:
    lines = [f"VÍDEO: {job_name}"]
    hit = memory.brand_for(job_name)
    if hit:
        lines.append(f"MARCA CONHECIDA: {hit[0]} paleta {hit[1].get('primaria')} / {hit[1].get('secundaria')} (use esta)")
    licao = memory.resumo_para_prompt()
    if licao:
        lines.append(licao)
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


# ------------------------------------------------------------------ estilo sem áudio
# Aqui não há texto: o Claude decide só a ORDEM dos clipes (que é o storytelling),
# quais merecem um tempo a mais, qual entra em câmera lenta e o texto da cartela.
PLAN_SCHEMA_MUDO = {
    "type": "object", "additionalProperties": False,
    # Sem cartela e sem vinheta, não há onde um título ou uma cor entrarem: pedi-los seria
    # gastar token para jogar a resposta fora. A cor, se um card for escrito depois na aba
    # Cards, sai dos próprios clipes (dominant_colors), que é de onde ela deve sair.
    "required": ["ordem", "destaques", "lentos", "fora", "observacoes"],
    "properties": {
        "ordem": _arr,                 # ids na ordem em que entram (T1, A2, ...)
        "observacoes": _str,
        "destaques": _arr,             # clipes que ganham um tempo a mais na tela
        "lentos": _arr,                # clipes que entram em câmera lenta
        "fora": _arr,                  # clipes que não entram (tremido, repetido, escuro)
    },
}

SISTEMA_MUDO = """Você monta a ordem de um Reels vertical 9:16 SEM ÁUDIO e SEM LEGENDA: só imagem, cortes rápidos, zoom e transições. A trilha entra depois, fora do programa. Ninguém vai ler nem ouvir nada — a história tem de ser contada pela sequência das imagens.

Você recebe a lista dos clipes (id, arquivo, duração) e uma folha com uma miniatura rotulada de cada um. Olhe as miniaturas: é delas que sai a ordem.

ORDEM: é o trabalho principal. Abra com o plano que situa o lugar (o mais aberto, o que mostra onde a coisa acontece), siga variando o enquadramento — aberto, médio, detalhe — para dois clipes seguidos nunca parecerem o mesmo, e guarde para o fim a imagem mais forte (gente junta, resultado pronto, rosto, abraço, entrega). Repetição de enquadramento cansa em 2 segundos; alternar é o que dá ritmo.

"destaques": os 1 a 3 clipes que merecem um tempo a mais na tela (a imagem que vale ser vista). "lentos": os que ficam melhores em câmera lenta — movimento, gente, emoção; deixe [] se nenhum. "fora": clipe tremido, escuro, repetido ou que não acrescenta — só use quando sobrar material.

Não há texto na tela, nem cartela, nem logo, nem trilha: a ordem é tudo o que você entrega. "observacoes": uma linha sobre a história que a sequência conta."""


def plan_mudo_claude(job_dir: Path, job_name: str, an: dict, log=print,
                     est: dict | None = None) -> dict:
    """Ordem e cartela decididas pelo Claude, olhando as miniaturas dos clipes."""
    caminho, detalhe = conta.resolver()
    if caminho == "offline":
        raise RuntimeError(f"Claude não disponível: {detalhe}.")
    pecas = timeline_clipes(an)
    linhas = [f"TRABALHO: {job_name}", f"{len(pecas)} clipes, sem áudio aproveitável:"]
    for c in pecas:
        linhas.append(f"- {c['id']} · {c['arquivo']} · {c['dur']:.1f}s")
    if est and est.get("dur_max"):
        linhas.append(f"O vídeo tem de caber em {est['dur_max']:.0f} s no total: "
                      "corte os clipes que menos acrescentam em \"fora\".")
    linhas.append("Devolva a ordem de TODOS os clipes que entram, usando os ids acima.")
    prompt = "\n".join(linhas)
    sheet = an.get("apoios_sheet")
    (job_dir / "analise" / "prompt.txt").write_text(prompt, encoding="utf-8")
    t0 = time.time()
    log(f"Pedindo a ordem dos clipes ao Claude ({conta.descrever()})...")
    if caminho == "api":
        bruto, tokens = _plano_via_api(detalhe, prompt, sheet, est, job_dir,
                                       schema=PLAN_SCHEMA_MUDO, sistema=SISTEMA_MUDO)
    else:
        bruto, tokens = _plano_via_claude_code(detalhe, prompt, sheet, est, job_dir,
                                               schema=PLAN_SCHEMA_MUDO, sistema=SISTEMA_MUDO)
    plan = plan_mudo(job_name, an, est)
    plan.update(_ordem_valida(bruto, pecas, log))
    pal = bruto.get("paleta") or {}
    if _hex_ok(pal.get("primaria")) and _hex_ok(pal.get("secundaria")):
        plan["paleta"] = {"primaria": pal["primaria"], "secundaria": pal["secundaria"]}
    # no Sem áudio o plan_mudo já devolve sem cartela, e é para continuar assim
    if plan["cards"]:
        plan["cards"][0]["titulo"] = (bruto.get("titulo") or "").strip() or nome_limpo(job_name)
        plan["cards"][0]["subtitulo"] = (bruto.get("subtitulo") or "").strip()
        if not (bruto.get("titulo") or "").strip():
            plan["cards"] = []      # o Claude não soube o que escrever: melhor sem cartela
    plan["observacoes"] = (bruto.get("observacoes") or "").strip() or plan["observacoes"]
    plan["_origem"] = {"fonte": caminho, "modelo": config.CLAUDE_MODEL, "tokens": tokens,
                       "segundos": round(time.time() - t0, 1)}
    log(f"Ordem recebida ({tokens:,} tokens, {time.time() - t0:.0f}s).".replace(",", "."))
    return plan


def _hex_ok(v) -> bool:
    return isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v.strip() or "") is not None


def _ordem_valida(bruto: dict, pecas: list[dict], log=lambda m: None) -> dict:
    """Confere a ordem que veio do Claude: só ids que existem, sem repetir, sem perder clipe.

    Um id inventado ou um clipe esquecido não pode derrubar a montagem — o que sobra
    volta para o fim, na ordem da pasta, e o usuário vê isso no relatório.
    """
    validos = [c["id"] for c in pecas]
    fora = [i for i in (bruto.get("fora") or []) if i in validos]
    ordem, vistos = [], set()
    for i in bruto.get("ordem") or []:
        if i in validos and i not in vistos and i not in fora:
            ordem.append(i)
            vistos.add(i)
    sobra = [i for i in validos if i not in vistos and i not in fora]
    if sobra:
        log(f"O Claude não citou {len(sobra)} clipe(s): entraram no fim, na ordem da pasta.")
        ordem += sobra
    if not ordem:                     # resposta inútil: fica a ordem da pasta
        ordem, fora = validos, []
    return {"ordem": ordem, "fora": fora,
            "destaques": [i for i in (bruto.get("destaques") or []) if i in ordem],
            "lentos": [i for i in (bruto.get("lentos") or []) if i in ordem]}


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
                           job_dir: Path, schema: dict | None = None,
                           sistema: str | None = None) -> tuple[dict, int]:
    """Caminho da assinatura: o Claude Code logado nesta máquina."""
    tools = []
    if sheet:
        prompt += f"\n\nAntes de decidir, leia a imagem com as miniaturas: {sheet}"
        tools = ["Read"]
    (job_dir / "analise" / "prompt.txt").write_text(prompt, encoding="utf-8")
    cmd = [exe, "-p", "--model", config.CLAUDE_MODEL,
           "--system-prompt", sistema or system_prompt(est),
           "--tools", ",".join(tools) if tools else "", "--strict-mcp-config", "--disable-slash-commands",
           "--setting-sources", "", "--no-session-persistence", "--exclude-dynamic-system-prompt-sections",
           "--output-format", "json", "--json-schema", json.dumps(schema or PLAN_SCHEMA)]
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
                   job_dir: Path, schema: dict | None = None,
                   sistema: str | None = None) -> tuple[dict, int]:
    """Caminho da chave: a Messages API, com o esquema do plano garantido pela própria API."""
    import anthropic

    conteudo: list[dict] = []
    if sheet and Path(sheet).exists():
        imagem = base64.standard_b64encode(Path(sheet).read_bytes()).decode("ascii")
        conteudo.append({"type": "image", "source": {"type": "base64",
                                                     "media_type": "image/jpeg", "data": imagem}})
        prompt += "\n\nAs miniaturas rotuladas estão na imagem anexada."
    conteudo.append({"type": "text", "text": prompt})

    cliente = anthropic.Anthropic(api_key=chave, timeout=900.0, max_retries=2)
    r = cliente.messages.create(
        model=config.CLAUDE_MODEL,
        max_tokens=16000,
        system=sistema or system_prompt(est),
        output_config={"effort": "high",
                       "format": {"type": "json_schema", "schema": schema or PLAN_SCHEMA}},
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


# ------------------------------------------------------------------ acabamento do tipo
def normalizar(plan: dict, est: dict | None = None, log=lambda m: None) -> dict:
    """Ajusta o plano ao acabamento do estilo, venha ele do Claude ou das regras locais.

    No documentário só existe cartela: pílula, carimbo e selo viram cartela em vez de
    serem descartados — o texto que o plano escolheu continua valendo, só muda o desenho.
    """
    plan.setdefault("lentos", [])
    if not (est or {}).get("doc"):
        return plan
    trocados = 0
    novos = []
    for c in plan.get("cards", []):
        if c.get("tipo") not in CARD_TYPES_DOC:
            titulo = c.get("titulo") or c.get("pilula") or (c.get("itens") or [""])[0]
            sub = c.get("subtitulo") or (c.get("pilula") if c.get("titulo") else "")
            if not str(titulo).strip():
                continue
            c = {**c, "tipo": "cartela", "titulo": titulo, "subtitulo": sub,
                 "pilula": "", "destaque": "", "itens": [], "palavras_itens": []}
            trocados += 1
        novos.append(c)
    plan["cards"] = novos
    if trocados:
        log(f"Documentário: {trocados} card(s) de produto viraram cartela.")
    return plan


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


# ---------------------------------------------------------------- copy dos cards
# Palavras que ocupam a tela sem dizer nada. Sem um número ou um prazo do lado, um
# card feito só delas é tela gasta: quem está passando o dedo não para por "qualidade".
VAZIAS = {"qualidade", "excelencia", "excelência", "melhor", "inovacao", "inovação",
          "solucao", "solução", "completa", "completo", "confira", "conferir", "perca",
          "incrivel", "incrível", "otimo", "ótimo", "top", "demais", "muito", "bem"}
# artigos, preposições e muletas: nunca são o miolo de um carimbo
FRACAS = {"a", "o", "as", "os", "um", "uma", "de", "do", "da", "dos", "das", "em", "no",
          "na", "nos", "nas", "por", "para", "pra", "com", "sem", "que", "e", "ou", "se",
          "ja", "já", "aqui", "ai", "aí", "la", "lá", "voce", "você", "gente", "entao",
          "então", "tipo", "assim", "ta", "tá", "eh", "é", "ser", "esta", "está", "isso",
          "esse", "essa", "este", "esta", "mais", "mas", "tambem", "também", "tem",
          "temos", "aqui", "ali", "agora", "hoje", "olha", "ó", "pessoal", "galera"}


def _palavras(texto: str) -> list[str]:
    return [w for w in re.findall(r"[\wÀ-ÿ%+\-]+", texto or "") if w]


def nome_limpo(nome: str) -> str:
    """O nome da pasta virando título só quando ele ainda é um nome.

    A pasta costuma ser "drive-download-20261207T132435Z-1-001" ou
    "Infinity Labs - ProNutri". A primeira não é título de nada; a segunda tem um
    cliente e um produto, e o produto é o que interessa na tela.
    """
    n = (nome or "").strip()
    if re.fullmatch(r"[\w\-]*(download|drive|video|videos|brutos|takes|novo|pasta)[\w\-]*", n, re.I) \
            or re.search(r"\d{8}T\d{6}", n):
        return ""
    if " - " in n:
        n = n.split(" - ")[-1].strip()
    return " ".join(n.upper().split())[:28]


def _forte(texto: str, n: int = 3) -> str:
    """As n palavras com peso da frase, para um carimbo.

    Pegar as primeiras palavras da frase dava carimbo de "E ENTÃO A GENTE": o começo
    de uma fala é quase sempre muleta. O que vale é o que sobra depois de tirá-las.
    """
    ws, vistas = [], set()
    for w in _palavras(texto):
        if w.lower() in FRACAS or w.lower() in vistas:
            continue
        vistas.add(w.lower())
        ws.append(w)
    # a ORDEM é a da fala. Pôr o número na frente lia "30 TEM WHEY": trocar palavra de
    # lugar inventa uma frase que ninguém disse, e na tela isso soa a erro.
    return " ".join(ws[:n]).upper().strip(".,!?;:") or " ".join(_palavras(texto)[:n]).upper()


def _gancho(f: dict) -> str:
    """A pílula pequena da cartela de abertura: um número da fala, se houver."""
    for w in _palavras(f.get("texto", "")):
        if re.search(r"\d", w):
            return w.upper()[:14]
    return ""


def plan_offline(job_name: str, an: dict, est: dict | None = None) -> dict:
    takes = an["takes"]
    allf = [(t, f) for t in takes for f in t["frases"]]
    removed, keep = [], set()
    for i, (t, f) in enumerate(allf):
        later = [g for (_, g) in allf[i + 1:i + 6]]
        if any(_sim(f["texto"], g["texto"]) > 0.78 for g in later) or len(f["texto"].split()) < 2 and f["e"] - f["s"] < 0.5:
            removed.append({"frase": f["id"], "motivo": "repetida mais adiante ou fragmento"})
        elif memory.corta_abertura(f["texto"]):
            # aprendido com os seus ajustes: você tira quase toda frase que começa assim
            removed.append({"frase": f["id"], "motivo": "começo que você costuma cortar"})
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
    doc = bool((est or {}).get("doc"))
    if kept:
        f0 = kept[0][1]
        tipo0 = "cartela" if doc else "titulo"
        if not memory.card_rejeitado(tipo0):
            cards.append(_card(tipo0, f0, f0["words"][0]["w"], titulo=nome_limpo(job_name),
                               pilula=_gancho(f0)))
    # No Evento o modo offline fica só na cartela de abertura: carimbo de "GRÁTIS"
    # e selo de "ZERO AÇÚCAR" não têm o que fazer num vídeo de evento.
    rules = [] if doc else [
        (r"gr[aá]tis", "carimbo", "GRÁTIS"), (r"compre", "carimbo", None), (r"zero", "selos", None),
        (r"novo|lançamento", "pilula", "NOVIDADE")]
    # o que você apaga em quase todo vídeo nem chega a ser gerado
    rules = [r for r in rules if not memory.card_rejeitado(r[1])]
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
                cards.append(_card("carimbo", f, w, titulo=_forte(f["texto"], 3)))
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
    return {"produto": job_name, "loja": "", "paleta": {"primaria": p1, "secundaria": p2}, "sequencia": seq,
            "cards": cards, "prioridades": prio, "correcoes": [], "removidos": removed, "lentos": [],
            "observacoes": "Plano gerado por regras locais (modo offline). Revise os cards.",
            "_origem": {"fonte": "offline", "tokens": 0}}


def timeline_clipes(an: dict) -> list[dict]:
    """Atalho para timeline.clipes sem import circular no topo do módulo."""
    from . import timeline
    return timeline.clipes(an)


def plan_mudo(job_name: str, an: dict, est: dict | None = None) -> dict:
    """Plano de um evento sem fala: não há o que o Claude decida sobre um texto que não existe.

    A ordem é a dos arquivos e a única cartela é a de abertura, com o nome da pasta —
    o usuário troca o texto na aba Cards. A paleta sai das cores dos próprios clipes.
    """
    p1, p2 = dominant_colors(an) if an.get("apoios") else config.PALETA_NEUTRA
    hit = memory.brand_for(job_name)
    if hit:
        p1, p2 = hit[1].get("primaria", p1), hit[1].get("secundaria", p2)
    abertura = {"tipo": "cartela", "frase": "", "palavra": "", "pilula": "",
                "titulo": job_name, "subtitulo": "", "destaque": "", "itens": [],
                "palavras_itens": [], "ate_frase": "", "t": 0.8}
    ids = [c["id"] for c in timeline_clipes(an)]
    # No Sem áudio não nasce cartela nenhuma: o que se pediu ali é o corte, e só. Cada
    # cartela custa ~100 capturas de tela do Chromium (uma por quadro, 1080x1920 com
    # transparência) e depois uma sobreposição no vídeo -- minutos de espera por um texto
    # que ninguém pediu. Quem quiser uma escreve na aba Cards, e aí ela entra normalmente.
    sem_audio = bool((est or {}).get("sem_audio"))
    return {"produto": job_name, "loja": "", "paleta": {"primaria": p1, "secundaria": p2},
            "sequencia": [], "cards": [] if sem_audio else [abertura],
            "prioridades": [], "correcoes": [],
            "removidos": [], "lentos": [], "mudo": True,
            "ordem": ids, "fora": [], "destaques": [],
            "observacoes": ("Compilado sem fala: os clipes em ordem. Sem trilha, sem legenda e "
                            "sem cartela — ponha a música na pós. Se quiser uma cartela, "
                            "escreva na aba Cards." if sem_audio else
                            "Nenhuma fala foi reconhecida nos arquivos, então o vídeo saiu como "
                            "compilado: os clipes em ordem, com o som do ambiente. Troque o texto "
                            "da cartela na aba Cards."),
            "_origem": {"fonte": "compilado sem fala", "tokens": 0}}


def _card(tipo, f, palavra, pilula="", titulo="", itens=None, subtitulo=""):
    itens = itens or []
    c = {"tipo": tipo, "frase": f["id"], "palavra": palavra, "pilula": pilula, "titulo": titulo,
         "subtitulo": subtitulo, "destaque": "", "itens": itens,
         "palavras_itens": [""] * len(itens), "ate_frase": ""}
    # se você já moveu este tipo de card para o mesmo lugar várias vezes, ele nasce lá.
    # Continua sendo "pos" do card (escolha de um trabalho), só que preenchida pela
    # memória desta máquina em vez de ficar no código.
    pos = memory.pos_preferida(tipo)
    if pos:
        c["pos"] = dict(pos)
    return c
