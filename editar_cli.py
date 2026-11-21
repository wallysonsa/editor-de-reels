"""Ponto de entrada sem janela do Editor de Reels.

Roda o mesmo pipeline da interface (scan -> analyze -> make_plan ->
build_timeline -> render -> verify -> report -> deliver) sem abrir nada, e vai
gravando o progresso num JSON. É assim que o MOVA Office (a Bia) aciona o
programa e acompanha de fora.

A interface gráfica não muda: este arquivo é novo e não é importado por ela.

    python editar_cli.py <pasta-de-brutos> [--trabalho NOME] [--offline]
                         [--tipo produto|evento|dinamico] [--entregar DEST]

--offline faz o plano sem o Claude (zero tokens), para teste.
O arquivo de status fica em `trabalhos/<NOME>/status.json` quando --trabalho é
passado; sem ele, na própria pasta do trabalho.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from pathlib import Path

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


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Edita um Reels sem abrir a interface.")
    p.add_argument("pasta", help="Pasta com os vídeos brutos.")
    p.add_argument("--trabalho", default=None, help="Nome do trabalho para o arquivo de status.")
    p.add_argument("--offline", action="store_true", help="Plano sem o Claude (zero tokens).")
    p.add_argument("--tipo", default=None, choices=["produto", "evento", "dinamico"],
                   help="Estilo. Sem isso, o programa detecta.")
    p.add_argument("--entregar", default=None, help="Copia o resultado para esta pasta.")
    args = p.parse_args(argv)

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
