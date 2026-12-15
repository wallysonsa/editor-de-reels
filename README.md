# Editor de Reels

Transforma os takes brutos de um vídeo de produto em um Reels vertical 9:16 pronto para
publicar: corta as pausas, escolhe os planos, encaixa B-roll, queima a legenda e desenha
os motion graphics.

O trabalho pesado roda no seu computador. O Claude é chamado **uma vez por vídeo**, e só
para o plano criativo — o que ordem dos takes, cards e textos devem ser. Transcrição,
corte, legenda, som e render são locais.

## Instalar

### [⬇ Baixar o instalador](https://github.com/wallysonsa/editor-de-reels/releases/latest)

Dois cliques no arquivo baixado e pronto. Não precisa de Python, ffmpeg, Chrome nem
baixar modelo no primeiro uso: tudo vem dentro.

Instala em `%LOCALAPPDATA%\Programs`, sem pedir senha de administrador. O Windows pode
mostrar "Windows protegeu o seu PC" porque o instalador não é assinado — **Mais
informações** → **Executar assim mesmo**. Passo a passo e solução de problemas em
**[INSTALAR.md](docs/instalar.md)**.

Para conferir se a instalação ficou completa:

```powershell
& "$env:LOCALAPPDATA\Programs\Editor de Reels\editar-cli.exe" --autoteste
```

Ele roda cada peça de verdade — ffmpeg, Whisper, Chromium, fonte, conta, escrita — e diz
qual falhou, se alguma falhar.

## Usar

1. **Escolher pasta…** — a pasta com os takes brutos de um vídeo.
2. **Estilo do vídeo** — Produto (cortes limpos e motion graphics), Sem áudio (Reels mudo:
   clipes curtos, zoom alternado e transições, sem trilha e sem legenda) ou Evento (acabamento
   documentário: cartelas sóbrias, câmera lenta no momento emotivo, sem efeito sonoro e
   vinheta da logo), somando *Dinâmico até 45 s* se quiser ritmo rápido e teto de duração.
   Depois **Analisar e planejar**.
3. Revise em três abas: **Sequência** (tira e devolve frases ou o take inteiro, troca o B-roll),
   **Cards** (prévia sobre o frame, edita o texto, escolhe a cor) e
   **Legendas** (blocos já sincronizados com a fala).
4. **Renderizar**.

Um trabalho aberto não prende o programa: **← Projetos**, ao lado do nome no topo, fecha o
que está aberto e devolve a lista — dá para escolher outra pasta sem sair. Nada se perde: o
trabalho continua em *Continuar um trabalho* e reabre com um clique. Na mesma lista, o **✕**
de cada linha apaga aquele projeto — o plano, as legendas e o vídeo renderizado — para
liberar espaço. Os takes brutos nunca são tocados: eles moram na sua pasta, não aqui.

A engrenagem, no alto à direita, guarda o que se mexe de vez em quando: a conta do Claude,
**Checar atualizações** e **Aparência** — tema **Escuro** ou **Claro**. A troca é na hora,
sem fechar o programa, e a escolha fica nesta máquina. As duas paletas foram medidas pela
regra de contraste da WCAG: todo texto que você precisa ler passa de 4,5:1.

O manual completo — efeitos sonoros, paletas, o dicionário de correções, motion graphics,
como corrigir um vídeo já feito — está em **[LEIA-ME.md](LEIA-ME.md)**.

## A conta do Claude é de quem usa

Cada instalação usa a conta do seu próprio dono, em **Minha conta…**. São três opções:

| Opção | Como funciona |
|---|---|
| **Minha assinatura Claude** | um clique em **Entrar na minha conta Claude** e o programa usa a sua assinatura Pro/Max |
| **Chave da API** | a chave da pessoa, guardada criptografada com a DPAPI do Windows |
| **Offline** | o plano sai de regras locais, sem gastar nada. Você ajusta na revisão |

A assinatura precisa do Claude Code nesta máquina — que é um programa à parte do app do
Claude — e de um login, uma vez só, pelo botão do próprio editor, que instala o Claude Code
se ele não estiver aí. **Estar logado no app do Claude não
basta**: o app guarda a conta num lugar que um programa de fora não lê. O editor confere o
login antes de pedir o plano, então não quebra no meio da edição por causa disso — na pior
hipótese avisa e segue offline.

Em *automático* o programa prefere a assinatura, que já está paga, e cai para a chave
depois. Sem nenhuma das duas, ele roda offline — funciona assim, só sem o plano criativo
do Claude.

A chave nunca sai da máquina. Os vídeos também não: na chamada do plano vão só a
transcrição da fala e um mosaico de frames pequenos, para a conta de quem está usando.

## Como as atualizações chegam

O programa é feito de duas camadas, e é isso que faz a atualização ser pequena:

| Camada | O que tem | Tamanho | Muda |
|---|---|---|---|
| **Runtime** (o instalador) | Python, bibliotecas, ffmpeg, Chromium, modelo do Whisper | 1,7 GB para baixar, 2,8 GB instalados | quase nunca |
| **Código** | o editor e os assets | 360 KB de download | a cada mudança |

Mudou o código? A pessoa clica em **Checar atualizações**, o programa baixa 360 KB daqui
e se reabre sozinho na versão nova. Ninguém baixa 1,7 GB de novo. Quando uma versão do código precisa de
biblioteca nova, ela declara isso e o programa a recusa em vez de quebrar, avisando que
falta um instalador mais novo.

Como publicar uma atualização: **[ATUALIZAR.md](docs/atualizar.md)**.

## Licença

O Editor de Reels é software proprietário: este repositório é público para ser lido e
auditado, não para ser redistribuído. Os termos estão em **[LICENCA.md](LICENCA.md)**, e
o contrato de quem instala o programa em **[EULA.txt](EULA.txt)** — o instalador o mostra
antes de copiar arquivo algum.

O programa embute software de terceiros (Python, FFmpeg, Chromium, o modelo Whisper, a
fonte Montserrat e as bibliotecas de `requisitos.txt`), cada um sob a sua própria
licença, que prevalece sobre a nossa quanto àquele componente. A lista completa está em
**[AVISOS-DE-TERCEIROS.md](AVISOS-DE-TERCEIROS.md)** — inclusive uma pendência aberta: a
build do FFmpeg que vai embutida hoje é GPL.

## O que o programa aprende

Corrigindo uma legenda ou o texto de um card, o programa guarda o par e aplica sozinho
nos próximos vídeos — é assim que ele passa a escrever o nome das marcas certo. Essa
memória fica em `%LOCALAPPDATA%\EditorDeReels\dados`, só na máquina de quem usa, e não
vem neste repositório.

## Trabalhar no código

```powershell
git clone https://github.com/wallysonsa/editor-de-reels.git
cd editor-de-reels
python -m pip install -r requisitos.txt
python EditorReels.py
```

Precisa de Python 3.12, ffmpeg no PATH, Chrome instalado e, para o plano criativo, o
Claude Code logado ou uma chave da API. O passo a passo completo, o diagnóstico e como
gerar o instalador estão em **[docs/desenvolver.md](docs/desenvolver.md)**.

## Os documentos

| Documento | Para quem |
|---|---|
| **[LEIA-ME.md](LEIA-ME.md)** | manual de uso: estilos, efeitos, paletas, legendas, motion graphics |
| **[docs/instalar.md](docs/instalar.md)** | instalar e ligar a conta do Claude |
| **[docs/atualizar.md](docs/atualizar.md)** | publicar versão nova e gerar instalador |
| **[docs/desenvolver.md](docs/desenvolver.md)** | mexer no código do editor |
| **[CLAUDE.md](CLAUDE.md)** | arquitetura, convenções e as réguas de estilo |
| [LICENCA.md](LICENCA.md) · [EULA.txt](EULA.txt) · [AVISOS-DE-TERCEIROS.md](AVISOS-DE-TERCEIROS.md) | licença e avisos |
