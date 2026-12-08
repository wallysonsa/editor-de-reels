"""Como este computador fala com o Claude.

São dois caminhos, e cada pessoa usa o seu:

  "assinatura" — o Claude Code instalado na máquina E logado na conta da própria
                 pessoa. Consome a assinatura dela (Pro/Max). Nada para digitar aqui.
                 Atenção: estar instalado não basta. O app do Claude guarda a conta
                 dele num lugar que um programa de fora não lê, então um CLI que
                 nunca recebeu login responde "Not logged in". Por isso este módulo
                 confere o login antes de escolher este caminho, e a função entrar()
                 oferece o login oficial num clique.
  "api"        — a chave da API da própria pessoa (console.anthropic.com), guardada
                 criptografada neste Windows. Consome os tokens dela, por uso.

Sem nenhum dos dois o programa ainda edita: cai no modo offline (plano por regras,
zero tokens). Ninguém usa a conta de ninguém: o que não está nesta máquina não existe.
"""
from __future__ import annotations

import base64
import ctypes
import json
import os
import subprocess
import tempfile
from ctypes import wintypes
from pathlib import Path

from . import config

ARQUIVO = config.APP_DIR / "conta.json"
MODOS = ("auto", "assinatura", "api", "offline")

# ------------------------------------------------------------------ cofre do Windows
# A chave é guardada com DPAPI: só este usuário, neste Windows, consegue abrir de volta.
# Copiar o conta.json para outro computador não serve de nada.


class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _crypt32():
    return ctypes.WinDLL("crypt32.dll"), ctypes.WinDLL("kernel32.dll")


def _guardar(texto: str) -> str:
    """Texto -> blob DPAPI em base64 (prefixo 'dpapi:'). Fallback: base64 puro."""
    try:
        crypt32, kernel32 = _crypt32()
        dados = texto.encode("utf-8")
        buf = ctypes.create_string_buffer(dados, len(dados))
        entrada = _BLOB(len(dados), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        saida = _BLOB()
        ok = crypt32.CryptProtectData(ctypes.byref(entrada), None, None, None, None, 0,
                                      ctypes.byref(saida))
        if not ok:
            raise OSError("CryptProtectData falhou")
        try:
            bruto = ctypes.string_at(saida.pbData, saida.cbData)
        finally:
            kernel32.LocalFree(saida.pbData)
        return "dpapi:" + base64.b64encode(bruto).decode("ascii")
    except Exception:
        return "b64:" + base64.b64encode(texto.encode("utf-8")).decode("ascii")


def _abrir(guardado: str) -> str:
    if not guardado:
        return ""
    if guardado.startswith("b64:"):
        return base64.b64decode(guardado[4:]).decode("utf-8")
    if not guardado.startswith("dpapi:"):
        return guardado          # formato antigo/manual: aceita como está
    try:
        crypt32, kernel32 = _crypt32()
        bruto = base64.b64decode(guardado[6:])
        buf = ctypes.create_string_buffer(bruto, len(bruto))
        entrada = _BLOB(len(bruto), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        saida = _BLOB()
        ok = crypt32.CryptUnprotectData(ctypes.byref(entrada), None, None, None, None, 0,
                                        ctypes.byref(saida))
        if not ok:
            return ""
        try:
            return ctypes.string_at(saida.pbData, saida.cbData).decode("utf-8")
        finally:
            kernel32.LocalFree(saida.pbData)
    except Exception:
        return ""


# ------------------------------------------------------------------ o arquivo da conta
def ler() -> dict:
    try:
        d = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    return {"modo": d.get("modo", "auto"), "chave_guardada": d.get("chave", "")}


def salvar(modo: str = "auto", chave: str | None = None) -> None:
    """modo: auto | assinatura | api | offline. chave=None mantém a atual, "" apaga."""
    if modo not in MODOS:
        raise ValueError(f"modo inválido: {modo}")
    atual = ler()
    guardada = atual["chave_guardada"]
    if chave is not None:
        guardada = _guardar(chave.strip()) if chave.strip() else ""
    ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
    ARQUIVO.write_text(json.dumps({"modo": modo, "chave": guardada}, ensure_ascii=False, indent=2),
                       encoding="utf-8")


def chave_api() -> str:
    """A chave desta máquina: a guardada aqui, ou a variável de ambiente."""
    k = _abrir(ler()["chave_guardada"])
    return k or os.environ.get("ANTHROPIC_API_KEY", "").strip()


def tem_assinatura() -> bool:
    return config.find_claude() is not None


# ------------------------------------------------------------------ qual caminho usar
def cli_logado(exe: str, timeout: int = 25) -> bool | None:
    """Este Claude Code está logado? True, False, ou None quando não deu para saber.

    Usa `claude auth status`, que não gasta token nenhum. Sem esta checagem o
    programa escolhia um CLI sem login e só descobria no meio do pedido do plano,
    com um erro que não explicava nada a quem usa.
    """
    try:
        r = subprocess.run([exe, "auth", "status"], capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        txt = r.stdout.decode("utf-8", "replace")
        i, j = txt.find("{"), txt.rfind("}")
        if i < 0 or j <= i:
            return None          # versão antiga do CLI, sem `auth status`
        return bool(json.loads(txt[i:j + 1]).get("loggedIn"))
    except Exception:
        return None


# O app do Claude e o Claude Code são coisas diferentes: instalar o app não deixa um
# claude.exe onde config.claude_candidatos() procura — ele só provisiona o CLI depois
# de aberto e logado, e nem sempre. Por isso o link aqui é o do Claude Code, não o do
# app, e existe instalar_claude_code() para resolver sem a pessoa sair do programa.
URL_CLAUDE_CODE = "https://docs.claude.com/en/docs/claude-code/setup"

# Instalador oficial da Anthropic para Windows. Deixa o claude.exe em
# %USERPROFILE%\.local\bin, que é o terceiro lugar que config.claude_candidatos() olha.
INSTALADOR_CLAUDE_CODE = "https://claude.ai/install.cmd"


class FaltaClaudeCode(RuntimeError):
    """Não há Claude Code nesta máquina — caso que instalar_claude_code() resolve.

    É uma classe separada para a interface poder oferecer a instalação em vez de só
    mostrar o erro: todo o resto continua tratando como RuntimeError.
    """


def instalar_claude_code(timeout: int = 1800) -> str:
    """Instala o Claude Code nesta máquina. Devolve o caminho do claude.exe.

    Roda o instalador oficial da Anthropic numa janela própria, para quem está
    usando ver o progresso em vez de encarar um programa parado. Bloqueia até a
    janela fechar, então quem chama precisa estar fora da interface.

    Levanta RuntimeError se terminar sem deixar um claude.exe utilizável.
    """
    if os.name != "nt":
        raise RuntimeError("A instalação automática só funciona no Windows. "
                           f"Instale à mão: {URL_CLAUDE_CODE}")
    destino = Path(tempfile.gettempdir()) / "claude-code-install.cmd"
    linha = f'curl -fsSL {INSTALADOR_CLAUDE_CODE} -o "{destino}" && "{destino}"'
    try:
        subprocess.run(["cmd", "/c", linha], timeout=timeout,
                       creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    except subprocess.TimeoutExpired:
        raise RuntimeError("A instalação do Claude Code demorou demais e foi "
                           "interrompida. Tente de novo com a internet livre.")
    except OSError as e:
        raise RuntimeError(f"Não deu para rodar o instalador do Claude Code: {e}")
    finally:
        try:
            destino.unlink()
        except OSError:
            pass
    exe = config.find_claude()
    if not exe:
        raise RuntimeError("O instalador rodou, mas o Claude Code não apareceu nesta "
                           "máquina. Feche e abra o programa; se continuar assim, "
                           f"instale à mão: {URL_CLAUDE_CODE}")
    return exe


def entrar(ao_terminar=None) -> str:
    """Abre o login da assinatura Claude, na conta de quem está no computador.

    Roda `claude auth login --claudeai`, que é o login oficial: abre o navegador na
    página da Anthropic, a pessoa entra na conta DELA, e a credencial fica guardada
    nesta máquina pelo próprio Claude Code. Este programa nunca vê senha nem token.

    Precisa de janela própria: o login mostra um endereço e espera a confirmação.
    Devolve o exe usado, ou levanta erro se não há Claude Code nesta máquina.
    """
    cands = config.claude_candidatos()
    if not cands:
        raise FaltaClaudeCode(
            "O Claude Code não está nesta máquina. Ele é um programa à parte do app "
            "do Claude, e é dele que o editor precisa para usar a sua assinatura.")
    exe = cands[0]
    subprocess.Popen([exe, "auth", "login", "--claudeai"],
                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    if ao_terminar:
        ao_terminar(exe)
    return exe


def sair() -> bool:
    """Desconecta a assinatura desta máquina (`claude auth logout`)."""
    for exe in config.claude_candidatos():
        if cli_logado(exe) is True:
            try:
                subprocess.run([exe, "auth", "logout"], capture_output=True, timeout=60,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                return True
            except Exception:
                return False
    return False


def _assinatura() -> tuple[str, str] | None:
    """O primeiro Claude Code utilizável: (exe, aviso). None se todos estão sem login."""
    incerto = None
    for exe in config.claude_candidatos():
        estado = cli_logado(exe)
        if estado is True:
            return exe, ""
        if estado is None and incerto is None:
            incerto = exe       # não deu para confirmar: tenta, melhor que desistir
    return (incerto, "login não confirmado") if incerto else None


def resolver() -> tuple[str, str]:
    """Devolve (caminho, detalhe): ("assinatura", exe) | ("api", chave) | ("offline", motivo)."""
    modo = ler()["modo"]

    if modo == "offline":
        return "offline", "escolhido nas configurações"

    if modo == "assinatura":
        if not config.claude_candidatos():
            return "offline", "Claude Code não está instalado"
        a = _assinatura()
        return ("assinatura", a[0]) if a else (
            "offline", "a sua conta Claude não está conectada "
                       "(use o botão Entrar na minha conta Claude)")

    if modo == "api":
        k = chave_api()
        return ("api", k) if k else ("offline", "nenhuma chave da API cadastrada")

    # auto: a assinatura tem preferência (já está paga), depois a chave
    a = _assinatura()
    if a:
        return "assinatura", a[0]
    k = chave_api()
    if k:
        return "api", k
    if config.claude_candidatos():
        return "offline", ("a sua conta Claude não está conectada: abra Minha conta "
                           "e clique em Entrar na minha conta Claude")
    return "offline", "sem Claude Code e sem chave da API"


def descrever() -> str:
    """Uma linha para a interface mostrar."""
    caminho, detalhe = resolver()
    if caminho == "assinatura":
        return "Claude Code (assinatura desta máquina)"
    if caminho == "api":
        return f"Chave da API ({detalhe[:7]}…{detalhe[-4:]})" if len(detalhe) > 14 else "Chave da API"
    return f"Offline — {detalhe}"


def testar(chave: str = "") -> tuple[bool, str]:
    """Faz a menor chamada possível para confirmar que a chave funciona."""
    chave = (chave or chave_api()).strip()
    if not chave:
        return False, "Nenhuma chave informada."
    try:
        import anthropic
    except ImportError:
        return False, "A biblioteca anthropic não está instalada neste programa."
    try:
        # models.list valida a chave sem gastar nenhum token
        cliente = anthropic.Anthropic(api_key=chave, max_retries=1, timeout=30.0)
        modelos = {m.id for m in cliente.models.list(limit=50)}
        if modelos and config.CLAUDE_MODEL not in modelos:
            return True, (f"Chave válida, mas esta conta não lista o {config.CLAUDE_MODEL}. "
                          "O plano pode falhar; confira o acesso ao modelo no console.")
        return True, "Chave válida — a conta respondeu (sem gastar tokens)."
    except Exception as e:
        nome = type(e).__name__
        if "Authentication" in nome:
            return False, "Chave recusada. Confira se copiou inteira, começando com sk-ant-."
        if "PermissionDenied" in nome:
            return False, "Chave sem permissão para este modelo."
        if "RateLimit" in nome:
            return False, "A conta está sem crédito ou no limite de uso."
        if "Connection" in nome or "Timeout" in nome:
            return False, "Sem resposta da internet. Confira a conexão."
        return False, f"{nome}: {str(e)[:200]}"
