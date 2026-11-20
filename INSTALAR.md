# Instalar o Editor de Reels em outro notebook

O programa inteiro são 31 arquivos (~1 MB de código mais a fonte e os dados aprendidos).
O que pesa não é o programa: são os pré-requisitos (Python, ffmpeg, Chrome, Claude) e o
modelo do Whisper, que o próprio programa baixa na primeira vez.

A pasta `trabalhos\` (os vídeos já editados, 2 GB neste PC) **não** vai junto — cada
notebook tem a sua. A pasta `dados\` vai junto, porque é a memória do programa
(correções de transcrição, vocabulário, cores de marca, planos aprovados).

---

## 1. Pré-requisitos no notebook novo

| O que | Como | Detalhe importante |
|---|---|---|
| **Python 3.12** | python.org → Windows installer (64-bit) | Marque **Add python.exe to PATH**. Deixe a instalação **só para você** (não marque "for all users"), para ficar em `%LOCALAPPDATA%\Programs\Python\Python312` — é o caminho que o `Abrir Editor de Reels.vbs` procura |
| **ffmpeg (full build)** | gyan.dev/ffmpeg/builds → "full" | Descompacte e deixe `ffmpeg.exe` e `ffprobe.exe` em **`C:\ffmpeg\bin`** (ou qualquer pasta que esteja no PATH) |
| **Google Chrome** | google.com/chrome | O programa usa o Chrome instalado para desenhar os motion graphics |
| **App Claude (Claude Code)** | claude.ai/download | Entre com **a mesma conta deste PC**. É o login da conta que dá acesso, não o computador — não precisa de chave de API |
| **Git** | git-scm.com | Só para baixar e atualizar o programa |

## 2. Baixar o programa

No notebook novo, abra o PowerShell e rode:

```powershell
git clone https://github.com/wallysonsa/editor-de-reels.git "$HOME\Documents\CLAUDE EDITOR DE VIDEOS"
```

(Se o repositório tiver outro nome ou dono, troque a URL.)

## 3. Instalar as bibliotecas Python

```powershell
cd "$HOME\Documents\CLAUDE EDITOR DE VIDEOS"; python -m pip install -r requisitos.txt
```

Não precisa rodar `playwright install`: o programa usa o Chrome que já está instalado.

## 4. Conferir se está tudo no lugar

```powershell
cd "$HOME\Documents\CLAUDE EDITOR DE VIDEOS"; python -c "from editor_reels import config; print('ffmpeg:', config.FFMPEG); print('chrome:', config.CHROME); print('claude:', config.find_claude())"
```

As três linhas têm que mostrar um caminho. Se alguma reclamar, falta aquele pré-requisito
(ou o caminho dele precisa entrar em `editor_reels\config.py`).

## 5. Abrir

Dois cliques em **Abrir Editor de Reels.vbs**. Para ter o atalho na área de trabalho:
clique com o botão direito no `.vbs` → Enviar para → Área de trabalho (criar atalho).

Na **primeira análise** o programa baixa os modelos do Whisper (`medium` e `small`,
cerca de 1,9 GB) para `%USERPROFILE%\.cache\huggingface`. Isso acontece uma vez só —
deixe a internet livre nessa primeira vez. Se quiser evitar o download, copie a pasta
`.cache\huggingface` deste PC para o mesmo lugar no notebook novo.

---

## Manter os dois notebooks iguais

Os dois usam o mesmo repositório. A regra é simples: **antes de trabalhar, `git pull`;
depois de mexer em algo, `git push`.**

Puxar o que mudou no outro notebook:

```powershell
cd "$HOME\Documents\CLAUDE EDITOR DE VIDEOS"; git pull
```

Enviar o que você mudou neste:

```powershell
cd "$HOME\Documents\CLAUDE EDITOR DE VIDEOS"; git add -A; git commit -m "o que mudou"; git push
```

## Criar funcionalidades novas com o Claude no notebook novo

Funciona igual a este PC, porque o que dá acesso é a conta:

1. Abra o app Claude no notebook novo e entre com a mesma conta.
2. Abra a pasta `CLAUDE EDITOR DE VIDEOS` como projeto (aba Code).
3. Peça a mudança normalmente. O Claude edita os arquivos ali.
4. No fim, `git add -A; git commit; git push` — e no outro notebook, `git pull`.

Trabalhe em um notebook por vez. Se os dois mexerem no mesmo arquivo antes de um
`pull`, o Git avisa do conflito no `push` e aí é preciso resolver à mão.

### O que o Claude **não** precisa no notebook novo
O programa chama o Claude com `--setting-sources ""`, ou seja, sem skills, sem agentes
e sem MCP. Então as skills e os agentes que existem neste PC (`editor-reels`,
`edicao-reels-produto`...) **não** são necessários para o programa funcionar — eles só
servem quando você conversa com o Claude. Se quiser levá-los também, copie
`%USERPROFILE%\.claude\agents` e `%USERPROFILE%\.claude\skills`.

## Sem internet para o Git? (pendrive)

Copie a pasta `CLAUDE EDITOR DE VIDEOS` inteira **menos** `trabalhos\` e `__pycache__\`.
Depois siga do passo 1 ao 5. Você perde só a atualização automática: para cada mudança
nova, copiar de novo.
