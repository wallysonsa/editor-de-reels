"""Interface do Editor de Reels (Tkinter)."""
from __future__ import annotations

import os
import queue
import webbrowser
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk

import arranque

from . import (atualizacao, captions, config, conta, erro, estilo, media, memory, pipeline, planner,
               preview, previa_legenda, tema, timeline, versao)

# Os nomes em maiúsculas que o arquivo inteiro usa, e o papel de cada um no tema.
# Não são constantes de verdade: `_cores()` as relê quando a pessoa troca de tema
# e `App.trocar_tema` refaz a janela em seguida. Quem escreve nelas é só `_cores()`.
_PAPEIS = {
    "BG": "fundo", "PANEL": "painel", "CARD": "cartao", "LINE": "risco",
    "FG": "texto", "MUTED": "apagado",
    "ACC": "acento",            # preenchimento: botão, barra, bolinha, risco da aba
    "ACC_TXT": "acento_texto",  # quando o acento é a própria letra
    "ACC_HOV": "acento_sobre", "ACC_OFF": "acento_off", "ON_ACC": "no_acento",
    "OK": "ok", "WARN": "aviso",
    "BTN": "botao", "BTN_HOV": "botao_sobre", "BTN_OFF": "botao_off",
    "OFF": "desligado", "SEL": "selecao", "HEAD": "cabecalho",
    "TROUGH": "trilho", "TIP": "balao", "FG_TIP": "balao_texto", "RING": "anel",
}


# Os papéis que aparecem como cor de um widget tk comum e que o repinte troca
# procurando a cor antiga. Ficam de fora os que só existem em coisa desenhada na
# hora (a dica, que nasce no hover; o contorno da amostra de cor), para que duas
# cores iguais num tema não se confundam quando o outro tema as separa.
_REPINTAVEIS = ("fundo", "painel", "cartao", "risco", "texto", "apagado", "ok",
                "aviso", "botao", "selecao", "cabecalho", "acento_texto")

# o que num widget tk guarda uma cor
_OPCOES_DE_COR = ("background", "foreground", "activebackground", "activeforeground",
                  "selectbackground", "selectforeground", "insertbackground",
                  "highlightbackground", "highlightcolor", "troughcolor",
                  "disabledforeground", "selectcolor", "readonlybackground")


def _cores(nome: str | None = None) -> None:
    """Relê as cores do tema escolhido para os nomes usados neste arquivo."""
    c = tema.cores(nome)
    globals().update({nome_py: c[papel] for nome_py, papel in _PAPEIS.items()})


_cores()

PREV_W, PREV_H = 212, 377      # previa do card, na proporcao 9:16
# Miniatura do preset de legenda: a tira recortada, na mesma escala para os quatro.
LEG_W = previa_legenda.LARGURA
LEG_H = round(previa_legenda.ALTURA_FAIXA * LEG_W / config.OUT_W)
SIDE_W = 212                   # lateral: só o caminho e o estilo, nada mais


class Dica:
    """Balão de ajuda no hover.

    A explicação que antes ficava escrita embaixo de cada opção — e que a lateral
    cortava no meio — vive aqui: aparece quando a pessoa precisa e não ocupa tela.
    """

    def __init__(self, widget, texto: str, atraso: int = 450):
        self.w, self.texto, self.atraso = widget, texto, atraso
        self.jan = None
        self.tarefa = None
        widget.bind("<Enter>", self._entrou, add="+")
        widget.bind("<Leave>", self._saiu, add="+")
        widget.bind("<ButtonPress>", self._saiu, add="+")

    def _entrou(self, _e=None):
        self._cancelar()
        self.tarefa = self.w.after(self.atraso, self._mostrar)

    def _saiu(self, _e=None):
        self._cancelar()
        if self.jan:
            self.jan.destroy()
            self.jan = None

    def _cancelar(self):
        if self.tarefa:
            try:
                self.w.after_cancel(self.tarefa)
            except Exception:
                pass
            self.tarefa = None

    def _mostrar(self):
        if self.jan or not self.texto:
            return
        self.jan = tk.Toplevel(self.w)
        self.jan.wm_overrideredirect(True)
        self.jan.wm_geometry(f"+{self.w.winfo_rootx() + 16}"
                             f"+{self.w.winfo_rooty() + self.w.winfo_height() + 6}")
        tk.Label(self.jan, text=self.texto, bg=TIP, fg=FG_TIP, font=("Segoe UI", 9),
                 wraplength=250, justify="left", padx=10, pady=7).pack()

STEPS = [("1", "Pasta dos brutos"), ("2", "Analisar e planejar"), ("3", "Revisar"), ("4", "Renderizar")]


def _claro(hexa: str) -> bool:
    """Cor clara demais para texto branco (luminancia relativa acima de 0,6)."""
    try:
        h = hexa.lstrip("#")
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except Exception:
        return False
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b) > 0.6


def human(sec: float) -> str:
    m, s = divmod(int(sec), 60)
    return f"{m}m {s:02d}s" if m else f"{s}s"


def tamanho(b: int) -> str:
    """Bytes em MB ou GB, com a vírgula do português."""
    mb = b / (1024 * 1024)
    if mb >= 1024:
        return f"{mb / 1024:.1f} GB".replace(".", ",")
    return f"{mb:.0f} MB"


def quando(ts: float) -> str:
    """Há quanto tempo, em palavras curtas. Diz mais que repetir "vídeo pronto"."""
    dias = (time.time() - ts) / 86400
    if dias < 1:
        return "hoje"
    if dias < 2:
        return "ontem"
    if dias < 30:
        return f"há {int(dias)} dias"
    if dias < 60:
        return "há 1 mês"
    return f"há {int(dias / 30)} meses"


class App(tk.Tk):
    # o botão principal do rodapé: estado -> (rótulo, método)
    # O que cada acabamento é, sem palavra de editor. Quem usa isto é lojista: "acabamento
    # documentário" e "B-roll" não dizem nada para ele, "um vídeo do seu evento" diz.
    SIMPLES_TIPOS = (
        ("produto", "Mostrar um produto",
         "Você fala do produto na câmera. Sai com legenda, cortes limpos e textos na tela."),
        ("evento", "Contar um dia",
         "Evento, inauguração, ação social, bastidor. Sai mais calmo, com a sua logo no fim."),
        ("mudo", "Só as imagens",
         "Ninguém fala. Sai só o corte, sem som e sem legenda — a música você põe depois."),
    )

    ACOES = {"pasta": ("Escolher pasta…", "choose"),
             "analisar": ("Analisar e planejar", "run_plan"),
             "render": ("Renderizar", "run_render"),
             "ver": ("▶ Ver vídeo", "play")}

    def __init__(self):
        super().__init__()
        # a versão vai no título: é a primeira coisa a conferir quando alguém diz
        # que a atualização não entrou
        self.title(f"Editor de Reels {versao.CODIGO}")
        self._geometria_que_cabe()
        self.configure(bg=BG)
        self.q: queue.Queue = queue.Queue()
        # Modo simples: a tela de três passos. É o padrão de quem abre o programa pela
        # primeira vez — as abas de revisão só fazem sentido para quem já sabe o que
        # revisar, e para o resto elas são quatro motivos de não clicar em nada.
        self.simples = bool(tema.pref("modo_simples", True))
        self.job: pipeline.Job | None = None
        self.folder: Path | None = None
        self.edits = 0
        self.takes_fora: dict[str, list[str]] = {}   # take tirado -> frases que estavam ligadas
        self.step = 0
        self.t_start = None
        self.eta_hist: list[tuple[float, float]] = []   # (instante, fração) do progresso
        self.eta_prev: float | None = None
        self.ocupado = False
        self.acao = "pasta"
        self.jobs = []
        self._rotulo_upd = "Checar atualizações"
        self.aba = "seq"
        self.var_tema = tk.StringVar(value=tema.atual())
        self.var_simples = tk.BooleanVar(value=self.simples)
        self.preview = preview.PreviewEngine()
        self._img = None
        self._arr = None                 # arrasto em curso na prévia: (x, y) de onde pegou
        self._caixa_card: tuple | None = None   # onde o card está, em pixels do vídeo
        self._style()
        self._build()
        self._pintar_tags()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(80, self._pump)
        self._refresh_recent()

    def _close(self):
        self.preview.close()
        self.destroy()

    def _geometria_que_cabe(self):
        """Abre a janela no tamanho que a tela aguenta.

        Fixar 1280x820 com mínimo de 1120x700 funciona no monitor grande e quebra
        no notebook: numa tela de 1366x768 — ou em qualquer tela com a escala do
        Windows em 125%, que encolhe a área que o Tk enxerga — a janela nasce mais
        alta que a tela e o Windows corta o rodapé dela. O que some é o fim das
        colunas, e foi assim que a cor dos cards deixou de aparecer na máquina de
        uma pessoa e continuou aparecendo na de outra.
        """
        larg_tela, alt_tela = self.winfo_screenwidth(), self.winfo_screenheight()
        larg = max(900, min(1280, larg_tela - 60))
        alt = max(600, min(820, alt_tela - 90))      # barra de tarefas e título
        self.geometry(f"{larg}x{alt}")
        self.minsize(min(1120, larg), min(700, alt))

    # ------------------------------------------------------------------ estilo
    def _style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, borderwidth=0, focuscolor=BG)
        for n, bg in (("TFrame", BG), ("Panel.TFrame", PANEL), ("Card.TFrame", CARD)):
            s.configure(n, background=bg)
        s.configure("TLabel", background=BG, foreground=FG, font=("Segoe UI", 10))
        s.configure("Panel.TLabel", background=PANEL, foreground=FG)
        s.configure("H1.TLabel", font=("Segoe UI Semibold", 18))
        s.configure("H2.TLabel", font=("Segoe UI Semibold", 11), background=PANEL)
        s.configure("Muted.TLabel", foreground=MUTED, font=("Segoe UI", 9))
        s.configure("MutedP.TLabel", foreground=MUTED, background=PANEL, font=("Segoe UI", 9))
        s.configure("Big.TLabel", background=PANEL, font=("Segoe UI Semibold", 15))
        s.configure("TButton", background=BTN, foreground=FG, padding=(14, 9), font=("Segoe UI", 10))
        s.map("TButton", background=[("active", BTN_HOV), ("disabled", BTN_OFF)],
              foreground=[("disabled", OFF)])
        # o texto do botão principal é branco nos dois temas: quem manda é o acento
        # debaixo dele, não o tema, e foi por esse par que o acento foi escolhido
        s.configure("Accent.TButton", background=ACC, foreground=ON_ACC,
                    font=("Segoe UI Semibold", 10))
        s.map("Accent.TButton", background=[("active", ACC_HOV), ("disabled", ACC_OFF)],
              foreground=[("disabled", OFF)])
        s.configure("Ghost.TButton", background=PANEL, padding=(10, 7), font=("Segoe UI", 9))
        s.map("Ghost.TButton", background=[("active", CARD)])
        # as abas são desenhadas à mão (ver _build_abas): o clam levanta a escolhida
        # dois pixels e a fileira sai torta, e nem expand nem padding corrigem isso.
        # sem bordecolor o clam desenha um contorno e a barra parece um campo vazio
        s.configure("TProgressbar", background=ACC, troughcolor=TROUGH, borderwidth=0,
                    thickness=4, bordercolor=TROUGH, lightcolor=ACC, darkcolor=ACC)
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG,
                    rowheight=28, borderwidth=0, bordercolor=PANEL, lightcolor=PANEL,
                    darkcolor=PANEL, relief="flat")
        s.configure("Treeview.Heading", background=HEAD, foreground=MUTED, font=("Segoe UI", 9), padding=(8, 7))
        s.map("Treeview", background=[("selected", SEL)], foreground=[("selected", FG)])
        s.configure("TCheckbutton", background=BG, foreground=FG, font=("Segoe UI", 10))
        s.map("TCheckbutton", background=[("active", BG)])
        s.configure("TEntry", fieldbackground=CARD, foreground=FG, insertcolor=FG, padding=7)
        s.configure("TCombobox", fieldbackground=CARD, background=CARD, foreground=FG, padding=6, arrowcolor=MUTED)
        s.configure("Vertical.TScrollbar", background=CARD, troughcolor=BG, arrowcolor=MUTED)

    # ------------------------------------------------------------------ layout
    def _build(self):
        """Cada região da janela faz uma coisa: topo, caminho, conteúdo, estado."""
        self._build_topo()

        body = ttk.Frame(self, padding=(22, 0, 22, 0))
        body.pack(fill="both", expand=True)
        self.lado = ttk.Frame(body, style="Panel.TFrame", padding=(16, 16, 16, 12), width=SIDE_W)
        self.lado.pack(side="left", fill="y")
        self.lado.pack_propagate(False)
        self._build_side(self.lado)

        self.right = ttk.Frame(body, padding=(16, 0, 0, 0))
        self.right.pack(side="left", fill="both", expand=True)
        self._build_faixa(self.right)

        self._build_abas(self.right)
        self._build_seq()
        self._build_cards()
        self._build_legendas()
        self.txt = tk.Text(self.tab_log, bg=PANEL, fg=FG, bd=0, insertbackground=FG,
                           font=("Consolas", 9), wrap="word", padx=8, pady=8)
        self.txt.pack(fill="both", expand=True)
        self.ver_aba("seq")

        self._build_vazio(self.right)
        self._build_simples(self.right)
        self._build_rodape()
        self._mostrar(False)
        self._set_acao("pasta")
        if self.simples:
            self._aplicar_modo()

    # ------------------------------------------------------------------ modo simples
    def _build_simples(self, parent):
        """Os três passos, grandes, um debaixo do outro.

        Não é outra máquina de estado: é outra CARA da mesma. Quem decide o que o
        programa faz continua sendo `self.acao` e o botão do rodapé — aqui os passos
        só mostram onde se está e chamam os mesmos métodos. Duas máquinas de estado
        para o mesmo fluxo seria o jeito garantido de uma discordar da outra.
        """
        self.simp = ttk.Frame(parent, style="Panel.TFrame", padding=(4, 8))
        self.simp_cards = {}

        # ---- 1. a pasta
        c1, self.s_t1, self.s_d1 = self._cartao_simples(
            "1", "Escolher os vídeos", "Ponha todos os vídeos numa pasta só e escolha ela aqui.",
            self.choose)
        self.s_a1 = tk.Label(c1, text="Clique aqui para escolher a pasta", bg=CARD, fg=ACC_TXT,
                             font=("Segoe UI Semibold", 9), cursor="hand2")
        self.s_a1.pack(anchor="w", padx=(44, 0), pady=(0, 12))
        self.s_a1.bind("<Button-1>", lambda _e: self.choose())
        # ---- 2. o tipo
        c2, self.s_t2, self.s_d2 = self._cartao_simples(
            "2", "Que vídeo é esse?", "", None)
        self.s_tipos = {}
        linha = ttk.Frame(c2, style="Card.TFrame")
        linha.pack(fill="x", padx=(44, 16), pady=(0, 14))
        for chave, nome, ajuda in self.SIMPLES_TIPOS:
            b = tk.Frame(linha, bg=CARD, highlightthickness=2, highlightbackground=LINE,
                         cursor="hand2")
            b.pack(side="left", fill="both", expand=True, padx=(0, 8))
            t = tk.Label(b, text=nome, bg=CARD, fg=FG, font=("Segoe UI Semibold", 10),
                         cursor="hand2")
            t.pack(anchor="w", padx=12, pady=(10, 2))
            d = tk.Label(b, text=ajuda, bg=CARD, fg=MUTED, font=("Segoe UI", 8),
                         wraplength=190, justify="left", cursor="hand2")
            d.pack(anchor="w", padx=12, pady=(0, 10))
            for w in (b, t, d):
                w.bind("<Button-1>", lambda _e, k=chave: self._simples_tipo(k))
            self.s_tipos[chave] = (b, t, d)
        self.var_rapido = tk.BooleanVar(value=False)
        self.cb_rapido = tk.Checkbutton(
            c2, text="Corte rápido  ·  planos curtos e legenda grande, como nos Reels que "
                     "prendem até o fim", variable=self.var_rapido, command=self._simples_rapido,
            bg=CARD, fg=FG, selectcolor=PANEL, activebackground=CARD, activeforeground=FG,
            bd=0, font=("Segoe UI", 9), anchor="w", highlightthickness=0, cursor="hand2")
        self.cb_rapido.pack(fill="x", padx=(44, 16), pady=(0, 14))

        # ---- 3. criar
        c3, self.s_t3, self.s_d3 = self._cartao_simples(
            "3", "Criar o vídeo", "Pode demorar alguns minutos. Dá para deixar rodando.",
            self._acao)
        # Os dois caminhos lado a lado, no passo em que a pessoa está olhando. Entrar no
        # projeto era um rótulo de 9pt grudado no rodapé da tela: quem acabou de escolher a
        # pasta está olhando para o passo 3, não para o pé da janela, e não via que dava
        # para conferir antes. Virou botão, e subiu para cá.
        botoes = ttk.Frame(c3, style="Card.TFrame")
        botoes.pack(anchor="w", fill="x", padx=(44, 16), pady=(0, 16))
        self.btn_simples = ttk.Button(botoes, text="Criar o vídeo", style="Accent.TButton",
                                      command=self._acao, width=22)
        self.btn_simples.pack(side="left")
        self.btn_rever = ttk.Button(botoes, text="Conferir antes", width=18,
                                    command=self.trocar_modo)
        self.btn_rever.pack(side="left", padx=(10, 0))
        self.lbl_rever = tk.Label(botoes, text="ver os cortes, os textos e as legendas",
                                  bg=CARD, fg=MUTED, font=("Segoe UI", 8))
        self.lbl_rever.pack(side="left", padx=(10, 0))

        # ---- o resultado
        self.s_fim = tk.Frame(self.simp, bg=CARD, highlightthickness=1,
                              highlightbackground=OK)
        self.s_fim_t = tk.Label(self.s_fim, text="O seu vídeo está pronto", bg=CARD, fg=OK,
                                font=("Segoe UI Semibold", 13))
        self.s_fim_t.pack(anchor="w", padx=16, pady=(14, 2))
        self.s_fim_d = tk.Label(self.s_fim, text="", bg=CARD, fg=MUTED, font=("Segoe UI", 9),
                                wraplength=520, justify="left")
        self.s_fim_d.pack(anchor="w", padx=16, pady=(0, 10))
        bf = ttk.Frame(self.s_fim, style="Card.TFrame")
        bf.pack(anchor="w", padx=16, pady=(0, 14))
        ttk.Button(bf, text="▶  Ver o vídeo", style="Accent.TButton",
                   command=self.play).pack(side="left")
        ttk.Button(bf, text="Abrir a pasta", style="Ghost.TButton",
                   command=self.open_out).pack(side="left", padx=8)
        ttk.Button(bf, text="Fazer outro", style="Ghost.TButton",
                   command=self.voltar_projetos).pack(side="left")

        # ---- continuar um trabalho, no espaço que sobra
        self.cx_rec_s = ttk.Frame(self.simp, style="Panel.TFrame")
        self.cx_rec_s.pack(fill="both", expand=True, pady=(8, 0))
        ttk.Label(self.cx_rec_s, text="OU CONTINUAR UM TRABALHO",
                  style="MutedP.TLabel").pack(anchor="w", pady=(6, 6))
        self.lista_rec_s = ttk.Frame(self.cx_rec_s, style="Panel.TFrame")
        self.lista_rec_s.pack(fill="both", expand=True)

    def _cartao_simples(self, num: str, titulo: str, ajuda: str, acao):
        """Um passo: número grande, título, uma linha de explicação."""
        c = tk.Frame(self.simp, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        c.pack(fill="x", pady=(0, 10))
        topo = tk.Frame(c, bg=CARD)
        topo.pack(fill="x")
        tk.Label(topo, text=num, bg=CARD, fg=ACC_TXT,
                 font=("Segoe UI Semibold", 20), width=2).pack(side="left", padx=(12, 0),
                                                               pady=(12, 0))
        col = tk.Frame(topo, bg=CARD)
        col.pack(side="left", fill="x", expand=True, pady=(12, 0))
        t = tk.Label(col, text=titulo, bg=CARD, fg=FG, font=("Segoe UI Semibold", 12),
                     anchor="w")
        t.pack(fill="x")
        d = tk.Label(col, text=ajuda, bg=CARD, fg=MUTED, font=("Segoe UI", 9),
                     wraplength=520, justify="left", anchor="w")
        d.pack(fill="x", pady=(1, 12))
        if acao is not None:
            for w in (c, topo, col, t, d):
                w.config(cursor="hand2")
                w.bind("<Button-1>", lambda _e: acao())
        return c, t, d

    # ------------------------------------------------------------------ escolhas simples
    def _simples_tipo(self, chave: str):
        if self.ocupado:
            return
        self.var_est[chave].set(True)
        self._estilo_click(chave)
        self._simples_pintar()

    def _simples_rapido(self):
        if self.ocupado:
            self.var_rapido.set(not self.var_rapido.get())
            return
        self.var_est["cortado"].set(self.var_rapido.get())
        self._estilo_click("cortado")
        self._simples_pintar()

    def _simples_pintar(self):
        """O que está marcado, com borda no acento. Lê os MESMOS var_est do modo completo."""
        for chave, (b, t, d) in getattr(self, "s_tipos", {}).items():
            on = self.var_est[chave].get()
            b.config(highlightbackground=ACC if on else LINE, highlightthickness=2 if on else 1,
                     bg=SEL if on else CARD)
            for w in (t, d):
                w.config(bg=SEL if on else CARD)
            t.config(fg=FG)
        if hasattr(self, "var_rapido"):
            self.var_rapido.set(self.var_est["cortado"].get())
            # "Só as imagens" não tem legenda nenhuma: oferecer um corte que promete
            # "legenda grande" ali seria prometer o que não vai sair
            mudo = self.var_est["mudo"].get()
            self.cb_rapido.config(state="disabled" if mudo else "normal",
                                  fg=OFF if mudo else FG)

    # ------------------------------------------------------------------ a cara do estado
    def _simples_estado(self):
        """Põe nos três cartões o que o estado atual quer dizer, em português de gente."""
        if not getattr(self, "simp", None):
            return
        self.s_t1.config(text=f"Vídeos: {self.folder.name}" if self.folder
                         else "Escolher os vídeos")
        self.s_d1.config(text="Clique para trocar de pasta." if self.folder
                         else "Ponha todos os vídeos numa pasta só e escolha ela aqui.")
        self.s_a1.config(text="Clique aqui para trocar de pasta" if self.folder
                         else "Clique aqui para escolher a pasta")
        self._simples_pintar()
        pronto = bool(self.job and getattr(self.job, "out", None)
                      and Path(self.job.out).exists()) if self.job else False
        rot, _ = self.ACOES[self.acao]
        # conferir só faz sentido com pasta escolhida; sem ela o botão continua à vista,
        # apagado, em vez de sumir e reaparecer
        if getattr(self, "btn_rever", None):
            pode = bool(self.folder) and not self.ocupado
            self.btn_rever.config(state="normal" if pode else "disabled")
            self.lbl_rever.config(text="ver os cortes, os textos e as legendas" if pode
                                  else "disponível depois de escolher a pasta")
        if self.acao == "pasta":
            self.s_t3.config(text="Criar o vídeo")
            self.s_d3.config(text="Escolha a pasta ali em cima para começar.")
            self.btn_simples.config(text="Criar o vídeo", state="disabled")
        elif self.acao in ("analisar", "render"):
            self.s_t3.config(text="Criar o vídeo")
            self.s_d3.config(text="Pode demorar alguns minutos. Dá para deixar rodando e ir "
                                  "fazer outra coisa." if not self.ocupado
                             else "Trabalhando… o quanto falta está no rodapé.")
            self.btn_simples.config(text="Criar o vídeo",
                                    state="disabled" if self.ocupado else "normal")
        else:
            self.s_t3.config(text="Pronto")
            self.s_d3.config(text="O vídeo saiu.")
            self.btn_simples.config(text=rot, state="disabled" if self.ocupado else "normal")
        if self.acao == "ver" and not self.ocupado:
            self.s_fim.pack(fill="x", pady=(4, 0), before=self.cx_rec_s)
            nome = Path(self.job.out).name if (self.job and getattr(self.job, "out", None)) else ""
            self.s_fim_d.config(text=f"{nome}  ·  está na pasta do trabalho. A música você põe "
                                     "no CapCut, como sempre." if nome else "")
        else:
            self.s_fim.pack_forget()

    # ------------------------------------------------------------------ trocar de modo
    def trocar_modo(self):
        if self.ocupado:
            self.var_simples.set(self.simples)   # o menu já tinha virado; desvira
            return
        self.simples = not self.simples
        self.var_simples.set(self.simples)
        tema.gravar_pref("modo_simples", self.simples)
        self._aplicar_modo()

    def _aplicar_modo(self):
        """Mostra uma das duas caras. O estado por baixo é o mesmo nas duas."""
        if self.simples:
            self.lado.pack_forget()
            self.vazio.pack_forget()
            self.faixa.pack_forget()
            self.area.pack_forget()
            self.simp.pack(fill="both", expand=True)
            # o botão do rodapé sai: no modo simples quem age é o cartão 3, e dois
            # botões iguais disputando a mesma tarefa é o que esta tela veio desfazer
            self.btn_acao.pack_forget()
            self._simples_estado()
        else:
            self.simp.pack_forget()
            self.btn_acao.pack(side="right", padx=(22, 0))
            self.lado.pack(side="left", fill="y", before=self.right)
            self._mostrar(bool(self.job and self.job.tl))

    # ------------------------------------------------------------------ topo
    def _build_topo(self):
        """Identidade, o trabalho aberto e o que fazer com o resultado."""
        head = ttk.Frame(self, padding=(22, 16, 22, 12))
        head.pack(fill="x")
        ttk.Label(head, text="Editor de Reels", style="H1.TLabel").pack(side="left")
        self.lbl_job = ttk.Label(head, text="nenhum trabalho aberto", style="Muted.TLabel")
        self.lbl_job.pack(side="left", padx=14)
        # sem isto o trabalho aberto era uma via de mão única: o botão do rodapé já
        # tinha virado "Renderizar" e só fechando o programa dava para trocar de pasta
        self.btn_proj = ttk.Button(head, text="←  Projetos", command=self.voltar_projetos,
                                   state="disabled", style="Ghost.TButton")
        self.btn_proj.pack(side="left")
        Dica(self.btn_proj, "Fecha este trabalho e volta para a lista de projetos")

        self.btn_open = ttk.Button(head, text="Abrir pasta", command=self.open_out,
                                   state="disabled", style="Ghost.TButton")
        self.btn_open.pack(side="right")
        self.btn_play = ttk.Button(head, text="▶ Ver vídeo", command=self.play,
                                   state="disabled", style="Ghost.TButton")
        self.btn_play.pack(side="right", padx=8)
        self.btn_cfg = ttk.Button(head, text="⚙", width=3, command=self._menu_config,
                                  style="Ghost.TButton")
        self.btn_cfg.pack(side="right", padx=(0, 16))
        Dica(self.btn_cfg, "Conta do Claude e atualizações do programa")

    def _menu_config(self):
        """O que se mexe uma vez por mês sai da lateral e mora aqui."""
        m = tk.Menu(self, tearoff=0, bg=CARD, fg=FG, activebackground=SEL,
                    activeforeground=FG, bd=0, font=("Segoe UI", 9))
        m.add_command(label=conta.descrever(), state="disabled")
        m.add_separator()
        m.add_command(label="Minha conta…", command=self.abrir_conta)
        m.add_command(label=self._rotulo_upd, command=self.procurar_atualizacao,
                      state="disabled" if self.ocupado else "normal")
        m.add_separator()
        aparencia = tk.Menu(m, tearoff=0, bg=CARD, fg=FG, activebackground=SEL,
                            activeforeground=FG, bd=0, font=("Segoe UI", 9))
        for chave, rotulo in (("escuro", "Escuro"), ("claro", "Claro")):
            aparencia.add_radiobutton(label=rotulo, value=chave, variable=self.var_tema,
                                      command=lambda k=chave: self.trocar_tema(k),
                                      state="disabled" if self.ocupado else "normal",
                                      selectcolor=FG)
        m.add_cascade(label="Aparência", menu=aparencia)
        m.add_separator()
        m.add_checkbutton(label="Modo simples", variable=self.var_simples,
                          command=self.trocar_modo, selectcolor=FG,
                          state="disabled" if self.ocupado else "normal")
        m.add_command(label="Relatar um problema…", command=lambda: self.relatar_erro())
        try:
            m.tk_popup(self.btn_cfg.winfo_rootx(),
                       self.btn_cfg.winfo_rooty() + self.btn_cfg.winfo_height() + 2)
        finally:
            m.grab_release()

    # ------------------------------------------------------------------ lateral
    def _risco(self, p):
        ttk.Frame(p, height=14, style="Panel.TFrame").pack(fill="x")
        tk.Frame(p, height=1, bg=LINE).pack(fill="x")
        ttk.Frame(p, height=14, style="Panel.TFrame").pack(fill="x")

    def _build_side(self, p):
        """Só duas coisas: onde o trabalho está e o que o vídeo é."""
        self.step_lbls = []
        for i, (n, t) in enumerate(STEPS):
            f = ttk.Frame(p, style="Panel.TFrame")
            f.pack(fill="x", pady=4)
            dot = tk.Canvas(f, width=20, height=20, bg=PANEL, highlightthickness=0)
            dot.pack(side="left")
            lab = ttk.Label(f, text=t, style="MutedP.TLabel")
            lab.pack(side="left", padx=8)
            self.step_lbls.append((dot, lab, n))
        self._paint_steps()

        self._risco(p)
        ttk.Label(p, text="ESTILO DO VÍDEO", style="MutedP.TLabel").pack(anchor="w", pady=(0, 4))
        self.var_est = {}
        for chave, rotulo, ajuda in estilo.OPCOES:
            v = tk.BooleanVar(value=(chave == "produto"))
            self.var_est[chave] = v
            cb = tk.Checkbutton(p, text=rotulo, variable=v,
                                command=lambda k=chave: self._estilo_click(k),
                                bg=PANEL, fg=FG, selectcolor=CARD, activebackground=PANEL,
                                activeforeground=FG, bd=0, font=("Segoe UI", 10), anchor="w",
                                highlightthickness=0)
            cb.pack(fill="x", pady=3)
            Dica(cb, ajuda)

        self._risco(p)
        self.var_claude = tk.BooleanVar(value=True)
        cbc = tk.Checkbutton(p, text="Claude ligado", variable=self.var_claude, bg=PANEL, fg=FG,
                             selectcolor=CARD, activebackground=PANEL, activeforeground=FG, bd=0,
                             font=("Segoe UI", 10), anchor="w", highlightthickness=0,
                             command=self._claude_toggle)
        cbc.pack(fill="x")
        Dica(cbc, "Desligado, o plano sai offline: zero tokens, cortes só pelas regras.")
        self.lbl_claude = ttk.Label(p, text="plano com IA", style="MutedP.TLabel")
        self.lbl_claude.pack(anchor="w", padx=22)

    def _claude_toggle(self):
        self.lbl_claude.config(text="plano com IA" if self.var_claude.get() else "plano offline")

    # ------------------------------------------------------------------ abas
    ABAS = (("seq", "Sequência"), ("cards", "Cards"), ("leg", "Legendas"), ("log", "Registro"))

    def _build_abas(self, parent):
        """Abas desenhadas à mão: um risco embaixo da escolhida, nenhuma caixa."""
        self.area = ttk.Frame(parent)
        barra = ttk.Frame(self.area)
        barra.pack(fill="x")
        self.abas = {}
        for chave, rotulo in self.ABAS:
            cel = tk.Frame(barra, bg=BG, cursor="hand2")
            cel.pack(side="left")
            lab = tk.Label(cel, text=rotulo, bg=BG, fg=MUTED, font=("Segoe UI", 10),
                           padx=15, pady=9)
            lab.pack()
            risco = tk.Frame(cel, height=2, bg=BG)
            risco.pack(fill="x")
            self.abas[chave] = (lab, risco)
            for w in (cel, lab):
                w.bind("<Button-1>", lambda _e, k=chave: self.ver_aba(k))

        self.conteudo = ttk.Frame(self.area, style="Panel.TFrame", padding=14)
        self.conteudo.pack(fill="both", expand=True)
        self.tab_seq = ttk.Frame(self.conteudo, style="Panel.TFrame")
        self.tab_cards = ttk.Frame(self.conteudo, style="Panel.TFrame")
        self.tab_leg = ttk.Frame(self.conteudo, style="Panel.TFrame")
        self.tab_log = ttk.Frame(self.conteudo, style="Panel.TFrame")

    def ver_aba(self, chave: str):
        """Mostra uma aba e marca qual é. Só uma fica no ar por vez."""
        self.aba = chave
        if chave == "leg":
            self._marcar_preset()
            self._gerar_previas()
        for k, (lab, risco) in self.abas.items():
            atual = k == chave
            lab.config(fg=FG if atual else MUTED)
            risco.config(bg=ACC if atual else BG)
        for k, quadro in (("seq", self.tab_seq), ("cards", self.tab_cards),
                          ("leg", self.tab_leg), ("log", self.tab_log)):
            if k == chave:
                quadro.pack(fill="both", expand=True)
            else:
                quadro.pack_forget()

    # ------------------------------------------------------------------ faixa de números
    def _build_faixa(self, parent):
        """Os números do vídeo numa linha fina, onde o olho já está."""
        self.faixa = ttk.Frame(parent, style="Card.TFrame", padding=(14, 8))
        self.info = {}
        for k, lab in (("estilo", "Estilo"), ("dur", "Duração"), ("cards", "Cards"),
                       ("takes", "Trechos"), ("tok", "Tokens"), ("lufs", "Volume")):
            cel = ttk.Frame(self.faixa, style="Card.TFrame")
            cel.pack(side="left", padx=(0, 26))
            tk.Label(cel, text=lab.upper(), bg=CARD, fg=MUTED,
                     font=("Segoe UI", 8)).pack(anchor="w")
            v = tk.Label(cel, text="—", bg=CARD, fg=FG, font=("Segoe UI Semibold", 10))
            v.pack(anchor="w")
            self.info[k] = v
        self.pal = tk.Canvas(self.faixa, width=56, height=14, bg=CARD, highlightthickness=0)
        self.pal.pack(side="right", pady=6)

    # ------------------------------------------------------------------ tela sem trabalho
    def _build_vazio(self, parent):
        """No lugar de uma tabela vazia: por onde começar e o que continuar."""
        self.vazio = ttk.Frame(parent, style="Panel.TFrame", padding=28)
        alvo = tk.Frame(self.vazio, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        alvo.pack(fill="x")
        self.lbl_vazio_t = tk.Label(alvo, text="Comece pela pasta dos brutos", bg=CARD, fg=FG,
                                    font=("Segoe UI Semibold", 13))
        self.lbl_vazio_t.pack(pady=(26, 5))
        self.lbl_vazio_s = tk.Label(alvo, text="Os takes ficam todos numa pasta. O programa lê, "
                                               "transcreve e monta o plano.",
                                    bg=CARD, fg=MUTED, font=("Segoe UI", 9), wraplength=430,
                                    justify="center")
        self.lbl_vazio_s.pack(pady=(0, 14))
        # o botão de ação já está no rodapé: aqui o próprio cartão é o alvo do clique,
        # para não haver dois botões iguais disputando a mesma tarefa
        self.lbl_vazio_a = tk.Label(alvo, text="Clique aqui para escolher a pasta", bg=CARD,
                                    fg=ACC_TXT, font=("Segoe UI Semibold", 10))
        self.lbl_vazio_a.pack(pady=(0, 26))
        alvo.config(cursor="hand2")
        for w in (alvo, self.lbl_vazio_t, self.lbl_vazio_s, self.lbl_vazio_a):
            w.bind("<Button-1>", lambda _e: self.choose())

        ttk.Label(self.vazio, text="CONTINUAR UM TRABALHO", style="MutedP.TLabel").pack(
            anchor="w", pady=(24, 8))
        self.lista_rec = ttk.Frame(self.vazio, style="Panel.TFrame")
        self.lista_rec.pack(fill="both", expand=True)

    def _mostrar(self, com_trabalho: bool):
        """Troca o centro da janela entre o conteúdo editável e a tela de começo."""
        if getattr(self, "simples", False):
            # no modo simples quem manda na tela é _aplicar_modo; empacotar aqui faria
            # as duas caras aparecerem juntas
            self._simples_estado()
            if not com_trabalho:
                self._refresh_recent()
            return
        if com_trabalho:
            self.vazio.pack_forget()
            self.faixa.pack(fill="x", pady=(0, 10))
            self.area.pack(fill="both", expand=True)
        else:
            self.area.pack_forget()
            self.faixa.pack_forget()
            self.vazio.pack(fill="both", expand=True)
            self._refresh_recent()

    def _estado_vazio(self):
        """A tela de começo muda de texto depois que a pasta foi escolhida."""
        if self.folder:
            self.lbl_vazio_t.config(text=f"Pronto para analisar: {self.folder.name}")
            self.lbl_vazio_s.config(text="Confira o estilo na lateral e clique em "
                                         "Analisar e planejar, no canto de baixo.")
            self.lbl_vazio_a.config(text="Clique aqui para trocar de pasta")
        else:
            self.lbl_vazio_t.config(text="Comece pela pasta dos brutos")
            self.lbl_vazio_s.config(text="Os takes ficam todos numa pasta. O programa lê, "
                                         "transcreve e monta o plano.")
            self.lbl_vazio_a.config(text="Clique aqui para escolher a pasta")

    # ------------------------------------------------------------------ rodapé e ação única
    def _build_rodape(self):
        """Progresso e estado à esquerda; um único botão de ação à direita."""
        foot = ttk.Frame(self, padding=(22, 12, 22, 16))
        foot.pack(fill="x")
        self.btn_acao = ttk.Button(foot, text="Escolher pasta…", command=self._acao,
                                   style="Accent.TButton", width=20)
        self.btn_acao.pack(side="right", padx=(22, 0))
        barra = ttk.Frame(foot)
        barra.pack(side="left", fill="x", expand=True)
        # a barra só aparece enquanto há trabalho: parada e vazia, ela só ocupava espaço
        self.pb = ttk.Progressbar(barra, mode="determinate", maximum=100)
        self.linha_st = ttk.Frame(barra)
        self.linha_st.pack(fill="x")
        self.lbl_st = ttk.Label(self.linha_st, text="Escolha a pasta com os takes brutos.",
                                style="Muted.TLabel")
        self.lbl_st.pack(side="left")
        self.lbl_eta = ttk.Label(self.linha_st, text="", style="Muted.TLabel")
        self.lbl_eta.pack(side="right")

    def _set_acao(self, nome: str):
        """Um botão só: o rótulo diz o que fazer agora, e ele nunca muda de lugar."""
        self.acao = nome
        self.btn_acao.config(text=self.ACOES[nome][0],
                             state="disabled" if self.ocupado else "normal")
        self._simples_estado()

    def _acao(self):
        getattr(self, self.ACOES[self.acao][1])()

    def _pintar_tags(self):
        """As cores das linhas das tabelas. Ficam juntas porque o tema as refaz."""
        self.tree.tag_configure("off", foreground=OFF)
        self.tree.tag_configure("take", background=HEAD)
        self.ctree.tag_configure("off", foreground=OFF)
        self.ltree.tag_configure("edit", foreground=OK)

    def _repintar(self, w, de_para: dict[str, str]):
        """Troca, em cada widget comum, as cores do tema antigo pelas do novo.

        Os widgets ttk não entram aqui: `_style()` já os repinta sozinho.
        """
        for opcao in _OPCOES_DE_COR:
            try:
                nova = de_para.get(str(w.cget(opcao)))
            except Exception:
                continue
            if nova:
                try:
                    w.config(**{opcao: nova})
                except Exception:
                    pass
        for filho in w.winfo_children():
            self._repintar(filho, de_para)

    def trocar_tema(self, nome: str):
        """Claro ou escuro, sem fechar nem piscar a janela.

        A janela continua a mesma: `_style()` repinta tudo que é ttk, o passeio
        pelos filhos troca a cor dos widgets comuns e o que é desenhado — as
        bolinhas dos passos, a faixa de cores — é redesenhado pelos métodos que
        já existiam. Refazer a janela inteira funcionava, mas ela sumia e voltava,
        e parecia que o programa tinha reiniciado.
        """
        if self.ocupado or nome == tema.atual():
            self.var_tema.set(tema.atual())
            return
        antigas = tema.cores()          # o que está na tela neste instante
        tema.salvar(nome)
        self.var_tema.set(nome)
        _cores()
        novas = tema.cores()
        de_para = {antigas[p]: novas[p] for p in _REPINTAVEIS}

        self.configure(bg=BG)
        self._style()
        self._repintar(self, de_para)
        self._pintar_tags()
        self._paint_steps()
        self.ver_aba(self.aba)
        if self.job:
            self._paint_presets()

    # ------------------------------------------------------------------ conta e atualização
    def abrir_conta(self):
        """Janela onde cada pessoa liga a conta do Claude dela neste computador."""
        ContaDialog(self, ao_salvar=self._conta_mudou)

    def _conta_mudou(self):
        self.lbl_conta.config(text=conta.descrever())

    def _upd_pronto(self, pronto: bool = True, texto: str = "Checar atualizações"):
        """O botão virou item do menu da engrenagem: o estado vai no rótulo e na barra."""
        self._rotulo_upd = texto
        if not pronto:
            self.lbl_st.config(text=texto)

    def procurar_atualizacao(self):
        """Um clique: checa no GitHub, instala e reabre o programa já na versão nova."""
        if self.ocupado:
            messagebox.showinfo("Atualização",
                                "Tem um trabalho rodando. Espere ele terminar para atualizar.")
            return
        self._upd_pronto(False, "Checando…")
        self.log(f"Checando se há versão nova (esta é a {versao.CODIGO})...")

        def trabalho():
            # A checagem fala com o GitHub ANTES de olhar o que já está no disco. Na ordem
            # contrária, uma camada baixada e nunca ativada virava o teto do programa: ele
            # anunciava a versão que estava no disco, voltava, e nunca enxergava a que
            # acabara de sair -- a atualização parecia emperrada numa versão velha.
            try:
                info = atualizacao.verificar()
            except Exception as e:
                pend = atualizacao.pendente()
                fim = (f"\n\nA versão {pend} já está baixada aqui e entra quando o programa "
                       "abrir de novo." if pend
                       else "\n\nVeja se este computador está na internet.")
                self.q.put(("done", lambda e=e, f=fim: self._aviso_upd(
                    f"Não deu para checar agora.\n\n{e}{f}", alerta=True)))
                return
            if not info:
                pend = atualizacao.pendente()
                if pend:
                    # a mais nova do GitHub já está aqui: reiniciar resolve, baixar de novo não
                    self.q.put(("done", lambda p=pend: self._reiniciar_pendente(p)))
                    return
                self.q.put(("done", lambda: self._aviso_upd(
                    f"Você já está na versão mais nova ({versao.CODIGO}).\n\n"
                    "É o que o GitHub está entregando agora para este computador.")))
                return
            self.q.put(("done", lambda i=info: self._confirmar_atualizacao(i)))

        threading.Thread(target=trabalho, daemon=True).start()

    def _reiniciar_pendente(self, pend: str):
        """A mais nova que existe já está baixada aqui, só não entrou ainda."""
        self._upd_pronto()
        self.log(f"A versão {pend} já está baixada neste computador, mas o programa ainda "
                 f"está rodando a {versao.CODIGO}.")
        if messagebox.askyesno("Atualização",
                               f"A versão {pend} já está baixada aqui, mas o programa está "
                               f"rodando a {versao.CODIGO}.\n\nEla entra quando o programa "
                               "abrir de novo. Reiniciar agora?"):
            self._atualizou(pend, ja_instalada=True)

    def _aviso_upd(self, msg: str, alerta: bool = False):
        """Devolve o botão ao normal e conta o que aconteceu."""
        self._upd_pronto()
        self.log(msg.splitlines()[0])
        (messagebox.showwarning if alerta else messagebox.showinfo)("Atualização", msg)

    def _confirmar_atualizacao(self, info: dict):
        self._upd_pronto()
        nova = str(info["codigo"])
        if atualizacao.modo_desenvolvimento():
            # Aqui o código que roda é o do clone do Git. Baixar uma camada por cima
            # esconderia o que ainda não foi commitado, então só avisamos.
            self._aviso_upd(
                f"Versão {nova} disponível no GitHub (esta cópia é a {versao.CODIGO}).\n\n"
                "Este programa está rodando do código-fonte, da pasta do projeto, "
                "então a atualização aqui é pelo Git:\n\n    git pull\n\n"
                "O download pelo botão é para quem usa o programa instalado.")
            return
        if not info.get("serve", True):
            self._aviso_upd(
                f"A versão {nova} precisa de um instalador mais novo "
                f"(mínimo {info['runtime_minimo']}; este é o {arranque.versao_runtime()}).\n\n"
                "Baixe o instalador novo do Editor de Reels.")
            return
        notas = str(info.get("notas", "")).strip()
        texto = f"Versão {nova} disponível (você tem a {versao.CODIGO})."
        pend = atualizacao.pendente()
        if pend and pend != nova:
            texto += (f" A {pend}, baixada antes e que nunca chegou a entrar, fica para trás: "
                      f"quem entra é a {nova}.")
        if notas:
            texto += f"\n\n{notas}"
        texto += "\n\nBaixar e instalar agora?"
        if not messagebox.askyesno("Atualização", texto):
            self.log(f"Versão {nova} disponível. Você escolheu não atualizar agora.")
            return

        self._upd_pronto(False, "Atualizando…")

        def trabalho():
            try:
                atualizacao.instalar(info, self.log)
                self.q.put(("done", lambda: self._atualizou(nova)))
            except Exception as e:
                self.q.put(("done", lambda e=e: self._aviso_upd(
                    f"Não deu para instalar.\n\n{e}", alerta=True)))

        threading.Thread(target=trabalho, daemon=True).start()

    def _atualizou(self, nova: str, ja_instalada: bool = False):
        """Instalado. O programa se fecha e abre de novo na versão nova."""
        self._upd_pronto()
        if not ja_instalada and not messagebox.askyesno(
                "Atualização",
                f"Versão {nova} instalada.\n\n"
                "O programa precisa abrir de novo para usá-la. Reiniciar agora?"):
            self.log(f"Versão {nova} instalada. Ela entra na próxima vez que abrir o programa.")
            return
        try:
            atualizacao.reiniciar()
        except Exception as e:
            messagebox.showwarning(
                "Atualização",
                f"A versão {nova} ficou instalada, mas não deu para reabrir o programa "
                f"sozinho.\n\n{e}\n\nFeche e abra o Editor de Reels.")
            return
        self.destroy()
        os._exit(0)      # o processo novo já nasceu; este sai sem esperar as threads

    def _paint_steps(self):
        for i, (dot, lab, n) in enumerate(self.step_lbls):
            dot.delete("all")
            done, cur = i < self.step, i == self.step
            fill = OK if done else (ACC if cur else BTN)
            dot.create_oval(3, 3, 19, 19, fill=fill, outline="")
            dot.create_text(11, 11, text="✓" if done else n,
                            fill=ON_ACC if (done or cur) else MUTED,
                            font=("Segoe UI Semibold", 9))
            lab.configure(foreground=FG if (done or cur) else MUTED)

    def _set_step(self, i: int):
        self.step = i
        self._paint_steps()

    def _build_seq(self):
        f = self.tab_seq
        ttk.Label(f, text="Espaço (ou clique duplo) tira e devolve uma frase · na linha do take, "
                          "tira o take inteiro · clique duplo na coluna Apoio troca o B-roll",
                  style="MutedP.TLabel").pack(anchor="w", pady=(0, 10))
        w = ttk.Frame(f, style="Panel.TFrame")
        w.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(w, columns=("dur", "apoio"), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Take / frase")
        self.tree.heading("dur", text="Tempo")
        self.tree.heading("apoio", text="Apoio")
        self.tree.column("#0", width=700)
        self.tree.column("dur", width=90, anchor="center")
        self.tree.column("apoio", width=110, anchor="center")
        sb = ttk.Scrollbar(w, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<space>", self._toggle)
        self.tree.bind("<Double-1>", self._tree_click)

    def _build_cards(self):
        f = self.tab_cards
        head = ttk.Frame(f, style="Panel.TFrame")
        head.pack(fill="x", pady=(0, 10))
        ttk.Label(head, text="Clique para ver a prévia · clique duplo para editar · espaço desliga",
                  style="MutedP.TLabel").pack(side="left")
        split = ttk.Frame(f, style="Panel.TFrame")
        split.pack(fill="both", expand=True)
        left = ttk.Frame(split, style="Panel.TFrame")
        left.pack(side="left", fill="both", expand=True)
        self.ctree = ttk.Treeview(left, columns=("t", "tipo", "texto"), show="headings", selectmode="browse")
        for c, t, w_ in (("t", "Entra", 70), ("tipo", "Tipo", 90), ("texto", "Texto", 430)):
            self.ctree.heading(c, text=t)
            self.ctree.column(c, width=w_, anchor="w" if c == "texto" else "center")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.ctree.yview)
        self.ctree.configure(yscrollcommand=sb.set)
        self.ctree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.ctree.bind("<<TreeviewSelect>>", self._show_preview)
        self.ctree.bind("<Double-1>", self._edit_card)
        self.ctree.bind("<space>", self._toggle_card)

        right = self._coluna_rolavel(split)
        self.canvas = tk.Canvas(right, width=PREV_W, height=PREV_H, bg=CARD, highlightthickness=0)
        self.canvas.pack()
        self.lbl_prev = ttk.Label(right, text="selecione um card", style="MutedP.TLabel", wraplength=PREV_W)
        self.lbl_prev.pack(pady=(6, 8))
        self._ligar_arrasto()
        ttk.Button(right, text="Editar texto", command=self._edit_card, style="Ghost.TButton").pack(fill="x", pady=2)
        ttk.Button(right, text="Remover card", command=self._del_card, style="Ghost.TButton").pack(fill="x", pady=2)
        self._build_mover(right)
        self._build_cores(right)
        self._rolar_com_roda(right)

    def _coluna_rolavel(self, pai):
        """A coluna da prévia, que rola quando a janela é mais baixa que o conteúdo.

        A prévia do card, os botões e a cor dos cards somam ~650 px empilhados. Em
        janela baixa o pack simplesmente não desenha o que passa do fim: a pessoa vê
        a prévia e os dois botões, e a parte da cor não existe na tela — sem aviso
        nenhum, como se a versão fosse outra. Com a rolagem, o que não cabe continua
        alcançável, e a barra só aparece quando falta altura.
        """
        caixa = ttk.Frame(pai, style="Panel.TFrame")
        caixa.pack(side="right", fill="y")
        cv = tk.Canvas(caixa, width=PREV_W + 14, bg=PANEL, highlightthickness=0, bd=0)
        self._cores_sb = ttk.Scrollbar(caixa, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=self._cores_sb.set)
        cv.pack(side="left", fill="both", expand=True)
        dentro = ttk.Frame(cv, style="Panel.TFrame", padding=(14, 0, 0, 0))
        jan = cv.create_window((0, 0), window=dentro, anchor="nw")

        def _medir(_e=None):
            cv.configure(scrollregion=cv.bbox("all"))
            falta = dentro.winfo_reqheight() > cv.winfo_height()
            if falta and not self._cores_sb.winfo_ismapped():
                self._cores_sb.pack(side="right", fill="y")
            elif not falta and self._cores_sb.winfo_ismapped():
                self._cores_sb.pack_forget()
                cv.yview_moveto(0)

        dentro.bind("<Configure>", _medir)
        cv.bind("<Configure>", lambda e: (cv.itemconfigure(jan, width=e.width), _medir()))
        self._cores_cv_rol = cv
        return dentro

    def _rolar_com_roda(self, w):
        """Liga a roda do mouse na coluna da prévia, nela e em cada filho.

        O <Enter> do canvas não serve sozinho: o quadro de dentro é filho dele, e
        entrar no filho já conta como sair do canvas. Por isso a roda é ligada em
        cada widget, e não em `bind_all`, que roubaria a roda das tabelas.
        """
        cv = self._cores_cv_rol

        def _roda(e):
            if self._cores_sb.winfo_ismapped():
                cv.yview_scroll(-1 if e.delta > 0 else 1, "units")
            return "break"

        for alvo in (cv, w, *self._descendentes(w)):
            alvo.bind("<MouseWheel>", _roda)
            alvo.bind("<Button-4>", lambda _e: cv.yview_scroll(-1, "units"))
            alvo.bind("<Button-5>", lambda _e: cv.yview_scroll(1, "units"))

    def _descendentes(self, w):
        for filho in w.winfo_children():
            yield filho
            yield from self._descendentes(filho)

    # ------------------------------------------------------------------ mover o card
    def _build_mover(self, p):
        """Tirar o card do rosto de quem fala, arrastando na prévia.

        A conta automática lê o rosto no frame em que o card entra e põe o card acima
        da cabeça. Quando a pessoa se mexe no meio da frase, ou quando há duas pessoas
        na cena, o card cai no rosto mesmo assim — e aí quem decide é quem está vendo.
        """
        ttk.Label(p, text="POSIÇÃO DO CARD", style="MutedP.TLabel").pack(anchor="w", pady=(12, 3))
        ttk.Label(p, text="arraste na prévia · setas ajustam fino (Shift = passo maior)",
                  style="MutedP.TLabel", wraplength=PREV_W).pack(anchor="w")
        self.btn_pos_auto = ttk.Button(p, text="Voltar à posição automática",
                                       style="Ghost.TButton", command=self._pos_auto,
                                       state="disabled")
        self.btn_pos_auto.pack(fill="x", pady=(5, 2))
        self.lbl_pos = ttk.Label(p, text="", style="MutedP.TLabel", wraplength=PREV_W)
        self.lbl_pos.pack(anchor="w")

    def _ligar_arrasto(self):
        """A prévia vira alvo de arrasto: pressiona, arrasta, solta."""
        cv = self.canvas
        cv.config(cursor="fleur", takefocus=True)
        cv.bind("<Button-1>", self._arrasto_inicio)
        cv.bind("<B1-Motion>", self._arrasto_move)
        cv.bind("<ButtonRelease-1>", self._arrasto_fim)
        for tecla, dx, dy in (("Up", 0, -1), ("Down", 0, 1), ("Left", -1, 0), ("Right", 1, 0)):
            cv.bind(f"<{tecla}>", lambda _e, dx=dx, dy=dy: self._mover_card(dx * 8, dy * 8))
            cv.bind(f"<Shift-{tecla}>", lambda _e, dx=dx, dy=dy: self._mover_card(dx * 40, dy * 40))

    @property
    def _fator(self) -> float:
        """Quantos pixels do vídeo cabem em um pixel da prévia."""
        return config.OUT_W / float(PREV_W)

    def _arrasto_inicio(self, e):
        self.canvas.focus_set()
        self._arr = (e.x, e.y) if self._card_sel() else None

    def _arrasto_move(self, e):
        """Contorno pontilhado onde o card vai parar, sem refazer a prévia a cada pixel."""
        if not self._arr or not self._caixa_card:
            return
        x0, y0, x1, y1 = [v / self._fator for v in self._caixa_card]
        dx, dy = e.x - self._arr[0], e.y - self._arr[1]
        if not self._pode_x():
            dx = 0
        self.canvas.delete("fantasma")
        self.canvas.create_rectangle(x0 + dx, y0 + dy, x1 + dx, y1 + dy,
                                     outline=ACC, width=2, dash=(4, 3), tags="fantasma")

    def _arrasto_fim(self, e):
        if not self._arr:
            return
        dx, dy = e.x - self._arr[0], e.y - self._arr[1]
        self._arr = None
        self.canvas.delete("fantasma")
        if abs(dx) < 2 and abs(dy) < 2:        # foi clique, não arrasto
            return
        self._mover_card(dx * self._fator, dy * self._fator)

    def _pode_x(self) -> bool:
        """Só a cartela do documentário anda de lado: o resto é centralizado no vídeo."""
        c = self._tl_card_sel()
        return bool(c and (c.get("area") or {}).get("align") == "left")

    def _tl_card_sel(self) -> dict | None:
        iid = self.ctree.focus()
        if not iid or not self.job:
            return None
        return self.job.tl["cards"][int(iid)]

    def _mover_card(self, dx: float, dy: float):
        """Guarda no plano a posição deste card, em pixels do vídeo (1080x1920)."""
        c, pc = self._tl_card_sel(), self._card_sel()
        if not c or not pc:
            return
        area = c.get("area") or {}
        pos = {"anchor": area.get("anchor", "top"),
               "y": int(round(area.get("y", 220) + dy))}
        if self._pode_x():
            pos["x"] = int(round(area.get("x", 92) + dx))
        pc["pos"] = pos
        self.edits += 1
        self.log(f"Card movido para y={pos['y']} px"
                 + (f", x={pos['x']} px" if "x" in pos else "") + " (vale só para este card).")
        self._rebuild()
        self._show_preview()

    def _pos_auto(self):
        """Devolve este card à conta automática (acima da cabeça de quem fala)."""
        pc = self._card_sel()
        if not pc:
            messagebox.showinfo("Posição do card", "Selecione um card na lista primeiro.")
            return
        if not pc.pop("pos", None):
            return
        self.edits += 1
        self.log("Card voltou à posição automática.")
        self._rebuild()
        self._show_preview()

    def _mostrar_pos(self, c: dict):
        """Diz, embaixo da prévia, se a posição é a automática ou a escolhida à mão."""
        area = c.get("area") or {}
        onde = "topo" if area.get("anchor", "top") == "top" else "base"
        if area.get("manual"):
            txt = f"posição escolhida por você · {onde} em y={area.get('y')} px"
        else:
            txt = f"posição automática · {onde} em y={area.get('y')} px"
        self.lbl_pos.config(text=txt)
        self.btn_pos_auto.config(state="normal" if area.get("manual") else "disabled")

    # ------------------------------------------------------------------ cores
    def _build_cores(self, p):
        """Troca a cor dos cards: temas prontos, cor livre, no vídeo todo ou em um card."""
        ttk.Label(p, text="COR DOS CARDS", style="MutedP.TLabel").pack(anchor="w", pady=(12, 3))
        self.cores_cv = tk.Canvas(p, width=PREV_W, height=26, bg=PANEL, highlightthickness=0)
        self.cores_cv.pack()
        self.cores_cv.bind("<Button-1>", self._preset_click)
        row = ttk.Frame(p, style="Panel.TFrame")
        row.pack(fill="x", pady=(6, 0))
        self.btn_cor = {}
        for k, lab in (("primaria", "Principal"), ("secundaria", "Fecho")):
            b = tk.Button(row, text=lab, bg=CARD, fg=FG, bd=0, highlightthickness=0, pady=4,
                          activebackground=CARD, font=("Segoe UI", 8),
                          command=lambda k=k: self._pick_cor(k))
            b.pack(side="left", expand=True, fill="x", padx=(0, 3) if k == "primaria" else (3, 0))
            self.btn_cor[k] = b
        self.var_so_card = tk.BooleanVar(value=False)
        tk.Checkbutton(p, text="so no card selecionado", variable=self.var_so_card, bg=PANEL, fg=FG,
                       selectcolor=CARD, activebackground=PANEL, activeforeground=FG, bd=0,
                       font=("Segoe UI", 9), anchor="w", highlightthickness=0,
                       command=self._paint_presets).pack(fill="x", pady=(5, 0))
        ttk.Button(p, text="Guardar como cor da marca", style="Ghost.TButton",
                   command=self._cor_marca).pack(fill="x", pady=2)
        self.lbl_cor = ttk.Label(p, text="", style="MutedP.TLabel", wraplength=PREV_W)
        self.lbl_cor.pack(anchor="w")
        self._paint_presets()

    def _presets(self) -> list[tuple[str, str, str]]:
        """Temas do seletor. A cor da marca, se conhecida, vem na frente."""
        lst = list(config.PALETAS)
        hit = memory.brand_for(self.job.name) if self.job else None
        if hit and hit[1].get("primaria"):
            lst.insert(0, (hit[0][:10], hit[1]["primaria"], hit[1].get("secundaria", hit[1]["primaria"])))
        return lst

    def _card_sel(self) -> dict | None:
        """O card do plano que corresponde à linha selecionada na lista."""
        iid = self.ctree.focus()
        if not iid or not self.job:
            return None
        return self._plan_card(self.job.tl["cards"][int(iid)])

    def _cores_atuais(self) -> dict:
        """Cor que vale agora: a do card selecionado, se tiver; senão a do vídeo."""
        if not self.job or not self.job.plan:
            return {"primaria": "#FF1F8E", "secundaria": "#C2006A"}
        if self.var_so_card.get():
            pc = self._card_sel()
            if pc and pc.get("cor"):
                return dict(pc["cor"])
        return dict(self.job.plan["paleta"])

    def _paint_presets(self):
        """Repinta a faixa de temas e os dois botões de cor livre."""
        cv = self.cores_cv
        cv.delete("all")
        cur = self._cores_atuais()
        lst = self._presets()
        n = max(1, len(lst))
        w = (PREV_W - 3 * (n - 1)) / n
        self._preset_hit = []
        for i, (nome, p1, p2) in enumerate(lst):
            x = i * (w + 3)
            cv.create_rectangle(x, 0, x + w, 17, fill=p1, outline="")
            cv.create_rectangle(x, 17, x + w, 24, fill=p2, outline="")
            if p1.lower() == cur["primaria"].lower():
                cv.create_rectangle(x + 1, 1, x + w - 1, 24, outline=RING, width=2)
            self._preset_hit.append((x, x + w, p1, p2, nome))
        for k, lab in (("primaria", "Principal"), ("secundaria", "Fecho")):
            c = cur[k]
            self.btn_cor[k].config(bg=c, activebackground=c, text=f"{lab}  {c.upper()}",
                                   fg="#111111" if _claro(c) else "#ffffff")
        alvo = "este card" if self.var_so_card.get() else "todos os cards"
        aviso = "  ·  clara: o texto branco pode sumir" if _claro(cur["primaria"]) else ""
        self.lbl_cor.config(text=f"vale para {alvo}{aviso}")

    def _preset_click(self, e):
        for x0, x1, p1, p2, _n in getattr(self, "_preset_hit", []):
            if x0 <= e.x <= x1:
                self._aplica_cor(p1, p2)
                return

    def _pick_cor(self, chave: str):
        if not self.job or not self.job.plan:
            return
        cur = self._cores_atuais()
        _rgb, hexa = colorchooser.askcolor(color=cur[chave], parent=self,
                                           title="Cor principal" if chave == "primaria" else "Cor de fecho")
        if not hexa:
            return
        cur[chave] = hexa.upper()
        self._aplica_cor(cur["primaria"], cur["secundaria"])

    def _aplica_cor(self, p1: str, p2: str):
        if not self.job or not self.job.plan:
            return
        if self.var_so_card.get():
            pc = self._card_sel()
            if not pc:
                messagebox.showinfo("Cor do card", "Selecione um card na lista primeiro.")
                return
            pc["cor"] = {"primaria": p1, "secundaria": p2}
            self.log(f"Cor só deste card: {p1} / {p2}")
        else:
            for pc in self.job.plan.get("cards", []):
                pc.pop("cor", None)            # a cor do vídeo volta a valer para todos
            self.job.set_paleta(p1, p2)
        self.edits += 1
        self._rebuild()
        self._show_preview()

    def _cor_marca(self):
        """Guarda a cor do vídeo como cor da marca: os próximos vídeos já nascem com ela."""
        if not self.job or not self.job.plan:
            return
        pal = self.job.plan["paleta"]
        hit = memory.brand_for(self.job.name)
        nome = hit[0] if hit else (self.job.name.split() or [self.job.name])[0].lower()
        memory.save_brand(nome, pal["primaria"], pal["secundaria"])
        self.log(f"Cor guardada para a marca \u201c{nome}\u201d: {pal['primaria']} / {pal['secundaria']}")
        self.lbl_cor.config(text=f"guardado para \u201c{nome}\u201d")
        self._paint_presets()

    # ------------------------------------------------------------------ estilo
    def _estilo_sel(self) -> list[str]:
        return [k for k, v in self.var_est.items() if v.get()]

    def _estilo_click(self, chave: str):
        """Produto, Evento e Sem áudio se excluem entre si, e os ritmos entre si.

        O ritmo soma com qualquer acabamento, mas dois ritmos ao mesmo tempo não
        querem dizer nada: um fecharia o vídeo em 45 s enquanto o outro não crava
        duração. Marcar um desmarca o outro; nenhum marcado é o ritmo padrão.
        """
        if chave in estilo.TIPOS:
            outros = [t for t in estilo.TIPOS if t != chave]
            if self.var_est[chave].get():
                for o in outros:
                    self.var_est[o].set(False)
            elif not any(self.var_est[o].get() for o in outros):
                self.var_est[chave].set(True)          # sempre um dos três marcado
        elif chave in estilo.RITMOS and self.var_est[chave].get():
            for o in estilo.RITMOS:
                if o != chave:
                    self.var_est[o].set(False)
        sel = self._estilo_sel()
        est = estilo.resolver(sel)
        if "mudo" in sel:
            self.log("Sem áudio: o programa não vai transcrever nada. O corte sai rápido, com "
                     "zoom e transição, sem trilha e sem legenda — a música entra no CapCut.")
        if self.job:
            self.job.set_estilo(sel)
            if self.job.plan:
                self._rebuild()
        self.info["estilo"].config(text=est["nome"])
        self.lbl_st.config(text="Estilo: " + estilo.descricao(est))

    def _estilo_set(self, sel):
        for k, v in self.var_est.items():
            v.set(k in sel)
        self.info["estilo"].config(text=estilo.resolver(sel)["nome"])

    # ------------------------------------------------------------------ legendas
    def _build_legendas(self):
        f = self.tab_leg
        head = ttk.Frame(f, style="Panel.TFrame")
        head.pack(fill="x", pady=(0, 10))
        ttk.Label(head, text="Clique duplo (ou Enter) corrige o texto · o que você corrige aqui "
                             "o programa escreve certo no próximo vídeo",
                  style="MutedP.TLabel").pack(side="left")
        ttk.Button(head, text="Refazer da transcrição", command=self._legendas_refazer,
                   style="Ghost.TButton").pack(side="right")
        self.var_leg = tk.BooleanVar(value=config.LEGENDA_LIGADA)
        tk.Checkbutton(head, text="Legenda no vídeo", variable=self.var_leg, command=self._legenda_toggle,
                       bg=PANEL, fg=FG, selectcolor=CARD, activebackground=PANEL, activeforeground=FG,
                       bd=0, font=("Segoe UI", 9), highlightthickness=0).pack(side="right", padx=12)
        self._montar_galeria(f)
        w = ttk.Frame(f, style="Panel.TFrame")
        w.pack(fill="both", expand=True)
        self.ltree = ttk.Treeview(w, columns=("t", "texto"), show="headings", selectmode="browse")
        for c, t, lar in (("t", "Entra", 90), ("texto", "Texto da legenda", 680)):
            self.ltree.heading(c, text=t)
            self.ltree.column(c, width=lar, anchor="center" if c == "t" else "w")
        sb = ttk.Scrollbar(w, orient="vertical", command=self.ltree.yview)
        self.ltree.configure(yscrollcommand=sb.set)
        self.ltree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.ltree.bind("<Double-1>", self._edit_legenda)
        self.ltree.bind("<Return>", self._edit_legenda)

    # ------------------------------------------------------------------ estilo da legenda
    def _montar_galeria(self, pai):
        """As três fontes, lado a lado, animando em cima do material deste vídeo.

        A legenda é movimento: uma foto parada não mostra a troca do bloco, que é
        metade do que se está escolhendo. E a amostra sai do próprio vídeo da pessoa
        de propósito — fonte se julga na frase dela, não num "Lorem ipsum".
        """
        gal = ttk.Frame(pai, style="Panel.TFrame")
        gal.pack(fill="x", pady=(0, 12))
        ttk.Label(gal, text="FONTE DO VÍDEO  ·  clique para usar na legenda e nos cards",
                  style="MutedP.TLabel").pack(anchor="w", pady=(0, 6))
        linha = ttk.Frame(gal, style="Panel.TFrame")
        linha.pack(fill="x")
        self.leg_canvas, self.leg_quadros, self.leg_i, self.leg_rotulo = {}, {}, {}, {}
        self._leg_anim = False
        for nome, pr in config.PRESETS_LEGENDA.items():
            col = ttk.Frame(linha, style="Panel.TFrame")
            col.pack(side="left", padx=(0, 12))
            cv = tk.Canvas(col, width=LEG_W, height=LEG_H, bg=CARD, bd=0,
                           highlightthickness=2, highlightbackground=LINE, cursor="hand2")
            cv.pack()
            cv.create_text(LEG_W // 2, LEG_H // 2, text="gerando…", fill=MUTED,
                           font=("Segoe UI", 9))
            rot = ttk.Label(col, text=pr["nome"], style="MutedP.TLabel")
            rot.pack(anchor="w", pady=(4, 0))
            desc = tk.Label(col, text=pr.get("descricao", ""), bg=PANEL, fg=MUTED,
                            font=("Segoe UI", 8), wraplength=LEG_W, justify="left",
                            cursor="hand2")
            desc.pack(anchor="w")
            cv.bind("<Button-1>", lambda _e, n=nome: self._escolher_preset(n))
            rot.bind("<Button-1>", lambda _e, n=nome: self._escolher_preset(n))
            desc.bind("<Button-1>", lambda _e, n=nome: self._escolher_preset(n))
            Dica(cv, pr.get("descricao", ""))
            self.leg_canvas[nome] = cv
            self.leg_rotulo[nome] = rot

    def _preset_atual(self) -> str:
        doc = captions.load(self.job.dir) if self.job else None
        return captions.preset_nome(self.job.est if self.job else None, doc)

    def _marcar_preset(self):
        """Contorno no acento marca o escolhido — sem isso ninguém sabe qual está valendo."""
        atual = self._preset_atual()
        for nome, cv in getattr(self, "leg_canvas", {}).items():
            cv.config(highlightbackground=ACC if nome == atual else LINE,
                      highlightthickness=3 if nome == atual else 2)

    def _gerar_previas(self):
        """Renderiza as quatro tiras em segundo plano. Prévia é conforto: se falhar,
        a miniatura avisa e o resto da janela continua igual."""
        if not getattr(self, "leg_canvas", None) or getattr(self, "_leg_gerando", False):
            return
        self._leg_gerando = True
        job = self.job
        paleta = (job.plan or {}).get("paleta") if job else None
        est = job.est if job else None
        pasta = config.DATA_DIR / "previa-legenda"

        def work():
            for nome in list(config.PRESETS_LEGENDA):
                try:
                    qs = previa_legenda.gerar(pasta / nome, nome, job, paleta, est, largura=LEG_W)
                except Exception:
                    qs = []
                self.q.put(("done", lambda n=nome, q=qs: self._set_previa(n, q)))
            self.q.put(("done", lambda: setattr(self, "_leg_gerando", False)))
        threading.Thread(target=work, daemon=True).start()

    def _set_previa(self, nome: str, quadros: list):
        cv = self.leg_canvas.get(nome)
        if cv is None:
            return
        if not quadros:
            cv.delete("all")
            cv.create_text(LEG_W // 2, LEG_H // 2, text="prévia indisponível", fill=MUTED,
                           font=("Segoe UI", 8))
            return
        self.leg_quadros[nome] = [tk.PhotoImage(file=str(q)) for q in quadros]
        self.leg_i[nome] = 0
        self._marcar_preset()
        if not self._leg_anim:
            self._leg_anim = True
            self._animar_previas()

    def _animar_previas(self):
        """Troca o quadro das miniaturas. Reagenda SEMPRE: uma exceção aqui dentro
        mataria a animação para sempre, do mesmo jeito que matava a bomba de eventos."""
        try:
            for nome, quadros in self.leg_quadros.items():
                cv = self.leg_canvas.get(nome)
                if not quadros or cv is None:
                    continue
                i = (self.leg_i.get(nome, 0) + 1) % len(quadros)
                self.leg_i[nome] = i
                cv.delete("all")
                cv.create_image(LEG_W // 2, LEG_H // 2, image=quadros[i])
        except Exception:
            pass
        self.after(int(1000 / previa_legenda.FPS), self._animar_previas)

    def _escolher_preset(self, nome: str):
        if not self.job or not self.job.tl:
            messagebox.showinfo("Estilo da legenda",
                                "Abra um trabalho e gere o plano primeiro.")
            return
        doc = self._legendas_doc()
        if doc is None or doc.get("preset") == nome:
            return
        doc["preset"] = nome
        captions.save(self.job.dir, doc)
        # sem force: os blocos são refeitos com a cadência do preset, mas o texto
        # que você corrigiu à mão continua onde estava
        self._fill_legendas()
        self.edits += 1
        self._marcar_preset()
        pr = config.PRESETS_LEGENDA[nome]
        self.log(f"Estilo da legenda: {pr['nome']} — {pr.get('descricao', '')}")

    def _legendas_doc(self, force: bool = False):
        if not self.job or not self.job.tl:
            return None
        return self.job.captions(force=force)

    def _fill_legendas(self, force: bool = False):
        self.ltree.delete(*self.ltree.get_children())
        doc = self._legendas_doc(force)
        if not doc:
            return
        self.var_leg.set(bool(doc.get("ligada", True)))
        for i, l in enumerate(doc["linhas"]):
            self.ltree.insert("", "end", iid=str(i), values=(f"{l['t0']:.1f}s", l["texto"]),
                              tags=("edit",) if l.get("editado") else ())

    def _legenda_toggle(self):
        doc = self._legendas_doc()
        if doc is None:
            return
        doc["ligada"] = bool(self.var_leg.get())
        captions.save(self.job.dir, doc)
        self.log("Legenda " + ("ligada" if doc["ligada"] else "desligada") + " para este vídeo.")

    def _legendas_refazer(self):
        if not self.job:
            return
        self._fill_legendas(force=True)
        self.log("Legendas refeitas a partir da transcrição.")

    def _edit_legenda(self, _e=None):
        iid = self.ltree.focus()
        doc = self._legendas_doc()
        if not iid or not doc:
            return
        i = int(iid)
        antes = doc["linhas"][i]["texto"]
        novo = LegendaDialog(self, antes, doc["linhas"][i]).resultado
        if novo is None or novo.strip() == antes.strip():
            return
        doc["linhas"][i]["texto"] = novo.strip()
        doc["linhas"][i]["editado"] = True
        captions.save(self.job.dir, doc)
        self.edits += 1
        pares = captions.learn(antes, novo)
        if pares:
            memory.add_corrections(pares)
            memory.add_vocabulary(list(pares.values()))
            self.log("Aprendido para os próximos vídeos: " + ", ".join(f"{k} → {v}" for k, v in pares.items()))
        self._fill_legendas()
        self.ltree.selection_set(iid)
        self.ltree.focus(iid)
        self._set_acao("render")
        self.log("Legenda corrigida. Clique em Renderizar: só a última etapa é refeita.")

    # ------------------------------------------------------------------ fila
    def log(self, m: str):
        self.q.put(("log", m))

    def prog(self, m: str, p: float):
        self.q.put(("prog", (m, p)))

    def _pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.txt.insert("end", time.strftime("%H:%M  ") + str(val) + "\n")
                    self.txt.see("end")
                    self.lbl_st.config(text=str(val))
                elif kind == "prog":
                    m, p = val
                    self.pb["value"] = max(0, min(100, p * 100))
                    self.lbl_st.config(text=m)
                    if self.t_start and 0.02 < p < 0.99:
                        self.lbl_eta.config(text=self._eta(p))
                elif kind == "done":
                    try:
                        val()
                    except Exception as e:
                        # Um callback que estoura NÃO pode derrubar a bomba: a exceção
                        # escapava do _pump inteiro, o self.after abaixo nunca rodava e a
                        # janela congelava para sempre -- com o trabalho já terminado e o
                        # vídeo em disco. Agora o erro aparece no registro e a janela volta
                        # a aceitar comandos.
                        import traceback
                        traceback.print_exc()
                        self.txt.insert("end", time.strftime("%H:%M  ")
                                        + f"ERRO ao atualizar a janela: {e}\n")
                        self.txt.see("end")
                        self.ocupado = False
                        self.btn_acao.config(state="normal")
        except queue.Empty:
            pass
        self.after(80, self._pump)

    def _eta(self, p: float) -> str:
        """Quanto falta, pelo ritmo recente — não pela média desde o começo.

        A conta antiga era "tempo decorrido / fração feita": ela supõe que todo ponto
        de progresso custa o mesmo, e aqui não custa — transcrever, planejar e
        renderizar têm ritmos muito diferentes. Por isso a previsão dava números que
        não se cumpriam. Esta olha só a janela recente, então ela se corrige quando a
        etapa muda de ritmo.
        """
        agora = time.time()
        el = agora - self.t_start
        self.eta_hist.append((agora, p))
        # janela de 30 s: o bastante para o ritmo não oscilar a cada frame, e curto o
        # bastante para perceber quando a etapa muda de ritmo
        while len(self.eta_hist) > 2 and agora - self.eta_hist[1][0] > 30:
            self.eta_hist.pop(0)
        t0, p0 = self.eta_hist[0]
        dt, dp = agora - t0, p - p0
        if dt <= 0 or dp <= 0:
            # sem avanço na janela: dizer que está calculando é mais honesto que
            # deixar na tela o último número, que é o que parecia um travamento
            return f"{human(el)} · calculando…"
        falta = (1.0 - p) * dt / dp
        # suaviza, para o número não pular a cada atualização
        self.eta_prev = falta if self.eta_prev is None else self.eta_prev * 0.7 + falta * 0.3
        return f"{human(el)} · faltam ~{human(self.eta_prev)}"

    def registro_texto(self) -> list[str]:
        """As linhas do Registro, para irem no relatório de erro."""
        try:
            return self.txt.get("1.0", "end").splitlines()
        except Exception:
            return []

    def relatar_erro(self, exc: Exception | None = None, etapa: str = ""):
        """Abre a tela de relatar. Nunca pode estourar: ela existe porque algo já quebrou."""
        try:
            ErroDialog(self, exc, etapa)
        except Exception as e:
            messagebox.showerror("Relatar um problema",
                                 f"Não deu para montar o relatório ({e}).")

    def _erro(self, e: Exception, etapa: str = ""):
        """Erro de trabalho: a mensagem em português, e o caminho de contar para quem fez."""
        ErroAviso(self, e, etapa)

    def _bg(self, fn, etapa: str = ""):
        def run():
            try:
                fn()
            except Exception as e:
                self.q.put(("log", f"ERRO: {e}"))
                self.q.put(("done", lambda e=e: self._erro(e, etapa)))
                self.q.put(("done", lambda: self._busy(False)))
        self.t_start = time.time()
        self.eta_hist, self.eta_prev = [], None
        threading.Thread(target=run, daemon=True).start()

    def _busy(self, on: bool, after_render=False):
        """Trabalhando: a ação principal sai do ar (e a atualização junto, pelo menu)."""
        st = "disabled" if on else "normal"
        self.ocupado = on
        self.btn_acao.config(state=st)
        if on:
            self.pb.pack(fill="x", pady=(0, 7), before=self.linha_st)
        else:
            self.pb.pack_forget()
            self.pb["value"] = 0
        if after_render:
            self.btn_open.config(state="normal")
            self.btn_play.config(state="normal")
        if not on:
            self.lbl_eta.config(text="")
            self.eta_hist, self.eta_prev = [], None
        self._nav_estado()
        self._simples_estado()

    # ------------------------------------------------------------------ ações
    def _refresh_recent(self):
        """Os trabalhos recentes, em linhas clicáveis na tela de começo."""
        self.jobs = pipeline.list_jobs()
        for alvo in (getattr(self, "lista_rec", None), getattr(self, "lista_rec_s", None)):
            if alvo is not None:
                self._pintar_recentes(alvo)

    def _pintar_recentes(self, pai):
        """As mesmas linhas nas duas telas: reabrir um trabalho não pode sumir no
        modo simples, que é justamente onde a pessoa menos sabe se virar sem isso."""
        for w in pai.winfo_children():
            w.destroy()
        if not self.jobs:
            ttk.Label(pai, text="nenhum ainda", style="MutedP.TLabel").pack(anchor="w")
            return
        for i, j in enumerate(self.jobs[:7]):
            pronto = bool(j["video"])
            linha = tk.Frame(pai, bg=CARD, cursor="hand2")
            linha.pack(fill="x", pady=2)
            tk.Label(linha, text="●" if pronto else "○", bg=CARD, fg=OK if pronto else MUTED,
                     font=("Segoe UI", 9)).pack(side="left", padx=(12, 9), pady=9)
            tk.Label(linha, text=j["nome"], bg=CARD, fg=FG,
                     font=("Segoe UI", 10)).pack(side="left")
            Dica(linha, "Vídeo já renderizado" if pronto else "Planejado, ainda sem render")
            x = tk.Label(linha, text="✕", bg=CARD, fg=MUTED, font=("Segoe UI", 10),
                         cursor="hand2", padx=6)
            x.pack(side="right", padx=(4, 10))
            tk.Label(linha, text=quando(j["quando"]), bg=CARD, fg=MUTED,
                     font=("Segoe UI", 9)).pack(side="right", padx=12)
            for w in (linha, *linha.winfo_children()):
                w.bind("<Button-1>", lambda _e, k=i: self.open_recent(k))
            # depois do laço: no ✕ o clique apaga, não abre
            x.bind("<Button-1>", lambda _e, k=i: self.apagar_projeto(k))
            x.bind("<Enter>", lambda _e, w=x: w.winfo_exists() and w.config(fg=ACC_TXT))
            x.bind("<Leave>", lambda _e, w=x: w.winfo_exists() and w.config(fg=MUTED))
            Dica(x, "Apagar este projeto")

    def apagar_projeto(self, idx: int):
        """Tira do disco o plano, as legendas e o render. Os brutos não são tocados."""
        if self.ocupado or not (0 <= idx < len(self.jobs)):
            return
        j = self.jobs[idx]
        espaco = tamanho(pipeline.tamanho_job(j["dir"]))
        aberto = bool(self.job) and Path(self.job.dir) == Path(j["dir"])
        if not messagebox.askyesno(
                "Apagar projeto",
                f"Apagar “{j['nome']}”?\n\n"
                f"Saem o plano, as legendas e o vídeo renderizado: {espaco}.\n"
                "Os takes brutos ficam onde estão — eles não moram aqui.\n\n"
                "Isso não tem volta.",
                icon="warning", default="no", parent=self):
            return
        try:
            pipeline.delete_job(j["dir"])
        except Exception as e:
            messagebox.showerror("Não deu para apagar", str(e), parent=self)
            return
        self.log(f"Projeto apagado: {j['nome']} · {espaco} livres")
        if aberto:
            self._descarregar()
        else:
            self._refresh_recent()

    def _nav_estado(self):
        """Voltar para a lista só faz sentido com trabalho aberto e nada rodando."""
        pode = bool(self.folder or self.job) and not self.ocupado
        self.btn_proj.config(state="normal" if pode else "disabled")

    def _descarregar(self):
        """Fecha o trabalho aberto e limpa a janela, sem mexer em disco."""
        self.job = None
        self.folder = None
        self.edits = 0
        self.takes_fora = {}
        self.lbl_job.config(text="nenhum trabalho aberto")
        self.tree.delete(*self.tree.get_children())
        self.ctree.delete(*self.ctree.get_children())
        self.ltree.delete(*self.ltree.get_children())
        self.canvas.delete("all")
        self._img = None
        for v in self.info.values():
            v.config(text="—")
        self.pal.delete("all")
        self.btn_open.config(state="disabled")
        self.btn_play.config(state="disabled")
        self.lbl_st.config(text="Escolha a pasta com os takes brutos.")
        self._set_acao("pasta")
        self._set_step(0)
        self._mostrar(False)
        self._estado_vazio()
        self._nav_estado()

    def voltar_projetos(self):
        """O caminho de volta: o trabalho continua em disco e reabre pela lista."""
        if self.ocupado:
            return
        nome = self.job.name if self.job else (self.folder.name if self.folder else "")
        self._descarregar()
        if nome:
            self.log(f"Fechado: {nome}. Ele continua na lista, em CONTINUAR UM TRABALHO.")

    def choose(self):
        if self.ocupado:
            return
        d = filedialog.askdirectory(title="Pasta com os takes brutos")
        if not d:
            return
        self._descarregar()
        self.folder = Path(d)
        self.lbl_job.config(text=self.folder.name)
        self._set_acao("analisar")
        self._estado_vazio()
        self._set_step(1)
        self._nav_estado()
        try:
            tipo = media.guess_type(self.folder)
        except Exception:
            tipo = "produto"
        sel = [tipo] + [r for r in estilo.RITMOS if self.var_est[r].get()]
        self._estilo_set(sel)
        self.log(f"Pasta escolhida: {self.folder} · estilo pré-marcado: {estilo.descricao(estilo.resolver(sel))}")

    def open_recent(self, idx: int = 0):
        if self.ocupado or not (0 <= idx < len(self.jobs)):
            return
        j = self.jobs[idx]

        def work():
            job = pipeline.Job.from_dir(j["dir"], log=self.log, progress=self.prog)
            if not job.reopen():
                raise RuntimeError("Não consegui reabrir esse trabalho.")
            self.job = job
            self.folder = job.src
            self.edits = 0
            self.takes_fora = {}
            self.q.put(("done", lambda: self.lbl_job.config(text=job.name)))
            self.q.put(("done", lambda: self._estilo_set(job.est.get("selecao", ["produto"]))))
            self.q.put(("done", self._fill))
            # Com o vídeo em disco e a checagem lida, o trabalho volta como pronto (passo 4)
            # e o painel mostra duração e som. Sem isso ele reabria no passo 2, parecendo
            # inacabado -- justamente o que confunde quem acabou de ver a janela travar.
            pronto = getattr(job, "check", None)
            if pronto:
                self.q.put(("done", lambda c=pronto: self._fill_info(c)))
                self.q.put(("done", lambda: self._set_step(4)))
                self.q.put(("done", lambda: self._set_acao("ver")))
            else:
                self.q.put(("done", lambda: self._set_step(2)))
            self.q.put(("done", lambda: self._busy(False, after_render=bool(getattr(job, "out", None)))))
            self.q.put(("done", self._nav_estado))
            self.log(f"Trabalho reaberto: {job.name}." + (f" Vídeo pronto: {job.out.name}."
                     if pronto else " Ajuste e renderize de novo."))
        self._busy(True)
        self._bg(work)

    def run_plan(self):
        if not self.folder:
            return
        self._busy(True)
        self._set_step(1)
        use_claude = self.var_claude.get()

        sel = self._estilo_sel()

        def work():
            self.job = pipeline.Job(self.folder, log=self.log, progress=self.prog)
            self.job.set_estilo(sel)
            self.job.scan()
            self.job.analyze()
            self.job.make_plan(use_claude)
            self.job.build_timeline()
            self.q.put(("done", self._fill))
            self.q.put(("done", lambda: self._set_step(2)))
            self.q.put(("done", lambda: self._busy(False)))
            self.q.put(("done", self._refresh_recent))
            self.prog("Plano pronto. Revise a sequência e os cards.", 1.0)
        self._bg(work)

    def run_render(self):
        if not self.job:
            return
        self._busy(True)
        self._set_step(3)

        def work():
            self.job.build_timeline()
            self.job.render()
            check = self.job.verify()
            self.job.report(check, self.edits)
            self.q.put(("done", lambda: self._fill_info(check)))
            som = "sem trilha" if check["lufs"] is None else f"{check['lufs']} LUFS"
            self.log(f"Pronto: {self.job.out.name} · {check['duracao']}s · {som}")
            if check["palavras_faltando"]:
                self.log("Conferir na retranscrição: " + ", ".join(check["palavras_faltando"]))
            self.q.put(("done", lambda: self._set_step(4)))
            self.q.put(("done", lambda: self._busy(False, after_render=True)))
            self.q.put(("done", lambda: self._set_acao("ver")))
            self.q.put(("done", self._refresh_recent))
            self.prog("Vídeo pronto.", 1.0)
        self._bg(work)

    def open_out(self):
        if self.job:
            os.startfile(self.job.dir)

    def play(self):
        if self.job and getattr(self.job, "out", None) and self.job.out.exists():
            os.startfile(self.job.out)

    # ------------------------------------------------------------------ tabelas
    def _fill(self):
        j = self.job
        self.tree.delete(*self.tree.get_children())
        takes = {t["id"]: t for t in j.an["takes"]}
        self.apoio_ids = [""] + [a["id"] for a in j.an["apoios"]]
        for s in j.plan["sequencia"]:
            t = takes.get(s["take"])
            if not t:
                continue
            kind = "narração" if t["tipo"] == "narracao" else "câmera"
            ligado = bool(s["frases"])
            node = self.tree.insert("", "end", iid=f"take|{s['take']}",
                                    text=("☑  " if ligado else "☐  ") + f"{t['id']}   {t['arquivo']}  ({kind})",
                                    values=("", s.get("apoio", "") or "—"), open=True,
                                    tags=("take",) if ligado else ("take", "off"))
            for f in t["frases"]:
                on = f["id"] in s["frases"]
                self.tree.insert(node, "end", iid=f"{s['take']}|{f['id']}",
                                 text=("☑  " if on else "☐  ") + f["texto"],
                                 values=(f"{f['e'] - f['s']:.1f}s", ""), tags=() if on else ("off",))
        self._fill_cards()
        self._fill_legendas()
        self._fill_info()
        self._mostrar(True)
        self._set_acao("render")
        rem = j.plan.get("removidos", [])
        if rem:
            self.log("Tirado pelo plano: " + "; ".join(f"{r['frase']} — {r['motivo'][:60]}" for r in rem))
        for n in j.tl["notes"]:
            self.log("· " + n)

    def _fill_cards(self):
        # Qual linha estava escolhida: refazer a lista apaga a seleção, e sem ela a
        # prévia some a cada mudança -- mover um card ficaria impossível, porque o
        # segundo arrasto não teria mais card selecionado.
        antes = self.ctree.focus()
        self.ctree.delete(*self.ctree.get_children())
        for i, c in enumerate(self.job.tl["cards"]):
            txt = " / ".join(x for x in [c.get("pilula"), c.get("titulo"), c.get("subtitulo"),
                                        *c.get("itens", [])] if x)
            tags = ()
            cor = (c.get("cor") or {}).get("primaria")
            if cor:                               # card com cor propria: a linha sai nessa cor
                self.ctree.tag_configure(f"cor{i}", foreground=cor)
                tags = (f"cor{i}",)
                txt = "\u25cf  " + txt
            if (c.get("area") or {}).get("manual"):
                txt = "\u2725  " + txt        # card que a pessoa moveu à mão
            self.ctree.insert("", "end", iid=str(i), values=(f"{c['t0']:.1f}s", c["tipo"], txt), tags=tags)
        if antes and self.ctree.exists(antes):
            self.ctree.focus(antes)
            self.ctree.selection_set(antes)
            self.ctree.see(antes)

    def _fill_info(self, check: dict | None = None):
        j = self.job
        self.info["estilo"].config(text=estilo.resolver(j.est.get("selecao"))["nome"])
        lim = j.est.get("dur_max")
        cor = WARN if (lim and j.tl["total"] > lim) else FG
        self.info["dur"].config(text=f"{j.tl['total']:.1f}s" + (f" / {lim:.0f}s" if lim else ""), fg=cor)
        self.info["cards"].config(text=str(len(j.tl["cards"])))
        self.info["takes"].config(text=str(sum(len(i.get("intervals", [])) for i in j.tl["items"])))
        tok = j.plan.get("_origem", {}).get("tokens", 0)
        self.info["tok"].config(text=f"{tok:,}".replace(",", ".") if tok else "0 (offline)")
        if check:
            # No Sem áudio o verify grava lufs=None de propósito: não há trilha para medir.
            # Fazer conta com isso estourava TypeError aqui, no último passo do trabalho,
            # com o vídeo já pronto -- e a janela congelava (ver _pump).
            lufs = check.get("lufs")
            self.info["lufs"].config(text="sem trilha" if lufs is None else f"{lufs} LUFS",
                                     fg=FG if lufs is None else
                                        (OK if abs(lufs + 14) < 1 else WARN))
        p = j.plan["paleta"]
        self.pal.delete("all")
        self.pal.update_idletasks()
        w = max(self.pal.winfo_width(), 56)
        self.pal.create_rectangle(0, 0, w / 2, 16, fill=p["primaria"], outline="")
        self.pal.create_rectangle(w / 2, 0, w, 16, fill=p["secundaria"], outline="")

    def _rebuild(self):
        self.job.save_plan()                 # cores e textos editados ficam no plano.json
        try:
            self.job.build_timeline()
        except RuntimeError as e:
            # tirar o último take (ou a última frase) esvazia a sequência: avisa e deixa
            # a janela utilizável, para o usuário devolver o que quiser de volta
            self.log(str(e))
        self._fill_cards()
        self._fill_legendas()
        self._fill_info()
        self._paint_presets()
        self._marcar_preset()
        if self.aba == "leg":
            # trabalho novo: as miniaturas têm de passar a mostrar ESTE material
            self._gerar_previas()
        self._set_acao("render")

    # ------------------------------------------------------------------ prévia
    def _show_preview(self, _e=None):
        iid = self.ctree.focus()
        if not iid or not self.job:
            return
        c = self.job.tl["cards"][int(iid)]
        self._paint_presets()
        self._mostrar_pos(c)
        base = self.job.dir / "render" / "base.mp4"
        t = c["t0"] + 0.45
        # Sem base.mp4 (ou seja, antes do primeiro render) o fundo sai do bruto, com o
        # mesmo recorte que o render vai usar. Antes dizia "a prévia aparece depois do
        # primeiro render", que é o contrário do que uma prévia serve para fazer.
        fonte = None
        if not base.exists():
            try:
                fonte = timeline.fonte_em(self.job.tl, t)
            except Exception:
                fonte = None
            if not fonte or not Path(fonte["path"]).exists():
                self.lbl_prev.config(text="não achei o bruto deste trecho para a prévia")
                return
        self.lbl_prev.config(text=f"t = {t:.1f}s   ·   gerando…")

        def done(img, err=None, caixa=None):
            if img is None:
                self.q.put(("done", lambda: self.lbl_prev.config(text=f"prévia indisponível: {err}")))
                return
            p = preview.frame_png(img, self.job.dir / "render" / "_preview.png")
            self.q.put(("done", lambda: self._set_img(p, t, c, caixa)))
        self.preview.request(base, self.job.tl["cards"], self.job.plan["paleta"], t, PREV_W,
                             done, fonte, self.job.fonte_do_video())

    def _set_img(self, path, t, c, caixa=None):
        self._img = tk.PhotoImage(file=path)
        self._caixa_card = caixa
        self.canvas.delete("all")
        self.canvas.create_image(PREV_W // 2, PREV_H // 2, image=self._img)
        self.lbl_prev.config(text=f"t = {t:.1f}s   ·   {c['tipo']}   ·   entra em “{c['palavra']}”")

    # ------------------------------------------------------------------ edição
    def _toggle(self, _e=None):
        iid = self.tree.focus()
        if not iid or "|" not in iid:
            return
        if iid.startswith("take|"):
            self._toggle_take(iid.split("|", 1)[1])
            return
        take, fid = iid.split("|")
        seq = next(s for s in self.job.plan["sequencia"] if s["take"] == take)
        txt = self.tree.item(iid, "text")[3:]
        if fid in seq["frases"]:
            seq["frases"].remove(fid)
            self.tree.item(iid, text="☐  " + txt, tags=("off",))
        else:
            seq["frases"].append(fid)
            self.tree.item(iid, text="☑  " + txt, tags=())
        self.edits += 1
        self._rebuild()

    def _toggle_take(self, take: str):
        """Tira (ou devolve) o take inteiro de uma vez.

        É o caso de "não gostei daquele take": em vez de desmarcar frase por frase,
        sai tudo numa tecla. As frases que estavam ligadas ficam guardadas, então
        devolver o take traz exatamente a seleção de antes — e não as frases que o
        plano já tinha descartado por tropeço ou repetição.
        """
        seq = next((x for x in self.job.plan["sequencia"] if x["take"] == take), None)
        if not seq:
            return
        if seq["frases"]:
            self.takes_fora[take] = list(seq["frases"])
            seq["frases"] = []
            self.log(f"Take {take} fora do vídeo ({len(self.takes_fora[take])} frases).")
        else:
            todas = [f["id"] for t in self.job.an["takes"] if t["id"] == take for f in t["frases"]]
            seq["frases"] = self.takes_fora.pop(take, None) or todas
            self.log(f"Take {take} de volta ({len(seq['frases'])} frases).")
        self.edits += 1
        self._pintar_take(take, seq)
        self._rebuild()

    def _pintar_take(self, take: str, seq: dict):
        """Acerta as marcas do take e das frases dele, sem refazer a árvore toda."""
        node = f"take|{take}"
        ligado = bool(seq["frases"])
        self.tree.item(node, text=("☑  " if ligado else "☐  ") + self.tree.item(node, "text")[3:],
                       tags=("take",) if ligado else ("take", "off"))
        for iid in self.tree.get_children(node):
            on = iid.split("|", 1)[1] in seq["frases"]
            self.tree.item(iid, text=("☑  " if on else "☐  ") + self.tree.item(iid, "text")[3:],
                           tags=() if on else ("off",))

    def _tree_click(self, e):
        iid = self.tree.identify_row(e.y)
        if not iid:
            return
        if not iid.startswith("take|"):
            self.tree.focus(iid)
            self._toggle()
            return
        if self.tree.identify_column(e.x) == "#2":
            seq = next(s for s in self.job.plan["sequencia"] if s["take"] == iid.split("|")[1])
            cur = seq.get("apoio", "")
            cur = cur if cur in self.apoio_ids else ""
            nxt = self.apoio_ids[(self.apoio_ids.index(cur) + 1) % len(self.apoio_ids)]
            seq["apoio"] = nxt
            self.tree.item(iid, values=("", nxt or "—"))
            self.edits += 1
            self._rebuild()
        else:
            self._toggle_take(iid.split("|", 1)[1])

    def _plan_card(self, c):
        for pc in self.job.plan["cards"]:
            if pc["frase"] == c["frase"] and pc["tipo"] == c["tipo"] and pc.get("palavra") == c.get("palavra"):
                return pc
        return None

    def _toggle_card(self, _e=None):
        self._del_card()

    def _del_card(self):
        iid = self.ctree.focus()
        if not iid or not self.job:
            return
        c = self.job.tl["cards"][int(iid)]
        pc = self._plan_card(c)
        if pc:
            self.job.plan["cards"].remove(pc)
            self.edits += 1
            self.log(f"Card removido: {pc.get('titulo') or pc.get('pilula') or pc['tipo']}")
            self._rebuild()

    def _edit_card(self, _e=None):
        iid = self.ctree.focus()
        if not iid or not self.job:
            return
        c = self.job.tl["cards"][int(iid)]
        pc = self._plan_card(c)
        if pc:
            CardDialog(self, pc, self.job, on_save=self._after_card_edit)

    def _after_card_edit(self, antes: dict, depois: dict):
        self.edits += 1
        pairs = {}
        for a, b in zip([antes.get("titulo"), antes.get("pilula"), antes.get("subtitulo")] + antes.get("itens", []),
                        [depois.get("titulo"), depois.get("pilula"), depois.get("subtitulo")] + depois.get("itens", [])):
            if a and b and a != b and len(a.split()) == len(b.split()) == 1:
                pairs[a] = b
        if pairs:
            memory.add_corrections(pairs)
            self.log("Aprendido para os próximos vídeos: " + ", ".join(f"{k} → {v}" for k, v in pairs.items()))
        self._rebuild()
        self._show_preview()


class ErroAviso(tk.Toplevel):
    """O aviso de erro, com o caminho de contar para quem fez o programa.

    Substitui o messagebox cru. A mensagem continua sendo a do programa — causa e o
    que fazer, nunca o estouro do ffmpeg — e embaixo dela há um botão, porque quem
    usa isto é lojista: ele não vai saber copiar um traceback, e sem um botão o
    defeito morre na máquina dele.
    """

    def __init__(self, master, exc: Exception, etapa: str = ""):
        super().__init__(master)
        self.app, self.exc, self.etapa = master, exc, etapa
        self.title("Alguma coisa deu errado")
        self.configure(bg=PANEL, padx=18, pady=16)
        self.transient(master)
        self.resizable(False, False)
        tk.Label(self, text="Alguma coisa deu errado", bg=PANEL, fg=FG,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")
        tk.Label(self, text=str(exc), bg=PANEL, fg=FG, font=("Segoe UI", 10),
                 wraplength=460, justify="left").pack(anchor="w", pady=(8, 4))
        tk.Label(self, text="O seu trabalho não se perdeu: ele continua na pasta, do jeito "
                            "que estava.", bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
                 wraplength=460, justify="left").pack(anchor="w", pady=(0, 14))
        bar = ttk.Frame(self, style="Panel.TFrame")
        bar.pack(fill="x")
        ttk.Button(bar, text="Fechar", style="Ghost.TButton",
                   command=self.destroy).pack(side="right")
        ttk.Button(bar, text="Contar o que aconteceu", style="Accent.TButton",
                   command=self._relatar).pack(side="right", padx=(0, 8))
        self.grab_set()
        _centralizar(self, master)

    def _relatar(self):
        self.destroy()
        self.app.relatar_erro(self.exc, self.etapa)


class ErroDialog(tk.Toplevel):
    """Relatar um problema — com o texto inteiro à vista antes de sair daqui.

    A régua desta tela: **a pessoa vê exatamente o que vai sair.** O registro do
    programa tem nome de pasta e de arquivo do cliente, e isso é material dela, não
    meu. O `erro.anonimizar` troca tudo que não é do programa por "<arquivo .mp4>",
    o texto final aparece aqui editável, e nada é mandado sem ela apertar.
    """

    def __init__(self, master, exc: Exception | None = None, etapa: str = ""):
        super().__init__(master)
        self.app, self.exc, self.etapa = master, exc, etapa
        self.title("Relatar um problema")
        self.configure(bg=PANEL, padx=18, pady=16)
        self.transient(master)
        self.caminho = None

        tk.Label(self, text="Contar o que aconteceu", bg=PANEL, fg=FG,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")
        tk.Label(self, text="O que você estava fazendo quando deu errado? Escreva com as suas "
                            "palavras — é o que mais ajuda a achar o defeito.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9), wraplength=560,
                 justify="left").pack(anchor="w", pady=(2, 8))
        self.conta_txt = tk.Text(self, height=3, bg=CARD, fg=FG, insertbackground=FG,
                                 bd=0, highlightthickness=1, highlightbackground=LINE,
                                 font=("Segoe UI", 10), wrap="word", padx=8, pady=6)
        self.conta_txt.pack(fill="x")
        self.conta_txt.bind("<KeyRelease>", lambda _e: self._refazer())

        tk.Label(self, text="ISTO É TUDO O QUE VAI SER ENVIADO", bg=PANEL, fg=MUTED,
                 font=("Segoe UI Semibold", 8)).pack(anchor="w", pady=(14, 2))
        tk.Label(self, text="Os nomes das suas pastas e dos seus arquivos já foram trocados por "
                            "«<arquivo .mp4>»: o nome do seu cliente não sai daqui. Pode apagar "
                            "qualquer linha antes de mandar.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 8), wraplength=560,
                 justify="left").pack(anchor="w", pady=(0, 6))
        cx = ttk.Frame(self, style="Panel.TFrame")
        cx.pack(fill="both", expand=True)
        sb = ttk.Scrollbar(cx, orient="vertical")
        sb.pack(side="right", fill="y")
        self.rel = tk.Text(cx, height=14, width=78, bg=CARD, fg=FG, insertbackground=FG,
                           bd=0, highlightthickness=1, highlightbackground=LINE,
                           font=("Consolas", 9), wrap="none", padx=8, pady=6,
                           yscrollcommand=sb.set)
        self.rel.pack(side="left", fill="both", expand=True)
        sb.config(command=self.rel.yview)

        self.lbl = tk.Label(self, text="", bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
                            wraplength=560, justify="left")
        self.lbl.pack(anchor="w", pady=(8, 8))

        bar = ttk.Frame(self, style="Panel.TFrame")
        bar.pack(fill="x")
        ttk.Button(bar, text="Fechar", style="Ghost.TButton",
                   command=self.destroy).pack(side="right")
        ttk.Button(bar, text="Salvar e abrir a pasta", style="Ghost.TButton",
                   command=self._salvar).pack(side="right", padx=(0, 8))
        ttk.Button(bar, text="Copiar", style="Ghost.TButton",
                   command=self._copiar).pack(side="right", padx=(0, 8))
        if erro.tem_envio_direto():
            ttk.Button(bar, text="Enviar", style="Accent.TButton",
                       command=self._enviar_http).pack(side="right", padx=(0, 8))
        elif erro.tem_email():
            ttk.Button(bar, text="Enviar por e-mail", style="Accent.TButton",
                       command=self._enviar_email).pack(side="right", padx=(0, 8))
        else:
            self.lbl.config(text="Este programa ainda não tem um endereço de suporte "
                                 "configurado. Use «Copiar» ou «Salvar e abrir a pasta» e "
                                 "mande o arquivo por onde preferir.")

        self._refazer()
        self.grab_set()
        _centralizar(self, master)

    # ------------------------------------------------------------------ texto
    def _refazer(self):
        """Remonta o relatório com o que a pessoa escreveu, preservando o que ela apagou."""
        if getattr(self, "_mexido", False):
            return
        texto = erro.montar(self.exc, self.etapa, self.app.registro_texto(),
                            getattr(self.app, "est", None),
                            self.conta_txt.get("1.0", "end"))
        self.rel.delete("1.0", "end")
        self.rel.insert("1.0", texto)

    def texto(self) -> str:
        return self.rel.get("1.0", "end").strip()

    # ------------------------------------------------------------------ saídas
    def _salvar(self) -> Path | None:
        try:
            self.caminho = erro.salvar(self.texto())
            os.startfile(str(self.caminho.parent))
            self.lbl.config(text=f"Salvo em {self.caminho.name}. A pasta abriu ao lado.")
            return self.caminho
        except Exception as e:
            self.lbl.config(text=f"Não deu para salvar aqui ({e}).")
            return None

    def _copiar(self):
        try:
            self.clipboard_clear()
            self.clipboard_append(self.texto())
            self.lbl.config(text="Copiado. Agora é só colar onde quiser mandar.")
        except Exception as e:
            self.lbl.config(text=f"Não deu para copiar ({e}).")

    def _enviar_email(self):
        """Abre o e-mail da pessoa já escrito. Quem aperta enviar é ela, não o programa."""
        caminho = self._salvar()
        try:
            webbrowser.open(erro.por_email(self.texto(), caminho))
            self._copiar()
            self.lbl.config(text="O seu programa de e-mail abriu com a mensagem pronta. O "
                                 "relatório inteiro está copiado e salvo na pasta que abriu — "
                                 "se quiser, anexe o arquivo antes de enviar.")
        except Exception as e:
            self.lbl.config(text=str(e))

    def _enviar_http(self):
        self.lbl.config(text="Enviando…")
        texto = self.texto()

        def work():
            try:
                erro.por_http(texto)
                msg = "Enviado. Obrigado — é assim que o programa melhora."
            except Exception as e:
                msg = (f"Não deu para enviar agora ({e}). Use «Salvar e abrir a pasta» e "
                       "mande o arquivo por e-mail.")
            self.app.q.put(("done", lambda m=msg: self.lbl.config(text=m)))
        threading.Thread(target=work, daemon=True).start()


def _centralizar(win: tk.Toplevel, master):
    """No meio da janela de quem chamou, e nunca maior que a tela."""
    win.update_idletasks()
    try:
        x = master.winfo_rootx() + (master.winfo_width() - win.winfo_width()) // 2
        y = master.winfo_rooty() + (master.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(0, x)}+{max(0, y)}")
    except Exception:
        pass


class ContaDialog(tk.Toplevel):
    """Cada pessoa liga aqui a conta do Claude dela. Nada sai deste computador."""

    OPCOES = [
        ("auto", "Automático (recomendado)",
         "Usa a sua assinatura se ela estiver conectada; se não, a chave da API."),
        ("assinatura", "Minha assinatura Claude",
         "Entra na sua conta Claude e usa a sua assinatura. Nada para digitar aqui."),
        ("api", "Chave da API (console.anthropic.com)",
         "Consome os seus tokens, por uso. A chave fica criptografada só neste Windows."),
        ("offline", "Offline (sem Claude)",
         "O plano sai de regras locais. Zero tokens, criatividade menor."),
    ]

    def __init__(self, master: App, ao_salvar=lambda: None):
        super().__init__(master)
        self.title("Minha conta do Claude")
        self.configure(bg=PANEL, padx=18, pady=18)
        self.transient(master)
        self.grab_set()
        self.ao_salvar = ao_salvar

        atual = conta.ler()
        self.var_modo = tk.StringVar(value=atual["modo"])
        self.var_chave = tk.StringVar(value=conta.chave_api())

        tk.Label(self, text="Como este computador fala com o Claude", bg=PANEL, fg=FG,
                 font=("Segoe UI Semibold", 11)).pack(anchor="w")
        tk.Label(self, text="Cada instalação usa a conta de quem está nela: os tokens são seus, "
                            "o histórico é seu, e ninguém acessa a conta de ninguém.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9), wraplength=460,
                 justify="left").pack(anchor="w", pady=(2, 12))

        for chave, rotulo, ajuda in self.OPCOES:
            tk.Radiobutton(self, text=rotulo, value=chave, variable=self.var_modo,
                           command=self._pintar, bg=PANEL, fg=FG, selectcolor=CARD,
                           activebackground=PANEL, activeforeground=FG, bd=0,
                           font=("Segoe UI", 10), anchor="w",
                           highlightthickness=0).pack(fill="x", pady=(4, 0))
            tk.Label(self, text=ajuda, bg=PANEL, fg=MUTED, font=("Segoe UI", 8),
                     wraplength=430, justify="left").pack(anchor="w", padx=24)

        # ---------------- assinatura
        self.caixa_ass = ttk.Frame(self, style="Card.TFrame", padding=12)
        self.caixa_ass.pack(fill="x", pady=(12, 0))
        tk.Label(self.caixa_ass, text="Minha assinatura Claude", bg=CARD, fg=MUTED,
                 font=("Segoe UI", 9)).pack(anchor="w")
        self.lbl_ass = tk.Label(self.caixa_ass, text="Conferindo…", bg=CARD, fg=MUTED,
                                font=("Segoe UI", 9), wraplength=430, justify="left")
        self.lbl_ass.pack(anchor="w", pady=(3, 6))
        linha_ass = ttk.Frame(self.caixa_ass, style="Card.TFrame")
        linha_ass.pack(fill="x")
        self.btn_entrar = ttk.Button(linha_ass, text="Entrar na minha conta Claude",
                                     command=self._entrar)
        self.btn_entrar.pack(side="left")
        self.btn_sair = ttk.Button(linha_ass, text="Sair", command=self._sair)
        self.btn_sair.pack(side="left", padx=(6, 0))
        tk.Label(self.caixa_ass, text="Abre o login oficial da Anthropic no seu navegador. "
                                      "Este programa não vê a sua senha.",
                 bg=CARD, fg=MUTED, font=("Segoe UI", 8), wraplength=430,
                 justify="left").pack(anchor="w", pady=(6, 0))

        # ---------------- chave da API
        self.caixa = ttk.Frame(self, style="Card.TFrame", padding=12)
        self.caixa.pack(fill="x", pady=(12, 0))
        tk.Label(self.caixa, text="Chave da API", bg=CARD, fg=MUTED,
                 font=("Segoe UI", 9)).pack(anchor="w")
        self.ent = ttk.Entry(self.caixa, textvariable=self.var_chave, width=52, show="•")
        self.ent.pack(fill="x", pady=(3, 6))
        tk.Label(self.caixa, text="console.anthropic.com → API keys → Create key. "
                                  "Começa com sk-ant- e fica guardada criptografada aqui.",
                 bg=CARD, fg=MUTED, font=("Segoe UI", 8), wraplength=430,
                 justify="left").pack(anchor="w")
        self.lbl_teste = tk.Label(self.caixa, text="", bg=CARD, fg=MUTED,
                                  font=("Segoe UI", 9), wraplength=430, justify="left")
        self.lbl_teste.pack(anchor="w", pady=(6, 0))

        rodape = ttk.Frame(self, style="Panel.TFrame")
        rodape.pack(fill="x", pady=(14, 0))
        self.btn_teste = ttk.Button(rodape, text="Testar", command=self._testar)
        self.btn_teste.pack(side="left")
        ttk.Button(rodape, text="Cancelar", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(rodape, text="Salvar", command=self._salvar,
                   style="Accent.TButton").pack(side="right")

        pend = atualizacao.pendente()
        tk.Label(self, text=f"código {versao.CODIGO} · instalador {arranque.versao_runtime()}"
                 + (f" · {pend} baixada, entra ao reabrir" if pend else ""),
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 8)).pack(anchor="w", pady=(10, 0))
        self._pintar()
        self._conferir_assinatura()

    def _pintar(self):
        usa_chave = self.var_modo.get() in ("auto", "api")
        estado = "normal" if usa_chave else "disabled"
        self.ent.config(state=estado)
        self.btn_teste.config(state=estado)
        usa_ass = self.var_modo.get() in ("auto", "assinatura")
        self.btn_entrar.config(state="normal" if usa_ass else "disabled")

    def _conferir_assinatura(self):
        """Pergunta ao Claude Code se ele está logado. Não gasta token, mas demora
        alguns segundos, então roda fora da interface."""
        self.lbl_ass.config(text="Conferindo…", fg=MUTED)
        self.btn_sair.config(state="disabled")

        def trabalho():
            cands = config.claude_candidatos()
            if not cands:
                res = (False, "O Claude Code não está nesta máquina. Ele é um programa "
                              "à parte do app do Claude. Clique em Entrar na minha conta "
                              "Claude que eu instalo para você.")
            else:
                logado = any(conta.cli_logado(e) is True for e in cands)
                res = ((True, "Conectada. O programa vai usar a sua assinatura.") if logado
                       else (False, "Claude Code instalado, mas sem login. "
                                    "Clique em Entrar na minha conta Claude."))
            self.after(0, lambda: self._mostrar_assinatura(*res))

        threading.Thread(target=trabalho, daemon=True).start()

    def _mostrar_assinatura(self, ok: bool, msg: str):
        if not self.winfo_exists():
            return
        self.lbl_ass.config(text=msg, fg=OK if ok else WARN)
        self.btn_sair.config(state="normal" if ok else "disabled")

    def _entrar(self):
        try:
            conta.entrar()
        except conta.FaltaClaudeCode as e:
            if messagebox.askyesno(
                    "Minha assinatura",
                    f"{e}\n\nPosso instalar o Claude Code agora? "
                    "Abre uma janela com o instalador oficial da Anthropic e leva "
                    "alguns minutos. Depois eu já abro o login."):
                self._instalar_claude_code()
            return
        except RuntimeError as e:
            messagebox.showwarning("Minha assinatura", str(e))
            return
        self._avisar_login()

    def _instalar_claude_code(self):
        """Instala o Claude Code e emenda no login, sem travar a janela.

        O instalador roda em console próprio e demora, então vai para uma thread: a
        interface fica respondendo e mostrando o andamento no mesmo rótulo do estado.
        """
        self.lbl_ass.config(text="Instalando o Claude Code… acompanhe na janela que "
                                 "abriu. Isso leva alguns minutos.", fg=MUTED)
        self.btn_entrar.config(state="disabled")
        self.btn_sair.config(state="disabled")

        def trabalho():
            try:
                conta.instalar_claude_code()
                conta.entrar()
            except RuntimeError as e:
                self.after(0, lambda e=e: self._falhou_instalacao(str(e)))
                return
            self.after(0, self._avisar_login)

        threading.Thread(target=trabalho, daemon=True).start()

    def _falhou_instalacao(self, msg: str):
        if not self.winfo_exists():
            return
        self._pintar()
        messagebox.showwarning("Minha assinatura", msg)
        self._conferir_assinatura()

    def _avisar_login(self):
        if not self.winfo_exists():
            return
        self._pintar()
        messagebox.showinfo(
            "Minha assinatura",
            "Abri o login do Claude numa janela própria.\n\n"
            "Entre na sua conta por lá (o navegador vai abrir) e depois volte aqui: "
            "eu confiro sozinho quando você fechar este aviso.")
        self._conferir_assinatura()

    def _sair(self):
        if not messagebox.askyesno("Minha assinatura",
                                   "Desconectar a sua conta Claude deste computador?"):
            return
        conta.sair()
        self._conferir_assinatura()

    def _testar(self):
        self.lbl_teste.config(text="Testando…", fg=MUTED)
        self.btn_teste.config(state="disabled")
        chave = self.var_chave.get()

        def trabalho():
            ok, msg = conta.testar(chave)
            self.after(0, lambda: self._resultado(ok, msg))

        threading.Thread(target=trabalho, daemon=True).start()

    def _resultado(self, ok: bool, msg: str):
        if self.winfo_exists():
            self.lbl_teste.config(text=msg, fg=OK if ok else WARN)
            self.btn_teste.config(state="normal")

    def _salvar(self):
        modo = self.var_modo.get()
        chave = self.var_chave.get().strip()
        if modo == "api" and not chave:
            messagebox.showwarning("Minha conta", "Cole a chave da API ou escolha outro modo.")
            return
        conta.salvar(modo, chave)
        self.ao_salvar()
        self.destroy()


class CardDialog(tk.Toplevel):
    def __init__(self, master: App, card: dict, job, on_save):
        super().__init__(master)
        self.title("Editar card")
        self.configure(bg=PANEL, padx=18, pady=18)
        self.transient(master)
        self.grab_set()
        self.card, self.on_save = card, on_save
        self.antes = {k: (list(v) if isinstance(v, list) else v) for k, v in card.items()}
        words = [w["w"] for w in job.tl["words"] if w["frase"] == card["frase"]]
        rows = [("Tipo", "tipo", planner.CARD_TYPES), ("Pílula (texto pequeno)", "pilula", None),
                ("Título (texto grande)", "titulo", None), ("Subtítulo (só na cartela)", "subtitulo", None),
                ("Palavra do título em cor", "destaque", None),
                ("Entra na palavra", "palavra", words), ("Itens (separe com ;)", "itens", None)]
        self.vars = {}
        for i, (label, key, options) in enumerate(rows):
            tk.Label(self, text=label, bg=PANEL, fg=MUTED, font=("Segoe UI", 9)).grid(
                row=i, column=0, sticky="w", pady=6, padx=(0, 14))
            val = "; ".join(card.get(key, [])) if key == "itens" else str(card.get(key, ""))
            v = tk.StringVar(value=val)
            self.vars[key] = v
            if options:
                w = ttk.Combobox(self, textvariable=v, values=list(options), width=46,
                                 state="readonly" if key == "tipo" else "normal")
            else:
                w = ttk.Entry(self, textvariable=v, width=48)
            w.grid(row=i, column=1, sticky="we", pady=6)
        tk.Label(self, text="Os textos saem em CAIXA ALTA no vídeo — na cartela do documentário, "
                            "só o subtítulo.", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8)).grid(row=len(rows), column=1, sticky="w")
        self.columnconfigure(1, weight=1)
        b = ttk.Frame(self, style="Panel.TFrame")
        b.grid(row=len(rows) + 1, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(b, text="Cancelar", command=self.destroy).pack(side="right", padx=6)
        ttk.Button(b, text="Salvar", style="Accent.TButton", command=self.save).pack(side="right")

    def save(self):
        for k, v in self.vars.items():
            val = v.get().strip()
            if k == "itens":
                itens = [x.strip() for x in val.split(";") if x.strip()]
                self.card["itens"] = itens
                pw = self.card.get("palavras_itens", [])
                self.card["palavras_itens"] = (pw + [""] * len(itens))[:len(itens)]
            else:
                self.card[k] = val
        self.on_save(self.antes, self.card)
        self.destroy()


class LegendaDialog(tk.Toplevel):
    """Corrige o texto de um bloco de legenda."""

    def __init__(self, master: App, texto: str, linha: dict):
        super().__init__(master)
        self.title("Corrigir legenda")
        self.configure(bg=PANEL, padx=18, pady=18)
        self.transient(master)
        self.grab_set()
        self.resultado = None
        tk.Label(self, text=f"{linha['t0']:.1f}s → {linha['t1']:.1f}s", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).pack(anchor="w")
        self.txt = tk.Text(self, bg=CARD, fg=FG, insertbackground=FG, bd=0, width=52, height=3,
                           font=("Segoe UI", 12), wrap="word", padx=10, pady=8)
        self.txt.insert("1.0", texto)
        self.txt.pack(fill="both", expand=True, pady=(6, 4))
        self.txt.focus_set()
        tk.Label(self, text=f"até {config.LEGENDA_MAX_CHARS} caracteres por linha, "
                            f"{config.LEGENDA_MAX_LINHAS} linhas", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8)).pack(anchor="w")
        b = ttk.Frame(self, style="Panel.TFrame")
        b.pack(fill="x", pady=(14, 0))
        ttk.Button(b, text="Cancelar", command=self.destroy).pack(side="right", padx=6)
        ttk.Button(b, text="Salvar", style="Accent.TButton", command=self._ok).pack(side="right")
        self.bind("<Control-Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self.destroy())
        master.wait_window(self)

    def _ok(self):
        self.resultado = self.txt.get("1.0", "end").strip()
        self.destroy()


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
