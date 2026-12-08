# Instalar o Editor de Reels

O programa vem num instalador único, com tudo dentro: Python, bibliotecas, ffmpeg,
Chromium e os modelos de transcrição. **Não é preciso instalar Python, nem ffmpeg, nem
Chrome, nem Git.**

> Para atualizar o programa depois, veja [ATUALIZAR.md](ATUALIZAR.md).
> Para mexer no código, veja a seção "Trabalhar no código" no fim deste arquivo.

---

## 1. Instalar

Baixe em **[github.com/wallysonsa/editor-de-reels/releases/latest](https://github.com/wallysonsa/editor-de-reels/releases/latest)**
— é sempre a versão mais nova, no mesmo endereço.

São 1,7 GB para baixar. Dois cliques no arquivo → Avançar → Instalar.

- Não pede senha de administrador (instala em `%LOCALAPPDATA%\Programs\Editor de Reels`).
- Ocupa cerca de 2,8 GB em disco.
- O Windows pode mostrar "Windows protegeu o seu PC" — é só porque o instalador não tem
  assinatura digital paga. Clique em **Mais informações → Executar assim mesmo**.
- Cria atalho na área de trabalho e no Menu Iniciar.

Pronto: o programa já abre e já edita.

## 2. Ligar a sua conta do Claude

O editor usa o Claude para o **plano criativo** do vídeo: quais frases entram, em que
ordem, onde entra cada card, que cores usar. O resto (transcrever, cortar, enquadrar,
renderizar) é feito na sua máquina, sem internet.

Cada instalação usa a conta de quem está nela. Na lateral do programa, clique em
**Minha conta…** e escolha:

### Opção A — a sua assinatura Claude (recomendado)

1. No editor: **Minha conta… → Entrar na minha conta Claude**. Se o Claude Code não
   estiver nesta máquina, ele pergunta e instala para você (instalador oficial da
   Anthropic, alguns minutos numa janela própria).
2. Em seguida abre o login oficial da Anthropic no seu navegador; entre com a sua
   conta (Pro ou Max).
3. Volte ao editor. Ele confere sozinho e mostra **Conectada**.

> **O app do Claude não é o Claude Code.** São programas diferentes: o editor precisa do
> Claude Code, que é o que entende `claude auth login`. Instalar só o app deixa o editor
> dizendo que não achou nada. Para instalar à mão, no cmd:
> `curl -fsSL https://claude.ai/install.cmd -o install.cmd && install.cmd`

> **Estar logado no app do Claude não basta.** O app guarda a conta dele num lugar que um
> programa de fora não consegue ler, então o passo 2 é um login separado, uma vez só por
> computador. Sem ele o programa avisa que falta o login e cai no modo offline, em vez de
> quebrar no meio da edição.

Não tem nada para digitar e não aparece cobrança extra: o plano criativo entra no consumo
normal da sua assinatura. O editor nunca vê a sua senha — quem faz o login é o Claude.

### Opção B — Chave da API (você paga por uso)

1. Entre em [console.anthropic.com](https://console.anthropic.com) → **API keys** →
   **Create key** e copie a chave (começa com `sk-ant-`).
2. No editor: **Minha conta… → Chave da API**, cole a chave, clique em **Testar** e
   depois em **Salvar**.

A chave fica guardada **criptografada neste Windows** (DPAPI), só o seu usuário consegue
abrir. Copiar o arquivo para outro computador não serve de nada. O custo é por uso e fica
na casa de centavos de dólar por vídeo — o programa mostra quantos tokens cada plano
gastou, no quadro da lateral.

### Opção C — Offline (sem Claude)

Funciona sem conta nenhuma: o plano sai de regras locais (corta pausas, escolhe apoios,
tira as cores da embalagem, monta os cards pelo texto). Zero tokens, zero custo. O vídeo
sai pronto, só com menos capricho nas escolhas criativas.

Dá para alternar quando quiser: a caixinha **Usar o Claude no plano**, na lateral,
desliga só para um trabalho.

> Cada pessoa usa a conta dela. Não entre na conta de outra pessoa nem compartilhe a sua
> chave: além de estourar o limite de uso, isso contraria os termos da Anthropic.

## 3. Onde ficam as suas coisas

| O que | Onde |
|---|---|
| Programa | `%LOCALAPPDATA%\Programs\Editor de Reels` |
| Seus trabalhos e vídeos prontos | `%LOCALAPPDATA%\EditorDeReels\trabalhos` |
| Memória do programa (correções, marcas, vocabulário) | `%LOCALAPPDATA%\EditorDeReels\dados` |
| Conta do Claude (criptografada) | `%LOCALAPPDATA%\EditorDeReels\conta.json` |

Desinstalar apaga o programa e **não** apaga os seus trabalhos nem a memória.

## 4. Se algo der errado

**Menu Iniciar → Editor de Reels → Testar a instalação**. Ele roda cada peça de verdade
— ffmpeg, transcrição, Chromium, motion graphics, fonte, conta — e diz qual falhou:

```
  ffmpeg ............. OK — ffmpeg version 9.1-full_build
  transcrição ........ OK — modelo small carregou e rodou
  chromium + motion .. OK — motion graphic renderizado (76 KB)
  Tudo certo: 9 de 9. Esta instalação está completa.
```

Tem também **Diagnóstico**, mais curto, que mostra a versão, de onde o código está sendo
carregado e os caminhos de cada ferramenta. Mande uma dessas telas para quem te passou o
programa — é por aí que se descobre se o problema é instalação, atualização ou conta.

---

## Trabalhar no código (para quem desenvolve o editor)

Isto é só para quem vai mudar o programa, não para quem usa.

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

Gerar o instalador: [ATUALIZAR.md](ATUALIZAR.md).

### Manter dois computadores iguais

Antes de trabalhar, `git pull`; depois de mexer, `git push`. Um computador por vez — se
os dois mexerem no mesmo arquivo antes de um `pull`, o Git avisa do conflito.

### O que o Claude não precisa no outro computador

O programa chama o Claude com `--setting-sources ""`: sem skills, sem agentes, sem MCP.
As skills deste PC (`edicao-reels-produto`, `reels-produto-briefing`…) servem para
conversar com o Claude, não para o programa funcionar. Se quiser levá-las, copie
`%USERPROFILE%\.claude\agents` e `%USERPROFILE%\.claude\skills`.
