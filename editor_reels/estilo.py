"""Estilo do vídeo: o que os botões Produto / Evento / Dinâmico até 45 s significam.

A escolha vira um dicionário de parâmetros que o corte, os cards e os sons usam.
Fica salvo em `trabalhos/<nome>/estilo.json`, então reabrir um trabalho traz o
mesmo ritmo de antes.
"""
from __future__ import annotations

from pathlib import Path

from . import config, media

ARQ = "estilo.json"
OPCOES = [
    ("produto", "Produto", "cortes limpos e motion graphics no padrão aprovado"),
    ("evento", "Evento", "acabamento documentário: cartelas sóbrias, apoio longo e vinheta da logo"),
    ("mudo", "Sem áudio", "só o corte: clipes curtos com zoom e transição, sem som, sem "
                          "legenda, sem cartela e sem logo — a trilha você põe no CapCut"),
    ("dinamico", "Dinâmico até 45 s", "ritmo rápido, no máximo 45 segundos"),
    ("cortado", "Corte rápido", "cadência medida nos Reels de referência: plano de ~2 s, "
                                "pausa nenhuma sobrevive, zoom alternando — já vem com a "
                                "legenda dinâmica"),
]

# Os três acabamentos se excluem entre si; o ritmo soma com qualquer um deles.
TIPOS = ("produto", "evento", "mudo")
# Os ritmos também se excluem entre si: nenhum marcado = "padrao".
RITMOS = ("dinamico", "cortado")


# O que vale quando nem o ritmo nem o tipo dizem nada. Assim o resto do programa
# lê sempre est["cor"], est["som"]... sem precisar saber qual estilo está ligado.
PADROES = {
    "doc": False,                 # acabamento documentário (cartela, grade, vinheta)
    "cor": None,                  # None = config.COLOR_FILTER
    "som": None,                  # None = config.SOM_LIGADO
    "loudnorm_estatico": False,
    "vinheta": False,
    "lento": None,                # fator de câmera lenta nos apoios emotivos
    "cartela": None,
    "legenda": {},
    "mudo": False,                # monta como compilado, sem olhar a transcrição
    "sem_audio": False,           # entrega sem trilha
    "transicao": 0.0,             # dissolve entre clipes (só no compilado)
    "zoom": None,                 # push-in / pull-out de cada clipe
    "zoom_fala": 1.08,            # quanto o enquadramento fecha ao trocar, no take em câmera
    "preset_legenda": None,       # preset que este ritmo sugere (o usuário ainda manda)
    "clipe_dur": None,            # (mín., máx.) de cada clipe na montagem rápida
}


def resolver(selecao) -> dict:
    """Combinação marcada -> parâmetros efetivos. Dinâmico soma com Produto ou Evento.

    Três camadas, nesta ordem: os padrões acima, o RITMO (padrão / dinâmico / corte
    rápido) e o TIPO (produto / evento). O tipo entra por cima porque é ele que define o
    acabamento; só o limite de duração continua sendo do ritmo.
    """
    sel = [s for s, _, _ in OPCOES if s in set(selecao or [])]
    rid = next((r for r in RITMOS if r in sel), "padrao")
    tipo = next((t for t in TIPOS if t in sel), "produto")
    base = {**PADROES, **config.ESTILOS[rid]}
    dur_max = base.get("dur_max")
    base.update(config.TIPOS.get(tipo, {}))
    base["dur_max"] = dur_max
    base["cor"] = base["cor"] or config.COLOR_FILTER
    base["som"] = config.SOM_LIGADO if base["som"] is None else (base["som"] and config.SOM_LIGADO)
    base.update({"pre_roll": base.get("pre_roll", config.PRE_ROLL),
                 "post_roll": base.get("post_roll", config.POST_ROLL),
                 "audio_fade": base.get("audio_fade", config.AUDIO_FADE),
                 "broll_cut_dur": base.get("broll_cut_dur", config.BROLL_CUT_DUR),
                 "broll_cut_inicio": base.get("broll_cut_inicio", config.BROLL_CUT_INICIO),
                 "broll_cut_fim": base.get("broll_cut_fim", config.BROLL_CUT_FIM),
                 "broll_cut_min_take": base.get("broll_cut_min_take", config.BROLL_CUT_MIN_TAKE),
                 "id": rid, "tipo": tipo, "selecao": sel or ["produto"]})
    return base


def padrao(tipo_detectado: str = "produto") -> dict:
    """Pré-seleção quando o usuário ainda não escolheu: o tipo que o programa detectou."""
    return resolver([tipo_detectado if tipo_detectado in TIPOS else "produto"])


def descricao(est: dict) -> str:
    nomes = [n for s, n, _ in OPCOES if s in est.get("selecao", [])]
    txt = " + ".join(nomes) or est["nome"]
    if est.get("dur_max"):
        txt += f" · corte até {est['dur_max']:.0f} s"
    return txt


def load(job_dir: Path) -> dict | None:
    p = Path(job_dir) / ARQ
    if not p.exists():
        return None
    try:
        return resolver(media.load_json(p).get("selecao"))
    except Exception:
        return None


def save(job_dir: Path, est: dict):
    media.save_json({"selecao": est.get("selecao", ["produto"]), "id": est.get("id"),
                     "tipo": est.get("tipo"), "dur_max": est.get("dur_max")},
                    Path(job_dir) / ARQ)
