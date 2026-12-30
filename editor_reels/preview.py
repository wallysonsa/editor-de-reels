"""Prévia de um card: compõe o frame do vídeo com o motion graphic, sem renderizar tudo.

O Playwright só funciona na thread que o criou, então o navegador vive em uma
thread própria e recebe pedidos por fila.
"""
from __future__ import annotations

import json
import queue
import threading

import cv2
import numpy as np

from . import config, media


def _sig(cards, paleta, fonte) -> str:
    """Identidade do conteúdo: texto, tempo, cor e fonte. Muda qualquer um, refaz o build()."""
    return json.dumps([cards, paleta, fonte], sort_keys=True, default=str)


class PreviewEngine:
    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.t = threading.Thread(target=self._loop, daemon=True)
        self.t.start()
        self._sig = None

    def request(self, base_mp4, cards, paleta, t, width, callback, fonte: dict | None = None,
                familia: str | None = None):
        """Pede uma prévia; descarta pedidos antigos ainda na fila.

        `fonte` é o quadro de fundo tirado do bruto (timeline.fonte_em), para quando
        ainda não há `base.mp4` — ou seja, antes do primeiro render, que é quando a
        prévia mais serve.
        """
        while not self.q.empty():
            try:
                self.q.get_nowait()
            except queue.Empty:
                break
        self.q.put((str(base_mp4), cards, paleta, float(t), int(width), callback, fonte, familia))

    def close(self):
        self.q.put(None)

    # ---------------------------------------------------------------- interno
    def _loop(self):
        page = browser = pw = None
        try:
            for job in iter(self.q.get, None):
                base, cards, paleta, t, width, cb, fonte, familia = job
                try:
                    if page is None:
                        from playwright.sync_api import sync_playwright
                        pw = sync_playwright().start()
                        browser = pw.chromium.launch(executable_path=config.CHROME,
                                                     args=["--no-sandbox", "--force-device-scale-factor=1",
                                                           "--disable-lcd-text", "--font-render-hinting=none"])
                        page = browser.new_page(viewport={"width": config.OUT_W, "height": config.OUT_H},
                                                device_scale_factor=1)
                        page.goto((config.ASSETS_DIR / "motion.html").as_uri())
                    sig = _sig(cards, paleta, familia)
                    if sig != self._sig:
                        page.evaluate("d => build(d)", {"cards": cards, "paleta": paleta,
                                                        "fonte": familia})
                        self._sig = sig
                    page.evaluate("t => render(t)", t)
                    png = page.screenshot(omit_background=True)
                    img, caixa = self._compose(base, png, t, width, fonte)
                    cb(img, None, caixa)
                except Exception as e:
                    cb(None, str(e))
        finally:
            try:
                if browser:
                    browser.close()
                if pw:
                    pw.stop()
            except Exception:
                pass

    @staticmethod
    def _caixa(ov: np.ndarray) -> tuple | None:
        """Onde o card está no quadro, em pixels da saída (None se não há card).

        Sai do próprio alfa da captura: o motion.html só desenha card, então tudo que
        não é transparente é o card. É isto que deixa a janela desenhar o contorno no
        lugar certo enquanto a pessoa arrasta o card para fora do rosto.
        """
        if ov.ndim != 3 or ov.shape[2] != 4:
            return None
        linhas = np.where(ov[:, :, 3].max(axis=1) > 8)[0]
        colunas = np.where(ov[:, :, 3].max(axis=0) > 8)[0]
        if not len(linhas) or not len(colunas):
            return None
        return (int(colunas[0]), int(linhas[0]), int(colunas[-1]), int(linhas[-1]))

    @staticmethod
    def _fundo(fonte: dict, width: int) -> np.ndarray:
        """O quadro de fundo tirado do bruto, com o recorte 9:16 que o render vai usar.

        O recorte vem em pixels da FONTE; o quadro que o grab_frame devolve já veio
        reduzido. Então a caixa é reescalada pela razão entre os dois — sem isso o
        corte cai em qualquer lugar menos onde o render vai cortar, e a prévia passa
        a mentir justamente sobre a posição, que é o que se foi ver.
        """
        alvo_w = max(width, 480)
        fr = media.grab_frame(fonte["path"], float(fonte.get("t") or 0.0), alvo_w)
        h, w = fr.shape[:2]
        box, sw = fonte.get("box"), fonte.get("src_w")
        if box and sw:
            k = w / float(sw)
            cw, ch, x, y = (int(round(v * k)) for v in box)
            cw, ch = max(2, min(cw, w)), max(2, min(ch, h))
            x, y = max(0, min(x, w - cw)), max(0, min(y, h - ch))
            fr = fr[y:y + ch, x:x + cw]
        else:
            # sem recorte guardado (apoio, B-roll): o 9:16 pelo centro, como o render faz
            alvo = 9 / 16
            if w / h > alvo:
                cw = int(h * alvo)
                fr = fr[:, (w - cw) // 2:(w - cw) // 2 + cw]
            else:
                ch = int(w / alvo)
                yy = min(max(0, int(h * 0.1)), max(0, h - ch))
                fr = fr[yy:yy + ch, :]
        return cv2.resize(fr, (width, int(width * config.OUT_H / config.OUT_W)),
                          interpolation=cv2.INTER_AREA)

    @classmethod
    def _compose(cls, base: str, png: bytes, t: float, width: int,
                 fonte: dict | None = None) -> tuple:
        frame = cls._fundo(fonte, width) if fonte else media.grab_frame(base, t, width)   # RGB
        ov = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
        caixa = cls._caixa(ov)                 # antes de reduzir: a caixa é da saída
        ov = cv2.resize(ov, (frame.shape[1], frame.shape[0]), interpolation=cv2.INTER_AREA)
        if ov.shape[2] == 4:
            a = ov[:, :, 3:4].astype(np.float32) / 255.0
            rgb = ov[:, :, :3][:, :, ::-1].astype(np.float32)
            out = frame.astype(np.float32) * (1 - a) + rgb * a
        else:
            out = ov[:, :, ::-1].astype(np.float32)
        return out.clip(0, 255).astype(np.uint8), caixa


def frame_png(img: np.ndarray, path) -> str:
    cv2.imwrite(str(path), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    return str(path)
