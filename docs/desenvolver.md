# Trabalhar no código

Para quem vai mudar o editor, não para quem usa o programa. Quem só quer instalar está
em [instalar.md](instalar.md).

Antes de mexer, leia o **[CLAUDE.md](../CLAUDE.md)** na raiz: arquitetura das duas
camadas, o que cada módulo faz, como os estilos se combinam e o fluxo de versão.

## Ambiente
```powershell
git clone https://github.com/wallysonsa/editor-de-reels.git "$HOME\Documents\editor-de-reels"
cd "$HOME\Documents\editor-de-reels"; python -m pip install -r requisitos.txt
```

Precisa de Python 3.12, e das ferramentas que o instalador normalmente embute: ffmpeg no
PATH (ou em `C:\ffmpeg\bin`), Chrome instalado, e o Claude Code logado. Se você já gerou
o pacote uma vez, o próprio `empacotar\vendor\` serve: o `config.py` procura ali primeiro,
então ffmpeg, Chromium e modelos vêm de lá mesmo rodando do código.

```powershell
python EditorReels.py                 # a interface
python editar_cli.py --diagnostico    # conferir a instalação
python editar_cli.py C:\brutos --offline   # editar sem gastar tokens
```

Conferir que está tudo no lugar:

```powershell
python -c "from editor_reels import config, conta; print(config.FFMPEG); print(config.CHROME); print(conta.descrever())"
```

A pasta `dados\` não vem no clone — é a memória aprendida (nomes de cliente, copy de
campanha, paletas) e fica fora do Git de propósito. Sem ela o programa funciona e
aprende do zero; o instalador só embute essa memória se a pasta existir na máquina
onde o pacote é gerado.

Subir uma versão ou gerar o instalador: **[atualizar.md](atualizar.md)**,
ou os comandos `/nova-versao` e `/novo-runtime` do Claude Code.

## Manter dois computadores iguais

Antes de trabalhar, `git pull`; depois de mexer, `git push`. Um computador por vez — se
os dois mexerem no mesmo arquivo antes de um `pull`, o Git avisa do conflito.

## O que o Claude não precisa no outro computador

O programa chama o Claude com `--setting-sources ""`: sem skills, sem agentes, sem MCP.
Então nada do que está em `.claude/` é necessário para o programa funcionar — aquilo
serve para *desenvolver* o editor, e vem junto no clone. Não é preciso copiar nada
à mão entre computadores.
