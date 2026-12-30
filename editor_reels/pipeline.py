"""Orquestra um job: análise -> plano -> linha do tempo -> render -> checagem."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

import numpy as np

from . import (analysis, audio, captions, config, estilo, media, memory, planner, render,
               timeline, vinheta)


def safe_name(s: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "-", s).strip() or "Reels"


def list_jobs() -> list[dict]:
    """Trabalhos já feitos, do mais recente para o mais antigo."""
    out = []
    for d in config.JOBS_DIR.iterdir():
        if not (d / "plano.json").exists():
            continue
        vids = sorted(d.glob("*FINAL.mp4")) + sorted(d.glob("*recap.mp4"))
        out.append({"nome": d.name, "dir": d, "video": vids[0] if vids else None,
                    "quando": (d / "plano.json").stat().st_mtime})
    return sorted(out, key=lambda x: -x["quando"])


def tamanho_job(job_dir: Path) -> int:
    """Quanto o trabalho ocupa em disco, em bytes."""
    total = 0
    for f in Path(job_dir).rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total


def delete_job(job_dir: Path) -> None:
    """Apaga a pasta de um trabalho - o plano, os renders e a checagem.

    Os brutos nao sao tocados: eles moram na pasta do usuario, nao aqui. Antes de
    apagar, confere que o caminho fica mesmo dentro de JOBS_DIR; um erro de chamada
    nao deve virar um rmtree na pasta errada.
    """
    d = Path(job_dir).resolve()
    raiz = config.JOBS_DIR.resolve()
    if d == raiz or raiz not in d.parents:
        raise ValueError(f"fora da pasta de trabalhos: {d}")
    shutil.rmtree(d)


class Job:
    def __init__(self, src_folder: str | Path, log=print, progress=lambda m, p: None):
        self.src = Path(src_folder)
        self.name = self.src.name
        self.dir = config.JOBS_DIR / safe_name(self.name)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log, self.progress = log, progress
        self.clips: list[media.Clip] = []
        self.an: dict = {}
        self.plan: dict = {}
        self.tl: dict = {}
        self.tipo = "produto"
        self.est: dict = estilo.load(self.dir) or estilo.padrao()
        self.cortes_tempo: list[dict] = []
        self.sons: list[dict] = []
        self.check: dict | None = None    # a checagem do vídeo pronto, se já houver

    # ---------------------------------------------------------------- etapas
    @classmethod
    def from_dir(cls, job_dir: Path, **kw) -> "Job":
        """Reabre pelo nome do trabalho, usando a pasta de origem registrada."""
        f = Path(job_dir) / "fonte.txt"
        src = Path(f.read_text(encoding="utf-8").strip()) if f.exists() else Path(job_dir)
        j = cls(src, **kw)
        j.dir = Path(job_dir)
        j.name = Path(job_dir).name
        j.est = estilo.load(j.dir) or j.est
        return j

    def set_estilo(self, selecao) -> dict:
        """Guarda o estilo escolhido nos botões (Produto / Evento / Dinâmico até 45 s)."""
        self.est = estilo.resolver(selecao)
        estilo.save(self.dir, self.est)
        self.log("Estilo: " + estilo.descricao(self.est))
        return self.est

    def scan(self) -> list[media.Clip]:
        (self.dir / "fonte.txt").write_text(str(self.src), encoding="utf-8")
        self.clips = media.inventory(self.src)
        if not self.clips:
            raise RuntimeError("Nenhum vídeo encontrado nessa pasta.")
        self.tipo = media.detect_job_type(self.clips)
        conta = {k: sum(1 for c in self.clips if c.kind == k) for k in ("fala", "narracao", "apoio")}
        self.log(f"{len(self.clips)} arquivos · tipo detectado: {self.tipo}")
        self.log(f"Reconhecidos: {conta['fala']} em câmera, {conta['narracao']} narração, "
                 f"{conta['apoio']} de apoio (B-roll)")
        for c in self.clips:
            if c.kind == "apoio":
                motivo = ""
                if not c.extra.get("has_audio"):
                    motivo = " (sem trilha de áudio)"
                elif c.extra.get("muda"):
                    motivo = " (áudio mudo nos primeiros segundos)"
                self.log(f"  apoio: {c.name}{motivo}")
        fora = media.ignorados(self.src)
        if fora:
            self.log(f"Fora do inventário ({len(fora)}):")
            for n in fora:
                self.log("  " + n)
        if not (self.dir / estilo.ARQ).exists():
            self.est = estilo.padrao(self.tipo)
            estilo.save(self.dir, self.est)
        return self.clips

    def reopen(self) -> bool:
        """Recarrega um trabalho já feito (análise, plano e linha do tempo em disco)."""
        if not (self.dir / "plano.json").exists():
            return False
        self.clips = media.inventory(self.src) if self.src.exists() else []
        self.clips_info = {c.path: {"width": c.width, "height": c.height, "fps": c.fps,
                                    "audio": bool(c.extra.get("has_audio"))} for c in self.clips}
        self.an = media.load_json(self.dir / "analise" / "analise.json")
        # take cujo bruto não está mais no lugar (pasta movida): entra com o tamanho padrão
        for t in self.an["takes"]:
            self.clips_info.setdefault(t["path"], {"width": config.OUT_H, "height": config.OUT_W,
                                                   "fps": config.FPS})
        self.plan = media.load_json(self.dir / "plano.json")
        self.build_timeline()
        v = sorted(self.dir.glob("*FINAL.mp4"))
        if v:
            self.out = v[0]
            # A checagem foi gravada quando o vídeo ficou pronto, mas ninguém a lia de
            # volta: o trabalho reaberto parecia inacabado, sem duração nem nível de som,
            # mesmo com o arquivo ali. Só vale se o vídeo é mais novo que ela.
            c = self.dir / "checagem.json"
            try:
                if c.exists() and c.stat().st_mtime >= self.out.stat().st_mtime - 2:
                    self.check = media.load_json(c)
            except OSError:
                pass
        return True

    def analyze(self):
        self.progress("Analisando takes", 0.05)
        mudo = bool(self.est.get("mudo"))
        if mudo:
            self.log("Estilo Sem áudio: pulando a transcrição — nada do que foi dito entra "
                     "no vídeo, então não há o que transcrever.")
        self.an = analysis.analyze(self.dir, self.clips, self.name,
                                   media.faixa(self.progress, 0.05, 0.80), mudo=mudo)
        self.clips_info = {c.path: {"width": c.width, "height": c.height, "fps": c.fps,
                                    "audio": bool(c.extra.get("has_audio"))} for c in self.clips}
        return self.an

    def make_plan(self, use_claude: bool = True) -> dict:
        # 0,80 porque a análise acabou de chegar ali. Estava em 0,4, atrás de onde a
        # análise tinha parado, e a barra voltava no meio da mesma ação.
        self.progress("Montando o plano criativo", 0.80)
        if self.est.get("mudo"):
            # Estilo Sem áudio: o corte é sempre um compilado. O Claude só decide a
            # ordem dos clipes (olhando as miniaturas) e o texto da cartela.
            n = len(timeline.clipes(self.an))
            if use_claude:
                try:
                    self.plan = planner.plan_mudo_claude(self.dir, self.name, self.an, self.log,
                                                         self.est)
                except Exception as e:
                    self.log(f"Claude indisponível ({e}). Fica a ordem da pasta.")
                    self.plan = planner.plan_mudo(self.name, self.an, self.est)
            else:
                self.plan = planner.plan_mudo(self.name, self.an, self.est)
            dentro = len(self.plan.get("ordem") or []) or n
            self.log(f"Montagem sem áudio: {dentro} clipe(s) em corte rápido, com zoom e "
                     "transição. Sem trilha e sem legenda — a música entra no CapCut.")
            self._nascer()
            return self.plan
        if timeline.sem_fala(self.an) and self.est.get("doc"):
            # Evento sem nenhuma fala: não há texto para o Claude ler nem frase para
            # cortar. Em vez de parar, o vídeo vira um compilado dos clipes.
            n = len(timeline.clipes(self.an))
            self.log(f"Nenhuma fala reconhecida: montando como compilado de {n} clipe(s), "
                     "em ordem, com o som do ambiente. Sem legenda e sem chamar o Claude.")
            self.log("Se havia alguém falando nesses arquivos, o áudio é que não chegou: "
                     "confira a trilha, apague este trabalho em Trabalhos recentes e rode "
                     "Analisar de novo.")
            self.plan = planner.plan_mudo(self.name, self.an, self.est)
            self._nascer()
            return self.plan
        if use_claude:
            try:
                self.plan = planner.plan_with_claude(self.dir, self.name, self.an, self.log, self.est)
            except Exception as e:
                self.log(f"Claude indisponível ({e}). Usando o plano local.")
                if re.search(r"authenticat|login|unauthorized|401|token", str(e), re.I):
                    exe = config.find_claude() or "claude"
                    self.log("O Claude Code está deslogado. Rode isto uma vez no PowerShell "
                             f'e repita o trabalho:  & "{exe}" auth login')
                self.plan = planner.plan_offline(self.name, self.an, self.est)
        else:
            self.plan = planner.plan_offline(self.name, self.an, self.est)
        planner.normalizar(self.plan, self.est, self.log)
        memory.add_corrections({c["errado"]: c["certo"] for c in self.plan.get("correcoes", [])})
        self._nascer()
        return self.plan

    # ---------------------------------------------------------------- aprender
    ORIGINAL = "plano-original.json"

    def _nascer(self) -> None:
        """Grava o plano como ele nasceu, antes de qualquer ajuste seu.

        É a metade que faltava para o programa aprender: sem a foto do "antes" não
        dá para saber o que você mudou, e o que você muda é a única opinião sua que
        o programa tem.
        """
        media.save_json(self.plan, self.dir / "plano.json")
        media.save_json(self.plan, self.dir / self.ORIGINAL)

    def aprender(self) -> list[str]:
        """Compara o plano de nascença com o que você mandou renderizar e guarda a lição.

        Roda no botão de criar o vídeo: clicar ali é você dizendo que agora está certo.
        Um mesmo plano só ensina uma vez — renderizar de novo sem mexer em nada não
        conta a mesma lição duas vezes e não entorta a estatística.
        """
        orig = media.load_json(self.dir / self.ORIGINAL) if (self.dir / self.ORIGINAL).exists() else None
        if not orig or not self.plan:
            return []
        marca = self.dir / "render" / "licao.sig"
        sig = hashlib.sha1(json.dumps(self.plan, sort_keys=True, default=str,
                                      ensure_ascii=False).encode()).hexdigest()[:16]
        if marca.exists() and marca.read_text(encoding="utf-8").strip() == sig:
            return []
        licoes = memory.aprender(self.name, orig, self.plan, self.an)
        marca.parent.mkdir(parents=True, exist_ok=True)
        marca.write_text(sig, encoding="utf-8")
        return licoes

    def save_plan(self) -> None:
        """Grava o plano como está (cores, textos e cards editados na revisão)."""
        if self.plan:
            media.save_json(self.plan, self.dir / "plano.json")

    def set_paleta(self, primaria: str, secundaria: str) -> None:
        """Troca a cor dos cards do vídeo inteiro."""
        self.plan["paleta"] = {"primaria": primaria, "secundaria": secundaria}
        self.save_plan()
        self.log(f"Cor dos cards: {primaria} / {secundaria}")

    def build_timeline(self) -> dict:
        if self.plan.get("mudo"):
            self.tl, self.cortes_tempo = timeline.build_mudo(self.an, self.plan, self.clips_info,
                                                             self.est), []
        else:
            self.tl, self.cortes_tempo = timeline.ajustar_duracao(self.an, self.plan,
                                                                  self.clips_info, self.est,
                                                                  self.log)
        media.save_json(self.tl, self.dir / "timeline.json")
        trechos = sum(len(it.get("intervals") or []) for it in self.tl["items"])
        if not trechos:
            # Sem isto o render montava "concat=n=0" e o ffmpeg respondia "Value 0.000000
            # for parameter 'n' out of range" — um erro que não dizia nada a quem usa.
            raise RuntimeError(self._porque_vazio())
        for n in self.tl["notes"]:
            self.log("· " + n)
        self.log(f"Duração prevista: {self.tl['total']:.1f}s · {len(self.tl['cards'])} cards")
        if self.tl["total"] < 2.0:
            # Meio segundo de vídeo quase nunca é o que se queria: ou sobrou uma
            # frase só marcada na Sequência, ou a transcrição pegou pouca fala.
            self.log(f"Atenção: o corte inteiro tem {self.tl['total']:.1f} s. Confira na aba "
                     "Sequência se as frases que você quer estão marcadas; se a lista estiver "
                     "curta demais, a transcrição pegou pouca fala desse take.")
        return self.tl

    def _porque_vazio(self) -> str:
        """Por que não sobrou nada para montar — a resposta muda com a causa.

        Dizer sempre "marque uma frase na aba Sequência" não ajuda quando não existe
        frase nenhuma para marcar: o arquivo pode nem ter sido reconhecido como fala,
        ou a transcrição pode não ter achado palavra alguma.
        """
        takes = self.an.get("takes") or []
        apoios = self.an.get("apoios") or []
        frases = sum(len(t.get("frases") or []) for t in takes)

        if not takes:
            linhas = []
            for c in self.clips:
                if c.kind != "apoio":
                    continue
                if not c.extra.get("has_audio"):
                    motivo = "não tem trilha de áudio"
                elif c.extra.get("muda"):
                    motivo = "a trilha está muda nos primeiros segundos"
                else:
                    motivo = "o nome tem uma palavra de B-roll (apoio, close, detalhe, insert…)"
                linhas.append(f"  · {c.name} — {motivo}")
            return ("Nenhum arquivo desta pasta foi reconhecido como fala, então não há "
                    "áudio para o vídeo seguir.\n\n"
                    + ("Os " + str(len(apoios)) + " arquivos entraram como B-roll:\n"
                       + "\n".join(linhas) + "\n\n" if linhas else "")
                    + "O programa monta o vídeo em cima da fala: ele precisa de pelo menos um "
                    "take com alguém falando. Se há fala nesses arquivos, veja se o áudio foi "
                    "exportado junto e se não está no mudo; se o nome tiver uma dessas palavras "
                    "de B-roll, renomeie o arquivo e rode Analisar de novo.\n\n"
                    "Se não há fala nenhuma mesmo — é só imagem —, marque o estilo "
                    "Sem áudio: ele monta o Reels só com as imagens, em corte rápido.")

        if not frases:
            nomes = ", ".join(t["arquivo"] for t in takes[:4])
            return (f"A transcrição não achou nenhuma palavra em {len(takes)} take(s) "
                    f"({nomes}).\n\n"
                    "O vídeo é montado a partir do que é falado, então sem fala reconhecida não "
                    "há corte a fazer. Vale conferir, nessa ordem: o take tem voz audível (e não "
                    "só música ou barulho do ambiente)? o áudio está no canal certo, e não num "
                    "canal mudo? a fala é em português? Depois apague a pasta deste trabalho em "
                    "Trabalhos recentes (o ✕) e rode Analisar de novo, para a transcrição não "
                    "vir do cache.\n\n"
                    "Se os takes não têm fala mesmo, marque o estilo Sem áudio: ele monta o "
                    "Reels só com as imagens, em corte rápido, sem trilha e sem legenda.")

        return ("A sequência está sem nenhuma frase marcada, então não há o que montar.\n\n"
                f"Os takes têm {frases} frases transcritas. Na aba Sequência, marque ao menos "
                "uma com a barra de espaço (ou clique duplo) — e confira se algum take inteiro "
                "não ficou desmarcado.")

    def cut_signature(self) -> str:
        """Identifica o corte (sem os cards): se não mudou, o vídeo base é reaproveitado."""
        data = [{k: it.get(k) for k in ("kind", "take", "intervals", "boxes", "apoios", "cutaways")} for it in self.tl["items"]]
        # a grade de cor, o fade e a cauda da vinheta também moram no vídeo base
        data.append({k: self.est.get(k) for k in ("cor", "audio_fade", "vinheta",
                                                  "loudnorm_estatico", "sem_audio")})
        data.append(self.tl.get("trans"))
        return hashlib.sha1(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:16]

    def cards_signature(self) -> str:
        motion = config.ASSETS_DIR / "motion.html"      # mudou o desenho? refaz os frames
        # a fonte entra aqui: o card é desenhado com ela, e sem isto trocar de fonte
        # reaproveitaria os frames antigos e só a legenda mudaria
        data = {"cards": self.tl["cards"], "paleta": self.plan.get("paleta"),
                "estilo": self.tl.get("estilo"), "fonte": self.fonte_do_video(),
                "motion": motion.stat().st_mtime_ns}
        return hashlib.sha1(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:16]

    def fonte_do_video(self) -> str | None:
        """A família escolhida neste trabalho — a mesma na legenda e no card."""
        try:
            preset = captions.preset_nome(self.est, self.captions())
            return captions.spec(self.est, preset).get("web")
        except Exception:
            return None

    def captions(self, force: bool = False) -> dict:
        """Legendas do trabalho (criadas da linha do tempo, editáveis na aba Legendas)."""
        return captions.for_job(self.dir, self.tl, force=force, est=self.est)

    def render(self, out_file: Path | None = None) -> Path:
        work = self.dir / "render"
        work.mkdir(exist_ok=True)
        try:
            for licao in self.aprender():
                self.log(f"Aprendi: {licao}.")
        except Exception as e:
            # Aprender é um extra: nunca pode impedir o vídeo de sair.
            self.log(f"Não consegui guardar o aprendizado desta vez ({e}); o vídeo segue.")
        base_f, sig_f = work / "base.mp4", work / "base.sig"
        sig = self.cut_signature()
        if base_f.exists() and sig_f.exists() and sig_f.read_text().strip() == sig:
            self.log("Cortes não mudaram: reaproveitando o vídeo base.")
            base = base_f
        else:
            base = render.build_base(self.tl, base_f, media.faixa(self.progress, 0.05, 0.55),
                                     self.est, self.log)
            sig_f.write_text(sig)

        ov_dir, ov_sig_f = work / "ov", work / "ov.sig"
        csig = self.cards_signature()
        janelas = ov_dir / "janelas.json"
        if janelas.exists() and ov_sig_f.exists() and ov_sig_f.read_text().strip() == csig:
            self.log("Cards não mudaram: reaproveitando os motion graphics.")
            ov = [(a, b, Path(d)) for a, b, d in media.load_json(janelas)]
        else:
            ov = render.render_overlay(self.tl["cards"], self.plan["paleta"], self.tl["total"], ov_dir,
                                       media.faixa(self.progress, 0.55, 0.70), self.est,
                                       fonte=self.fonte_do_video())
            if ov:
                media.save_json([[a, b, str(d)] for a, b, d in ov], janelas)
                ov_sig_f.write_text(csig)

        ass = None
        doc = self.captions()
        if doc.get("ligada", True) and doc.get("linhas"):
            # a fonte é escolhida por trabalho, então a conferência é da fonte DESTE
            # trabalho, não da de fábrica: com Poppins escolhida, faltar o Montserrat
            # não é motivo nenhum para o vídeo sair sem legenda
            preset = captions.preset_nome(self.est, doc)
            leg = captions.spec(self.est, preset)
            if not captions.fonte_ok(leg):
                self.log(f"Fonte da legenda não encontrada em "
                         f"{captions.ttf_do(leg).name}: saindo sem legenda.")
            else:
                pasta = work / "legenda"          # só o .ass e a fonte: o libass lê a pasta inteira
                pasta.mkdir(exist_ok=True)
                ass = captions.write_ass(doc["linhas"], pasta / "legendas.ass", self.est,
                                         preset=preset, paleta=self.plan.get("paleta"))
                nome = config.PRESETS_LEGENDA.get(preset, {}).get("nome", preset)
                self.log(f"Legenda em {nome}: {len(doc['linhas'])} blocos, "
                         f"{leg['tam']}px.")
        sfx, self.sons = audio.build(self.tl, work / "efeitos.wav", self.log, self.est)
        vin = None
        if self.est.get("vinheta"):
            try:
                vin = vinheta.para_job(self.dir, self.src if self.src.exists() else None,
                                       self.plan.get("paleta") or {}, self.log)
            except Exception as e:
                self.log(f"Não consegui montar a vinheta ({e}); entrego sem ela.")
        out = out_file or (self.dir / f"{safe_name(self.name)} - Reels FINAL.mp4")
        render.compose(base, ov, out, media.faixa(self.progress, 0.70, 0.88),
                       ass=ass, sfx=sfx, vin=vin)
        self.out = out
        return out

    # ---------------------------------------------------------------- checagem
    def verify(self) -> dict:
        out = self.out
        self.progress("Conferindo o vídeo", 0.88)
        info = media.probe(out)
        wav = media.extract_audio(str(out), self.dir / "render" / "final.wav")
        if self.tl["words"]:
            self.progress("Conferindo o vídeo · retranscrevendo a fala", 0.90)
        # Num compilado sem fala não há palavra para conferir: rodar o Whisper no vídeo
        # inteiro custaria minutos para devolver uma lista vazia.
        words = analysis.transcribe(wav, model=config.WHISPER_MODEL_CHECK) if self.tl["words"] else []
        missing = self._missing_words(words) if self.tl["words"] else []
        audio, sr = media.load_wav(wav)
        # entrega sem trilha: medir loudness de silêncio só devolve -inf
        lufs = float("nan") if self.est.get("sem_audio") else self._loudness(audio)
        # sincronia: compara a entrada de cada card com a palavra falada no vídeo final
        sync = []
        for c in self.tl["cards"][:12]:
            hit = next((w for w in words if timeline.norm(w["w"]) == timeline.norm(c["palavra"])
                        and abs(w["s"] - c["t0"]) < 1.2), None)
            if hit:
                sync.append(round(hit["s"] - c["t0"], 3))
        self.progress("Conferindo o vídeo · montando a folha de contato", 0.97)
        sheet = self._sheet()
        res = {"duracao": round(info["duration"], 2), "resolucao": f"{info['width']}x{info['height']}",
               "fps": round(info["fps"], 2),
               "lufs": None if lufs != lufs else round(lufs, 1), "palavras_faltando": missing[:10],
               "sincronia_max": max((abs(x) for x in sync), default=None), "contact_sheet": str(sheet)}
        media.save_json(res, self.dir / "checagem.json")
        self.check = res
        return res

    NUM = {"0": "zero", "1": "um", "2": "dois", "3": "tres", "4": "quatro", "5": "cinco", "6": "seis",
           "7": "sete", "8": "oito", "9": "nove", "10": "dez", "1o": "primeiro", "2o": "segundo", "3o": "terceiro"}

    def _missing_words(self, said_words: list[dict]) -> list[str]:
        """Palavras do plano que não aparecem no áudio final.

        Tolerante: o Whisper grafa de formas diferentes a cada passada
        (estoque/stock, 2/dois, maçã/maça). Só acusa quando nada parecido
        aparece por perto — o caso real de palavra cortada pela edição.
        """
        from difflib import SequenceMatcher
        n = lambda w: self.NUM.get(timeline.norm(w), timeline.norm(w))
        said = [n(w["w"]) for w in said_words]
        plan = [(w["w"], n(w["w"])) for w in self.tl["words"]]
        said = [s for s in said if s]
        plan = [p for p in plan if p[1]]
        missing = []
        for i, (orig, token) in enumerate(plan):
            pos = int(i * len(said) / max(1, len(plan)))
            win = said[max(0, pos - 6): pos + 7]
            best = max((SequenceMatcher(None, token, s).ratio() for s in win), default=0.0)
            if best < 0.5:
                missing.append(orig)
        return missing

    def _loudness(self, audio: np.ndarray) -> float:
        r = media.run([config.FFMPEG, "-v", "info", "-i", str(self.out), "-af", "loudnorm=print_format=summary",
                       "-f", "null", "-"], check=False)
        txt = r.stderr.decode("utf-8", "replace")
        m = re.search(r"Input Integrated:\s*(-?\d+\.?\d*)", txt)
        return float(m.group(1)) if m else float("nan")

    def _sheet(self) -> Path:
        dur = media.probe(self.out)["duration"]
        times = sorted({round(min(dur - 0.1, max(0.1, c["t0"] + 0.45)), 2) for c in self.tl["cards"]})
        while len(times) < 12:
            t = round(dur * (len(times) + 0.5) / 12, 2)
            if t not in times:
                times.append(t)
            else:
                break
        times = sorted(times)[:12]
        items = [(f"t={t:.1f}s", str(self.out), t) for t in times]
        return analysis.contact_sheet(items, self.dir / f"{safe_name(self.name)} - contact sheet.jpg")

    # ---------------------------------------------------------------- relatório
    def report(self, check: dict, edits: int = 0) -> Path:
        p = self.plan
        L = [f"# {self.name} — relatório de edição", "",
             f"**Vídeo:** {self.out.name} — {check['resolucao']}, {check['fps']:.0f} fps, {check['duracao']:.1f}s",
             f"**Estilo:** {estilo.descricao(self.est)}",
             f"**Plano criativo:** {p['_origem']['fonte']} ({p['_origem'].get('tokens', 0):,} tokens)".replace(",", "."),
             f"**Paleta:** {p['paleta']['primaria']} / {p['paleta']['secundaria']}", "",
             "## Sequência"]
        if p.get("mudo"):
            fora = p.get("fora") or []
            for it in self.tl["items"]:
                z = (it.get("apoios") or [{}])[0].get("zoom") or {}
                sentido = {"in": "zoom fechando", "out": "zoom abrindo"}.get(z.get("modo"), "push-in")
                L.append(f"- {it['offset']:.1f}s {it['take']} · {it['arquivo']} "
                         f"({it['dur']:.1f}s, {sentido})")
            if fora:
                L.append(f"- fora da montagem: {', '.join(fora)}")
        for s in p["sequencia"]:
            L.append(f"- {s['take']}: {', '.join(s['frases'])}" + (f" · apoio {s['apoio']}" if s["apoio"] else ""))
        usos = []
        lento = lambda x: f" · câmera lenta {x['vel']:.2f}x" if x.get("vel") else ""
        for it in self.tl["items"]:
            for c in it.get("cutaways", []) or []:
                usos.append(f"- {it['offset'] + c['at']:.1f}s {c['id']} ({c['dur']:.1f}s) "
                            f"sobre {it['take']}{lento(c)}")
            for pc in it.get("apoios", []) or []:
                usos.append(f"- {pc['id']} ({pc['dur']:.1f}s) na narração {it['take']}{lento(pc)}")
        L += ["", "## Vídeos de apoio usados"] + (usos or ["- nenhum"])
        L += ["", "## Trechos removidos"] + [f"- {r['frase']}: {r['motivo']}" for r in p.get("removidos", [])]
        L += ["", "## Cards (confira os textos)"]
        for c in self.tl["cards"]:
            txt = " / ".join(x for x in [c.get("pilula"), c.get("titulo"), c.get("destaque"),
                                        *c.get("itens", [])] if x)
            L.append(f"- {c['t0']:.1f}s [{c['tipo']}] {txt}")
        if self.cortes_tempo:
            L += ["", f"## Cortado para caber em {self.est['dur_max']:.0f} s"]
            L += [f"- {c['frase']} ({c['motivo']}) → {c['total']:.1f}s" for c in self.cortes_tempo]
        tr = self.tl.get("trans")
        if tr:
            L += ["", "## Transições",
                  f"- {len(tr['tipos'])} emendas de {tr['dur']:.2f}s: "
                  + ", ".join(f"{i + 1}ª {t}" for i, t in enumerate(tr["tipos"]))]
        if self.sons:
            L += ["", "## Efeitos sonoros"]
            L += [f"- {e['t']:.2f}s {e['tipo']} — {e['motivo']}" for e in self.sons]
        if self.est.get("vinheta"):
            vin = self.dir / "render" / "vinheta.mp4"
            L += ["", "## Vinheta final",
                  f"- {'logo da marca, ' + f'{vinheta.DUR:.1f}s' if vin.exists() else 'não entrou (sem logo.png)'}"
                  + (f", dissolve de {vinheta.DISSOLVE:.2f}s" if vin.exists() else "")]
        L += ["", "## Checagem",
              ("- Áudio: entregue sem trilha (a música entra no CapCut)"
               if self.est.get("sem_audio") else f"- Loudness: {check['lufs']} LUFS"),
              f"- Palavras a conferir na retranscrição: {', '.join(check['palavras_faltando']) or 'nenhuma'}",
              f"- Sincronia máxima dos cards: {check['sincronia_max'] if check['sincronia_max'] is not None else 'n/d'} s"]
        if self.tl["notes"]:
            L += ["", "## Avisos"] + [f"- {n}" for n in self.tl["notes"]]
        if p.get("observacoes"):
            L += ["", "## Observações do plano", p["observacoes"]]
        f = self.dir / f"{safe_name(self.name)} - relatório.md"
        f.write_text("\n".join(L), encoding="utf-8")
        memory.add_example(self.name, p, edits)
        return f

    def deliver(self, dest_dir: Path) -> list[Path]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        got = []
        for f in [self.out, self.dir / f"{safe_name(self.name)} - relatório.md",
                  self.dir / f"{safe_name(self.name)} - contact sheet.jpg"]:
            if f.exists():
                d = dest_dir / f.name
                shutil.copy(f, d)
                got.append(d)
        return got
