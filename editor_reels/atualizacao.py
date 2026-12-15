"""Procura, baixa e instala uma versão nova do código do editor.

Só o código viaja (360 KB): o runtime pesado fica como está. Se a versão nova precisar
de uma biblioteca que este .exe não tem, o programa diz que é preciso baixar o
instalador novo em vez de atualizar por aqui.

Nada é baixado sem o usuário mandar, e só dos endereços do próprio repositório.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

import arranque

from . import versao

HOSTS_PERMITIDOS = ("raw.githubusercontent.com", "codeload.github.com", "github.com")
MANIFESTO = f"https://raw.githubusercontent.com/{versao.REPO}/{versao.RAMO}/empacotar/versao.json"
ZIP_PADRAO = f"https://codeload.github.com/{versao.REPO}/zip/refs/heads/{versao.RAMO}"
CODIGO_DIR = arranque.app_dir() / "codigo"


def _apagar(p: Path) -> None:
    """Apaga uma camada de código, mesmo marcada como somente leitura.

    O Windows nega apagar arquivo ou pasta com o atributo ReadOnly, e antivírus,
    backup e cópia de pasta marcada assim deixam a camada nesse estado. Sem isto a
    atualização morria com "Acesso negado" na mão de quem usa.
    """
    if not p.exists():
        return
    for f in list(p.rglob("*")) + [p]:
        try:
            os.chmod(f, stat.S_IWRITE)
        except OSError:
            pass
    shutil.rmtree(p, ignore_errors=True)
    if p.exists():
        raise RuntimeError(f"Não deu para apagar {p.name}. Feche o programa e tente de novo.")


def _partes(v: str) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split("."))
    except Exception:
        return (0,)


def _host_ok(url: str) -> bool:
    from urllib.parse import urlparse
    return urlparse(url).scheme == "https" and urlparse(url).hostname in HOSTS_PERMITIDOS


def _baixar(url: str, destino: Path, timeout: int = 120) -> None:
    if not _host_ok(url):
        raise RuntimeError(f"Endereço não permitido: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "editor-de-reels"})
    with urllib.request.urlopen(req, timeout=timeout) as r, open(destino, "wb") as f:
        shutil.copyfileobj(r, f)


def instalada() -> str:
    """A versão do código que está rodando agora."""
    return versao.CODIGO


def baixada() -> str:
    """A versão mais nova que já está em disco — pode não ser a que está rodando."""
    camadas = arranque.camadas()
    return camadas[0][0] if camadas else instalada()


def pendente() -> str:
    """Versão já baixada que só entra quando o programa abrir de novo ("" se não há).

    Sem isto, quem instalava e não reiniciava via o programa continuar na versão
    velha e oferecer a mesma atualização de novo, baixa após baixa, parecendo que a
    atualização não funciona.
    """
    b = baixada()
    return b if _partes(b) > _partes(instalada()) else ""


def modo_desenvolvimento() -> bool:
    """True quando o programa roda do código-fonte, dentro de um clone do Git.

    Nesse caso o código que roda é o do próprio clone. Baixar uma camada por cima
    esconderia o que ainda não foi enviado para o GitHub, então aqui a atualização
    é um `git pull`, não um download. Quem usa o programa instalado nunca cai neste
    caso: no .exe não existe pasta .git.
    """
    return not bool(getattr(sys, "frozen", False)) and (arranque.pacote_dir() / ".git").exists()


def reiniciar() -> None:
    """Abre o programa de novo, já na versão nova, e deixa este processo sair.

    Quem fecha a janela é quem chama: aqui só nasce o processo novo, desligado
    deste, para ele não morrer junto quando este terminar.
    """
    base = arranque.pacote_dir()
    if getattr(sys, "frozen", False):
        cmd = [sys.executable]
    else:
        entrada = base / "EditorReels.py"
        if not entrada.exists():
            raise RuntimeError(f"Não achei o {entrada.name} para abrir o programa de novo.")
        cmd = [sys.executable, str(entrada)]
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(cmd, cwd=str(base), close_fds=True, creationflags=flags)


# ------------------------------------------------------------------ procurar
def verificar(timeout: int = 15) -> dict | None:
    """Devolve o manifesto da versão nova, ou None se já está na mais nova.

    Levanta exceção só quando não deu para checar (sem internet, repositório fora).
    """
    if not _host_ok(MANIFESTO):
        raise RuntimeError("Endereço do manifesto inválido.")
    # O raw.githubusercontent serve o manifesto com max-age=300: durante uns cinco
    # minutos depois de uma publicação, o cache ainda entrega a versão anterior e o
    # programa responde "você já está na mais nova". O carimbo de tempo na URL e os
    # cabeçalhos de no-cache fazem a checagem olhar sempre o arquivo de agora.
    url = f"{MANIFESTO}?t={int(time.time())}"
    req = urllib.request.Request(url, headers={"User-Agent": "editor-de-reels",
                                               "Cache-Control": "no-cache",
                                               "Pragma": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        info = json.loads(r.read().decode("utf-8"))

    nova = str(info.get("codigo", "0"))
    # compara com a mais nova que existe no computador, não só com a que está rodando:
    # uma camada baixada e ainda não ativa já é essa versão
    if _partes(nova) <= max(_partes(instalada()), _partes(baixada())):
        return None
    info["codigo"] = nova
    info.setdefault("runtime_minimo", "1.0.0")
    info.setdefault("zip", ZIP_PADRAO)
    info["serve"] = _partes(info["runtime_minimo"]) <= _partes(arranque.versao_runtime())
    return info


# ------------------------------------------------------------------ instalar
def instalar(info: dict, log=print) -> str:
    """Baixa e instala a camada de código. Devolve a versão instalada."""
    if not info.get("serve", True):
        raise RuntimeError(
            f"A versão {info['codigo']} precisa do instalador {info['runtime_minimo']} ou mais "
            f"novo (este é o {arranque.versao_runtime()}). Baixe o instalador novo.")

    CODIGO_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=str(CODIGO_DIR)) as tmp:
        tmp = Path(tmp)
        pacote = tmp / "codigo.zip"
        log("Baixando a atualização...")
        _baixar(info["zip"], pacote)

        log("Instalando...")
        with zipfile.ZipFile(pacote) as z:
            membros = [n for n in z.namelist()
                       if "/editor_reels/" in n and not n.endswith("/")
                       and ".." not in n and not n.startswith("/")]
            if not any(n.endswith("/editor_reels/__init__.py") for n in membros):
                raise RuntimeError("O pacote baixado não tem o código do editor.")
            extraido = tmp / "x"
            z.extractall(extraido, members=membros)

        origem = next(p.parent for p in extraido.rglob("editor_reels/__init__.py"))
        # Quem manda é o código que veio, não o manifesto: o zip também passa por cache,
        # e instalar código velho numa pasta com nome novo deixaria o programa rodando a
        # versão antiga e oferecendo a atualização para sempre.
        baixada = _codigo_do_pacote(origem / "versao.py")
        if baixada and _partes(baixada) < _partes(str(info["codigo"])):
            raise RuntimeError(
                f"O GitHub ainda está entregando a versão {baixada}, não a {info['codigo']} "
                "(a cópia em cache dura alguns minutos). Espere um minuto e clique em "
                "Checar atualizações de novo.")
        if baixada:
            info["codigo"] = baixada
        alvo = CODIGO_DIR / str(info["codigo"])
        _apagar(alvo)
        alvo.mkdir(parents=True)
        shutil.move(str(origem), str(alvo / "editor_reels"))
        (alvo / "versao.json").write_text(
            json.dumps({"codigo": info["codigo"], "runtime_minimo": info["runtime_minimo"]},
                       ensure_ascii=False, indent=2), encoding="utf-8")

    _limpar_antigas(manter=2)
    log(f"Versão {info['codigo']} instalada. Feche e abra o programa para usá-la.")
    return str(info["codigo"])


def _codigo_do_pacote(versao_py: Path) -> str:
    """A versão escrita no código que acabou de ser baixado ("" se não der para ler).

    Procura a atribuição, não qualquer linha que comece com CODIGO: a primeira
    assim é a do docstring do versao.py ("CODIGO — sobe a cada mudança..."), que
    não tem aspas nenhuma.
    """
    import re
    try:
        m = re.search(r'^CODIGO\s*=\s*"([^"]+)"', versao_py.read_text(encoding="utf-8"), re.M)
        return m.group(1) if m else ""
    except Exception:
        return ""


def _limpar_antigas(manter: int = 2) -> None:
    camadas = sorted((d for d in CODIGO_DIR.iterdir() if d.is_dir()),
                     key=lambda d: _partes(d.name), reverse=True)
    for d in camadas[manter:]:
        try:
            _apagar(d)
        except RuntimeError:
            pass   # camada velha presa: não é motivo para falhar a atualização


def voltar_anterior() -> str:
    """Remove a camada ativa e volta para a anterior (ou para a embutida no .exe)."""
    camadas = arranque.camadas()
    if not camadas:
        return "embutida"
    _apagar(camadas[0][1])
    restantes = arranque.camadas()
    return restantes[0][0] if restantes else "embutida"
