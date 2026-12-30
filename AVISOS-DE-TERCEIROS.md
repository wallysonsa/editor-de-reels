# Avisos de terceiros

O Editor de Reels embute e utiliza software de terceiros. Cada componente continua sob a
sua própria licença, que **prevalece** sobre a [licença do Editor de Reels](LICENCA.md)
quanto àquele componente e pode conceder a você direitos que a nossa licença não dá —
inclusive copiar e redistribuir aquele componente isoladamente.

Esta lista cobre a versão 1.0.3 do código e o instalador 1.0.0. Quem gera o instalador
deve revisá-la quando mudar `requisitos.txt` ou o que o `empacotar\gerar.ps1` baixa.

## Embutidos no instalador

| Componente | Versão | Licença | Origem |
|---|---|---|---|
| Python | 3.12 | PSF License 2.0 | [python.org](https://docs.python.org/3/license.html) |
| FFmpeg (`ffmpeg.exe`, `ffprobe.exe`) | build gyan.dev | **GPL v3** — ver a nota abaixo | [gyan.dev](https://www.gyan.dev/ffmpeg/builds/) |
| Chromium | via Playwright | BSD-3-Clause e licenças de seus próprios terceiros | [chromium.org](https://chromium.googlesource.com/chromium/src/+/main/LICENSE) |
| Modelo Whisper `medium` (convertido) | Systran/faster-whisper-medium | MIT | [Hugging Face](https://huggingface.co/Systran/faster-whisper-medium) |
| Montserrat | — | SIL Open Font License 1.1 | [editor_reels/assets/fonts/LICENSE](editor_reels/assets/fonts/LICENSE) |
| Poppins | — | SIL Open Font License 1.1 | [editor_reels/assets/fonts/LICENSE-Poppins.txt](editor_reels/assets/fonts/LICENSE-Poppins.txt) |
| Inter | — | SIL Open Font License 1.1 | [editor_reels/assets/fonts/LICENSE-Inter.txt](editor_reels/assets/fonts/LICENSE-Inter.txt) |

## Bibliotecas Python

| Pacote | Versão | Licença |
|---|---|---|
| faster-whisper | 1.2.1 | MIT |
| CTranslate2 | 4.9.0 | MIT |
| onnxruntime | 1.32.0 | MIT |
| av (PyAV) | 19.0.2 | BSD-3-Clause — os *wheels* embutem bibliotecas do FFmpeg sob LGPL 2.1+ |
| tokenizers | 0.23.3 | Apache 2.0 |
| huggingface-hub | 2.4.0 | Apache 2.0 |
| opencv-python-headless | 4.10.0.84 | Apache 2.0 |
| playwright | 1.65.2 | Apache 2.0 |
| anthropic | 2.17.0 | Apache 2.0 |
| numpy | 2.2.6 | BSD-3-Clause |
| tqdm | — | MPL 2.0 e MIT |

Tkinter, usado na interface, vem do próprio Python e carrega Tcl/Tk sob licença estilo
BSD.

## Ferramentas de build (não vão no instalador)

| Ferramenta | Licença | Observação |
|---|---|---|
| PyInstaller | GPL 2.0 com exceção de *bootloader* | A exceção autoriza expressamente empacotar programa proprietário. Não contamina o código do Editor de Reels. |
| Inno Setup | Licença própria, permissiva | Autoriza gerar instalador de produto comercial. |

## Nota sobre o FFmpeg — pendência conhecida

As builds do gyan.dev são compiladas com `--enable-gpl` e, portanto, estão sob **GPL
v3**. O programa as chama como executável externo, por linha de comando
([editor_reels/render.py](editor_reels/render.py)) — não há vínculo de biblioteca com o
nosso código. Mesmo assim, **distribuir** essas builds junto do instalador implica as
obrigações da GPL para aquele binário: fornecer o código-fonte correspondente ou oferta
escrita de fornecê-lo, manter os avisos de licença e não restringir a redistribuição do
próprio FFmpeg.

Hoje o render usa o codificador `libx264`, que é GPL-only. Trocar para uma build LGPL do
FFmpeg exige antes trocar o codificador. **Esta pendência precisa ser resolvida antes de
qualquer venda do instalador.**
