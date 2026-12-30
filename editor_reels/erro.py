"""Relatório de erro: o que deu errado, num texto que dá para ler e mandar.

Duas coisas valem mais que o resto aqui:

**O relatório é anonimizado antes de aparecer na tela.** O registro do programa está
cheio de nome de pasta e de arquivo do cliente — "Infinity Labs - ProNutri\\take3.mp4"
diz quem é o cliente, o que ele vende e quando gravou. Nada disso ajuda a achar o
defeito, e sair da máquina de quem usa sem a pessoa saber seria quebra de confiança.
Então todo caminho que NÃO é do próprio programa vira "<arquivo .mp4>", e o nome de
usuário do Windows some junto.

**A pessoa vê exatamente o que vai sair.** A tela mostra o texto final, inteiro, e ela
pode apagar o que quiser antes de mandar. Nada é enviado sozinho, nem em segundo plano.
"""
from __future__ import annotations

import json
import platform
import re
import sys
import traceback
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from . import config, versao

PASTA = config.DATA_DIR / "erros"
LIMITE_REGISTRO = 60        # últimas linhas do registro que entram
SUPORTE = config.DATA_DIR / "suporte.json"


# --------------------------------------------------------------- para onde vai
def destino() -> dict:
    """Para onde o relatório pode ir. Fica em dados/suporte.json, fora do Git.

    É um arquivo e não uma constante no código de propósito: e-mail cravado num
    repositório público vira alvo de robô de spam em questão de dias.
    """
    base = {"email": "", "endpoint": "", "assunto": "Editor de Reels — relatório de erro"}
    try:
        if SUPORTE.exists():
            base.update(json.loads(SUPORTE.read_text(encoding="utf-8")))
    except Exception:
        pass
    return base


# --------------------------------------------------------------- anonimização
def _raizes_do_programa() -> list[str]:
    """Pastas cujos caminhos PODEM aparecer: são do programa, não do cliente."""
    r = {str(Path(sys.prefix)), str(Path(config.APP_DIR))}
    try:
        r.add(str(Path(__file__).resolve().parent.parent))
    except Exception:
        pass
    return [x.lower() for x in r if x]


# O caminho pode ter ESPAÇO: "Documents\\Infinity Labs - ProNutri" é o caso comum,
# não a exceção. Um padrão que parasse no primeiro espaço cobriria "...\\Infinity" e
# deixaria "Labs - ProNutri" na tela — ou seja, deixaria passar exatamente o nome do
# cliente, que é o que este módulo existe para não deixar sair. Então ele vai até o fim
# da linha e engole o que vier junto; perder um pedaço de frase do registro é barato,
# vazar o nome do cliente não é. Para não comer a explicação do erro, para no ":" seguido
# de espaço, que nome de arquivo do Windows não pode ter.
# O caminho pode ter ESPAÇO: "Documents\\Infinity Labs - ProNutri" é o caso comum, não
# a exceção. Um padrão que parasse no primeiro espaço cobriria "...\\Infinity" e deixaria
# "Labs - ProNutri" na tela — ou seja, deixaria passar exatamente o nome do cliente, que é
# o que este módulo existe para não deixar sair. Então ele vai até o fim da linha. Para
# não comer a explicação do erro junto, para no ":" seguido de espaço — nome de arquivo do
# Windows não pode ter ":", então ali a frase já recomeçou.
_CAMINHO = re.compile(r"[A-Za-z]:\\(?:[^\n\"'<>|?*:]|:(?!\s))*")
_EXT = re.compile(r"\.([A-Za-z0-9]{2,4})(?=[\s\\]|$)")


def _rotulo(c: str) -> str:
    """Como um caminho de material aparece no relatório: o tipo do arquivo, e só.

    A extensão fica porque ela é defeito, não cliente: "não abri um .mov" e "não abri
    um .mp4" são bugs diferentes. O nome, não.
    """
    ext = _EXT.findall(c)
    return f"<arquivo .{ext[-1]}>" if ext else "<pasta>"


def anonimizar(texto: str) -> str:
    """Tira da mensagem o que é material de cliente, deixando o que é defeito."""
    if not texto:
        return ""
    raizes = _raizes_do_programa()

    def troca(m: re.Match) -> str:
        c = m.group(0).rstrip(" .,;")
        # caminho do próprio programa fica: é ele que diz em que linha quebrou
        if any(c.lower().startswith(r) for r in raizes):
            return c
        return _rotulo(c)

    texto = _CAMINHO.sub(troca, texto)
    # rede: pastas que se sabe serem de material, para formatos que o padrão não pegue
    for raiz in (config.JOBS_DIR, Path.home() / "Videos"):
        try:
            texto = re.sub(re.escape(str(raiz)) + r"[^\n\"'<>|?*]*", troca, texto, flags=re.I)
        except Exception:
            pass
    # o nome de usuário do Windows aparece em lugares que não são caminho
    try:
        user = Path.home().name
        if len(user) > 2:
            # com borda: o usuário "User" mora dentro de "Users", e sem isso o
            # caminho do próprio programa virava "C:\\<usuario>s\\<usuario>"
            texto = re.sub(rf"(?<![A-Za-z]){re.escape(user)}(?![A-Za-z])",
                           "<usuario>", texto, flags=re.I)
    except Exception:
        pass
    return texto


# --------------------------------------------------------------- o relatório
def montar(exc: BaseException | None = None, etapa: str = "", registro: list[str] | None = None,
           est: dict | None = None, extra: str = "") -> str:
    """O texto que a pessoa vê e manda. Já anonimizado."""
    L = [f"Editor de Reels {versao.CODIGO} (runtime mínimo {versao.RUNTIME_MINIMO})",
         f"Windows {platform.release()} {platform.version()} · Python {platform.python_version()}",
         f"Quando: {datetime.now():%d/%m/%Y %H:%M}"]
    if etapa:
        L.append(f"Etapa: {etapa}")
    if est:
        L.append(f"Estilo: {', '.join(est.get('selecao') or []) or 'padrão'}")
    if extra.strip():
        L += ["", "O QUE EU ESTAVA FAZENDO", extra.strip()]
    if exc is not None:
        L += ["", "ERRO", f"{type(exc).__name__}: {exc}", "",
              "ONDE", "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).rstrip()]
    linhas = [l.rstrip() for l in (registro or []) if l.strip()]
    if linhas:
        L += ["", f"REGISTRO (últimas {min(len(linhas), LIMITE_REGISTRO)} linhas)"]
        L += linhas[-LIMITE_REGISTRO:]
    return anonimizar("\n".join(L))


def salvar(texto: str) -> Path:
    PASTA.mkdir(parents=True, exist_ok=True)
    p = PASTA / f"erro-{datetime.now():%Y%m%d-%H%M%S}.txt"
    p.write_text(texto, encoding="utf-8")
    return p


# --------------------------------------------------------------- enviar
def por_email(texto: str, caminho: Path | None = None) -> str:
    """Abre o programa de e-mail da pessoa já preenchido. Quem aperta enviar é ela.

    O mailto do Windows trunca lá pelos 2 000 caracteres, e não leva anexo. Então
    o corpo é o começo do relatório e o arquivo inteiro fica ao lado, para anexar.
    """
    d = destino()
    if not d["email"]:
        raise RuntimeError(
            "Ainda não há um endereço de suporte configurado neste programa.\n\n"
            "Use \u201cCopiar\u201d ou \u201cSalvar e abrir a pasta\u201d e mande o arquivo "
            "por onde preferir.")
    corpo = texto if len(texto) < 1500 else texto[:1500] + "\n\n[...] o relatório inteiro está em " \
                                                           f"{caminho.name if caminho else 'anexo'}"
    url = "mailto:" + urllib.parse.quote(d["email"]) + "?" + urllib.parse.urlencode(
        {"subject": d["assunto"], "body": corpo}, quote_via=urllib.parse.quote)
    return url


def por_http(texto: str, timeout: float = 15.0) -> str:
    """Manda direto, quando houver um endereço configurado. Sem chave nenhuma no programa."""
    d = destino()
    if not d["endpoint"]:
        raise RuntimeError("Não há um endereço de envio configurado neste programa.")
    dados = json.dumps({"versao": versao.CODIGO, "relatorio": texto}).encode("utf-8")
    req = urllib.request.Request(d["endpoint"], data=dados,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status >= 300:
            raise RuntimeError(f"O servidor respondeu {r.status}.")
    return "enviado"


def tem_envio_direto() -> bool:
    return bool(destino()["endpoint"])


def tem_email() -> bool:
    return bool(destino()["email"])
