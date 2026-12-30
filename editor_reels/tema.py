"""Tema claro e escuro da interface, com o contraste conferido.

Cada tema é um dicionário de papéis, não de cores soltas: "fundo", "painel",
"texto", "apagado". A interface pede o papel e nunca um código de cor, então
trocar de tema é trocar este dicionário.

As duas paletas passam no contraste mínimo da WCAG (4,5:1) para todo texto que
a pessoa precisa ler. A função `conferir()` mede isso de verdade — é ela que
decidiu os tons, não o olho. Texto de controle desligado fica de fora, como a
própria norma permite, e o mesmo vale para o que é só desenho — risco de aba,
bolinha de passo —, que a norma mede em 3:1.

Um tom de acento não serve para as duas coisas: escuro o bastante para o texto
branco do botão passar, ele escurece demais para ser lido como letra. Por isso
há "acento" (preenchimento) e "acento_texto" (quando o acento é a letra).
"""
from __future__ import annotations

import json
from pathlib import Path

from . import config

ARQ = config.DATA_DIR / "preferencias.json"
PADRAO = "escuro"

TEMAS: dict[str, dict[str, str]] = {
    "escuro": {
        "fundo": "#121418",        # a janela
        "painel": "#191c22",       # lateral e conteúdo
        "cartao": "#21252d",       # campos, linhas, faixa de números
        "risco": "#2d323c",        # divisórias
        "texto": "#eef0f3",
        "apagado": "#8b93a1",      # rótulos e ajuda
        "acento": "#d6304a",       # preenchimento da ação principal e do passo de agora
        "acento_texto": "#f06b78",  # o acento quando ele mesmo é a letra
        "acento_sobre": "#c0263d",
        "acento_off": "#43222a",
        "no_acento": "#ffffff",    # texto em cima do acento
        "ok": "#36c07a",
        "aviso": "#e8a33d",
        "botao": "#2b313b",
        "botao_sobre": "#39404c",
        "botao_off": "#1d2127",
        "desligado": "#737b88",    # texto de controle desligado
        "selecao": "#334055",
        "cabecalho": "#242932",    # cabeçalho de tabela
        "trilho": "#23272e",       # fundo da barra de progresso
        "balao": "#2b313b",        # fundo da dica
        "balao_texto": "#eef0f3",
        "anel": "#ffffff",         # contorno do tema de cor escolhido
    },
    "claro": {
        "fundo": "#f1f3f5",
        "painel": "#ffffff",
        "cartao": "#e9ecf0",
        "risco": "#d7dbe1",
        "texto": "#15171c",
        "apagado": "#565d69",
        "acento": "#c11f36",
        "acento_texto": "#c11f36",
        "acento_sobre": "#a4172c",
        "acento_off": "#eccdd2",
        "no_acento": "#ffffff",
        "ok": "#0f6e43",
        "aviso": "#7d5100",
        "botao": "#e2e5ea",
        "botao_sobre": "#d3d8df",
        "botao_off": "#e2e6eb",   # mais escuro que o painel: desligado ainda é um botão
        "desligado": "#8d939e",
        "selecao": "#c8d8f0",
        "cabecalho": "#e4e7ec",
        "trilho": "#dde1e7",
        "balao": "#23272e",       # a dica é escura nos dois temas, para flutuar
        "balao_texto": "#f1f3f5",
        "anel": "#15171c",
    },
}


# ------------------------------------------------------------------ contraste
def _lum(hexa: str) -> float:
    """Luminância relativa, como a WCAG define."""
    h = hexa.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    f = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]


def contraste(a: str, b: str) -> float:
    """Razão de contraste entre duas cores, de 1 (igual) a 21 (preto e branco)."""
    la, lb = _lum(a), _lum(b)
    claro, escuro = max(la, lb), min(la, lb)
    return (claro + 0.05) / (escuro + 0.05)


# o que a pessoa precisa ler, e sobre o quê
PARES = [
    ("texto", "fundo"), ("texto", "painel"), ("texto", "cartao"),
    ("apagado", "fundo"), ("apagado", "painel"), ("apagado", "cartao"),
    ("no_acento", "acento"), ("ok", "painel"), ("ok", "cartao"),
    ("aviso", "painel"), ("aviso", "cartao"),
    ("texto", "botao"), ("texto", "selecao"), ("apagado", "cabecalho"),
    ("balao_texto", "balao"),
    ("acento_texto", "fundo"), ("acento_texto", "painel"), ("acento_texto", "cartao"),
]
MINIMO = 4.5


def conferir() -> list[tuple[str, str, str, float, bool]]:
    """Mede cada par que vira texto na tela. Devolve (tema, frente, fundo, razão, passa)."""
    out = []
    for nome, p in TEMAS.items():
        for frente, fundo in PARES:
            r = contraste(p[frente], p[fundo])
            out.append((nome, frente, fundo, round(r, 2), r >= MINIMO))
    return out


# ------------------------------------------------------------------ preferência
def atual() -> str:
    """O tema escolhido neste computador. Fica em dados/, fora do Git."""
    try:
        nome = json.loads(ARQ.read_text(encoding="utf-8")).get("tema")
    except Exception:
        nome = None
    return nome if nome in TEMAS else PADRAO


def salvar(nome: str) -> str:
    if nome not in TEMAS:
        raise ValueError(f"tema desconhecido: {nome}")
    try:
        prefs = json.loads(ARQ.read_text(encoding="utf-8"))
    except Exception:
        prefs = {}
    prefs["tema"] = nome
    ARQ.parent.mkdir(parents=True, exist_ok=True)
    ARQ.write_text(json.dumps(prefs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return nome


# ------------------------------------------------------------------ outras preferências
# Moram no mesmo arquivo do tema: é uma preferência de máquina, como ele.
def pref(chave: str, padrao=None):
    try:
        return json.loads(ARQ.read_text(encoding="utf-8")).get(chave, padrao)
    except Exception:
        return padrao


def gravar_pref(chave: str, valor) -> None:
    try:
        prefs = json.loads(ARQ.read_text(encoding="utf-8"))
    except Exception:
        prefs = {}
    prefs[chave] = valor
    ARQ.parent.mkdir(parents=True, exist_ok=True)
    ARQ.write_text(json.dumps(prefs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cores(nome: str | None = None) -> dict[str, str]:
    return dict(TEMAS[nome or atual()])
