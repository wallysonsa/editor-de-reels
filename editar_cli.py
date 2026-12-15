"""Ponto de entrada sem janela do Editor de Reels.

Roda o mesmo pipeline da interface (scan -> analyze -> make_plan ->
build_timeline -> render -> verify -> report -> deliver) sem abrir nada, e vai
gravando o progresso num JSON. É assim que o MOVA Office (a Bia) aciona o
programa e acompanha de fora.

A interface gráfica não muda: este arquivo é novo e não é importado por ela.

    python editar_cli.py <pasta-de-brutos> [--trabalho NOME] [--offline]
                         [--tipo produto|evento|mudo|dinamico] [--entregar DEST]

--offline faz o plano sem o Claude (zero tokens), para teste.
O arquivo de status fica em `trabalhos/<NOME>/status.json` quando --trabalho é
passado; sem ele, na própria pasta do trabalho.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import arranque

# O console do Windows abre em cp1252, que nao cobre tudo (a seta U+2192, por exemplo).
# Sem isto, um caractere fora da tabela derruba o programa inteiro com
# UnicodeEncodeError no meio de um print - ja aconteceu com o autoteste.
for _fluxo in (sys.stdout, sys.stderr):
    try:
        _fluxo.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError, OSError):
        pass          # sem console (modo janela) ou fluxo que nao aceita: segue

arranque.ativar()          # mesma camada de código que a interface usa

from editor_reels import config
from editor_reels.pipeline import Job

# etapa -> fração de progresso quando ela COMEÇA
ETAPAS = {
    "na-fila": 0.0,
    "analisando": 0.05,
    "planejando": 0.35,
    "montando": 0.45,
    "renderizando": 0.55,
    "verificando": 0.85,
    "concluido": 1.0,
    "erro": 1.0,
}


class Status:
    """Escrita atômica do status: o leitor nunca pega um JSON pela metade."""

    def __init__(self, arquivo: Path):
        self.arquivo = arquivo
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        self.inicio = time.time()
        self.dados = {
            "etapa": "na-fila",
            "progresso": 0.0,
            "erro": None,
            "video_final": None,
            "relatorio": None,
            "tokens": None,
            "duracao_ms": None,
            "mensagem": "",
            "pasta_trabalho": None,
        }
        self.gravar()

    def gravar(self):
        self.dados["duracao_ms"] = int((time.time() - self.inicio) * 1000)
        tmp = self.arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.dados, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.arquivo)

    def etapa(self, nome: str, mensagem: str = ""):
        self.dados["etapa"] = nome
        self.dados["progresso"] = ETAPAS.get(nome, self.dados["progresso"])
        if mensagem:
            self.dados["mensagem"] = mensagem
        self.gravar()

    def progresso(self, mensagem: str, fracao: float):
        """Encaixado no callback do Job, sem bagunçar a escala das etapas."""
        if mensagem:
            self.dados["mensagem"] = mensagem
        if isinstance(fracao, (int, float)) and 0 <= fracao <= 1:
            self.dados["progresso"] = max(self.dados["progresso"], float(fracao))
        self.gravar()

    def falhar(self, erro: str):
        self.dados["etapa"] = "erro"
        self.dados["erro"] = erro
        self.dados["progresso"] = 1.0
        self.gravar()


def diagnostico() -> int:
    """Imprime o que esta instalação encontrou. É a primeira coisa a pedir no suporte."""
    from editor_reels import conta, versao

    camadas = arranque.camadas()
    if camadas:
        camada, pasta = camadas[0]
    else:
        camada = "embutida"
        pasta = (arranque.pacote_dir() / "codigo_base" if arranque.congelado()
                 else arranque.pacote_dir())
    linhas = [
        ("código", f"{versao.CODIGO} (camada: {camada})"),
        ("instalador", arranque.versao_runtime()),
        ("código vindo de", str(pasta)),
        ("dados e trabalhos", str(config.APP_DIR)),
        ("ffmpeg", config.FFMPEG),
        ("ffprobe", config.FFPROBE),
        ("chromium", config.CHROME),
        ("modelo whisper", config.whisper_path(config.WHISPER_MODEL)),
        ("conta do claude", conta.descrever()),
    ]
    largura = max(len(k) for k, _ in linhas)
    print("Editor de Reels — diagnóstico\n")
    for chave, valor in linhas:
        print(f"  {chave.ljust(largura)} : {valor}")
    return 0


def autoteste() -> int:
    """Exercita de verdade cada peça do programa nesta instalação.

    É o teste que vale depois de empacotar: o que costuma faltar num .exe não é o
    código, são as DLLs do Whisper e o driver do navegador. Aqui tudo roda uma vez.
    """
    import tempfile
    import traceback

    from editor_reels import media

    resultados: list[tuple[str, bool, str]] = []

    def checar(nome, fn):
        try:
            detalhe = fn() or "ok"
            resultados.append((nome, True, str(detalhe)))
        except Exception as e:
            linha = traceback.format_exc(limit=2).strip().splitlines()[-1]
            resultados.append((nome, False, f"{type(e).__name__}: {str(e)[:120]} | {linha[:120]}"))

    tmp = Path(tempfile.mkdtemp(prefix="editor-autoteste-"))

    def t_ffmpeg():
        r = media.run([config.FFMPEG, "-hide_banner", "-version"], capture_output=True)
        return r.stdout.decode("utf-8", "replace").splitlines()[0][:60]

    def t_ffprobe():
        media.run([config.FFPROBE, "-hide_banner", "-version"], capture_output=True)
        return "responde"

    def t_numpy_cv2():
        """Exercita o que o programa realmente pede do OpenCV, não só o import.

        O classificador de rosto é o ponto fraco: ele é aberto por um caminho de dados
        (cv2.data.haarcascades) que o empacotador não segue sozinho. Já veio faltando
        uma vez, e o programa quebrava em todo take com apresentador.
        """
        import cv2
        import numpy as np
        img = np.zeros((120, 120, 3), dtype=np.uint8)
        cv2.resize(img, (8, 8))

        # cores dominantes: o mesmo kmeans do planner
        amostra = np.float32(np.random.RandomState(0).randint(0, 255, (200, 3)))
        cv2.kmeans(amostra, 3, None,
                   (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 1.0),
                   3, cv2.KMEANS_PP_CENTERS)

        # detecção de rosto: o arquivo tem de estar no pacote E carregar
        arq = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        if not Path(arq).exists():
            raise FileNotFoundError(f"classificador de rosto não embutido: {arq}")
        c = cv2.CascadeClassifier(arq)
        if c.empty():
            raise RuntimeError(f"classificador de rosto não carregou: {arq}")
        c.detectMultiScale(cv2.cvtColor(img, cv2.COLOR_RGB2GRAY), 1.1, 5, minSize=(60, 60))
        return f"cv2 {cv2.__version__}, numpy {np.__version__}, kmeans + rosto + resize"

    def t_whisper():
        # mesmo caminho do programa: o áudio é decodificado pelo ffmpeg e entra como
        # array (analysis.transcribe faz load_wav antes de chamar o modelo)
        from editor_reels import analysis
        wav = tmp / "tom.wav"
        media.run([config.FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                   "-i", "sine=frequency=220:duration=1", "-ar", "16000", "-ac", "1", str(wav)])
        audio, sr = media.load_wav(wav)
        modelo = analysis.whisper(config.WHISPER_MODEL_CHECK)
        list(modelo.transcribe(audio, language="pt", beam_size=1)[0])
        return f"modelo {config.WHISPER_MODEL_CHECK} carregou e rodou ({sr} Hz, {len(audio)} amostras)"

    def t_whisper_medium():
        caminho = config.whisper_path(config.WHISPER_MODEL)
        if not Path(caminho).is_dir():
            raise FileNotFoundError(f"modelo {config.WHISPER_MODEL} não está embutido")
        tamanho = (Path(caminho) / "model.bin").stat().st_size / 1e9
        return f"{config.WHISPER_MODEL} presente ({tamanho:.1f} GB)"

    def t_chromium():
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            br = p.chromium.launch(executable_path=config.CHROME, args=["--no-sandbox"])
            pg = br.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
            pg.goto((config.ASSETS_DIR / "motion.html").as_uri())
            card = {"tipo": "titulo", "pilula": "TESTE", "titulo": "AUTOTESTE", "destaque": "",
                    "itens": [], "itens_t": [], "t0": 0.0, "t1": 1.0,
                    "area": {"anchor": "top", "y": 130, "maxh": 700}}
            pg.evaluate("d => build(d)", {"cards": [card],
                                          "paleta": {"primaria": "#FF1F8E",
                                                     "secundaria": "#C2006A"},
                                          "estilo": {}})
            pg.evaluate("t => render(t)", 0.5)
            saida = tmp / "card.png"
            pg.screenshot(path=str(saida), omit_background=True)
            # a cartela do documentário é desenhada por outro caminho: testa também
            cart = {"tipo": "cartela", "pilula": "", "titulo": "Autoteste", "subtitulo": "CARTELA",
                    "destaque": "", "itens": [], "itens_t": [], "t0": 0.0, "t1": 1.0,
                    "area": {"anchor": "top", "y": 200, "x": 92, "align": "left",
                             "maxh": 520, "doc": True}}
            pg.evaluate("d => build(d)", {"cards": [cart],
                                          "paleta": {"primaria": "#2A3340",
                                                     "secundaria": "#161C24"},
                                          "estilo": {"card_in": 0.52, "card_out": 0.38}})
            pg.evaluate("t => render(t)", 0.6)
            saida2 = tmp / "cartela.png"
            pg.screenshot(path=str(saida2), omit_background=True)
            br.close()
        kb = saida.stat().st_size / 1024
        kb2 = saida2.stat().st_size / 1024
        if kb < 1 or kb2 < 1:
            raise RuntimeError("o print do card saiu vazio")
        return f"motion graphics renderizados: card {kb:.0f} KB, cartela {kb2:.0f} KB"

    def t_fonte():
        if not config.LEGENDA_TTF.exists():
            raise FileNotFoundError(f"fonte não embutida: {config.LEGENDA_TTF}")
        return config.LEGENDA_TTF.name

    def t_claude():
        from editor_reels import conta
        import anthropic
        anthropic.Anthropic(api_key="sk-ant-naovalida", max_retries=0)
        return f"biblioteca anthropic {anthropic.__version__} · conta: {conta.descrever()}"

    def t_escrita():
        p = config.DATA_DIR / ".autoteste"
        p.write_text("ok", encoding="utf-8")
        p.unlink()
        return f"grava em {config.APP_DIR}"

    print("Editor de Reels — autoteste desta instalação\n")
    for nome, fn in (("ffmpeg", t_ffmpeg), ("ffprobe", t_ffprobe), ("numpy + opencv", t_numpy_cv2),
                     ("transcrição", t_whisper), ("modelo grande", t_whisper_medium),
                     ("chromium + motion", t_chromium), ("fonte da legenda", t_fonte),
                     ("claude", t_claude), ("pasta de dados", t_escrita)):
        print(f"  {nome} ...", end=" ", flush=True)
        checar(nome, fn)
        ok, detalhe = resultados[-1][1], resultados[-1][2]
        print(("OK — " if ok else "FALHOU — ") + detalhe)

    shutil.rmtree(tmp, ignore_errors=True)
    falhas = [n for n, ok, _ in resultados if not ok]
    print()
    if falhas:
        print(f"{len(falhas)} de {len(resultados)} falharam: {', '.join(falhas)}")
        return 1
    print(f"Tudo certo: {len(resultados)} de {len(resultados)}. Esta instalação está completa.")
    # A instalação estar completa não quer dizer que o Claude esteja ligado: a conta é de
    # quem usa. Sem conta o programa edita offline, então isto é aviso, não falha.
    from editor_reels import conta
    if conta.resolver()[0] == "offline":
        print()
        print("Só o Claude não está ligado nesta máquina:")
        print(f"  {conta.descrever()}")
        print("  Abra o programa, clique em \"Minha conta...\" e depois em")
        print("  \"Entrar na minha conta Claude\": o login abre no seu navegador.")
        print(f"  Se faltar o Claude nesta máquina, baixe em {conta.URL_CLAUDE_CODE}.")
        print("  Sem isso o programa edita no modo offline, com plano por regras locais.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Edita um Reels sem abrir a interface.")
    p.add_argument("pasta", nargs="?", help="Pasta com os vídeos brutos.")
    p.add_argument("--diagnostico", action="store_true",
                   help="Mostra o que esta instalação encontrou e sai (para suporte).")
    p.add_argument("--autoteste", action="store_true",
                   help="Testa cada peça do programa nesta máquina e sai.")
    p.add_argument("--trabalho", default=None, help="Nome do trabalho para o arquivo de status.")
    p.add_argument("--offline", action="store_true", help="Plano sem o Claude (zero tokens).")
    p.add_argument("--tipo", default=None,
                   choices=["produto", "evento", "mudo", "dinamico"],
                   help="Estilo (mudo = Sem áudio). Sem isso, o programa detecta.")
    p.add_argument("--entregar", default=None, help="Copia o resultado para esta pasta.")
    args = p.parse_args(argv)

    if args.diagnostico:
        return diagnostico()
    if args.autoteste:
        return autoteste()
    if not args.pasta:
        p.error("informe a pasta com os vídeos brutos (ou use --diagnostico)")

    pasta = Path(args.pasta)
    arquivo_status = (
        config.JOBS_DIR / args.trabalho / "status.json" if args.trabalho
        else config.JOBS_DIR / "cli" / "status.json"
    )
    st = Status(arquivo_status)

    if not pasta.is_dir():
        st.falhar(f"A pasta não existe: {pasta}")
        print(f"Pasta inexistente: {pasta}", file=sys.stderr)
        return 2

    try:
        job = Job(pasta, log=lambda m: st.progresso(str(m), st.dados["progresso"]),
                  progress=st.progresso)
        st.dados["pasta_trabalho"] = str(job.dir)

        st.etapa("analisando", "lendo os brutos")
        job.scan()
        if args.tipo:
            job.set_estilo([args.tipo] if args.tipo != "dinamico" else ["produto", "dinamico"])
        else:
            job.set_estilo(job.est.get("selecao", ["produto"]))
        job.analyze()

        st.etapa("planejando", "montando o plano criativo")
        job.make_plan(use_claude=not args.offline)
        origem = (job.plan or {}).get("_origem", {})
        st.dados["tokens"] = int(origem.get("tokens", 0) or 0)

        st.etapa("montando", "linha do tempo")
        job.build_timeline()

        st.etapa("renderizando", "render final")
        saida = job.render()

        st.etapa("verificando", "conferindo o resultado")
        check = job.verify()
        relatorio = job.report(check)

        if args.entregar:
            job.deliver(Path(args.entregar))

        st.dados["video_final"] = str(saida)
        st.dados["relatorio"] = Path(relatorio).read_text(encoding="utf-8")
        st.etapa("concluido", "pronto")
        print(saida)
        return 0

    except Exception as e:  # noqa: BLE001 - o erro tem que chegar ao arquivo de status
        st.falhar(f"{type(e).__name__}: {e}")
        traceback.print_exc(file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
