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


def _sig(cards, paleta, est) -> str:
    """Identidade do conteúdo: texto, tempo, cor e estilo. Muda qualquer um, refaz o build()."""
    return json.dumps([cards, paleta, est], sort_keys=True, default=str)


class PreviewEngine:
    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.t = threading.Thread(target=self._loop, daemon=True)
        self.t.start()
        self._sig = None

    def request(self, base_mp4, cards, paleta, t, width, callback, est=None):
        """Pede uma prévia; descarta pedidos antigos ainda na fila.

        `est` é o estilo do trabalho: é dele que saem a semente (e portanto as
        animações sorteadas) e as durações de entrada/saída. Sem ele a prévia
        mostrava uma animação e o vídeo final mostrava outra.
        """
        while not self.q.empty():
            try:
                self.q.get_nowait()
            except queue.Empty:
                break
        self.q.put((str(base_mp4), cards, paleta, float(t), int(width), callback, est or {}))

    def close(self):
        self.q.put(None)

    # ---------------------------------------------------------------- interno
    def _loop(self):
        page = browser = pw = None
        try:
            for job in iter(self.q.get, None):
                base, cards, paleta, t, width, cb, est = job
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
                        page.evaluate("() => fontesProntas()")
                    sig = _sig(cards, paleta, est)
                    if sig != self._sig:
                        page.evaluate("d => build(d)",
                                      {"cards": cards, "paleta": paleta, "estilo": est})
                        self._sig = sig
                    page.evaluate("t => render(t)", t)
                    png = page.screenshot(omit_background=True)
                    cb(self._compose(base, png, t, width))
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
    def _compose(base: str, png: bytes, t: float, width: int) -> np.ndarray:
        frame = media.grab_frame(base, t, width)                       # RGB
        ov = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
        ov = cv2.resize(ov, (frame.shape[1], frame.shape[0]), interpolation=cv2.INTER_AREA)
        if ov.shape[2] == 4:
            a = ov[:, :, 3:4].astype(np.float32) / 255.0
            rgb = ov[:, :, :3][:, :, ::-1].astype(np.float32)
            out = frame.astype(np.float32) * (1 - a) + rgb * a
        else:
            out = ov[:, :, ::-1].astype(np.float32)
        return out.clip(0, 255).astype(np.uint8)


def frame_png(img: np.ndarray, path) -> str:
    cv2.imwrite(str(path), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    return str(path)
