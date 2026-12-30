# Editor de Reels

Programa local (Windows) que edita takes brutos em um Reels vertical 9:16.
**O trabalho pesado roda na máquina do usuário.** O Claude é chamado **uma vez por
vídeo**, e só para o plano criativo (ordem dos takes, cards, textos). Transcrição,
corte, legenda, som e render são locais, com ffmpeg e faster-whisper embutidos.

Interface em Tkinter, tudo em português — código, comentários, commits e documentos.

## Arquitetura

Duas camadas, e é isso que faz a atualização ser barata:

| Camada | Conteúdo | Muda |
|---|---|---|
| **runtime** (`.exe` do instalador) | Python, bibliotecas, ffmpeg, Chromium, modelo Whisper · 2,8 GB | quase nunca |
| **código** (`editor_reels/`) | os módulos do editor + assets · 360 KB | toda mudança |

`arranque.py` roda **antes** de qualquer import do editor: escolhe a camada de código
mais nova que serve ao runtime instalado e a põe no `sys.path`. Não pode importar
`editor_reels`.

Rodando do código, a pasta do programa é a do `arranque.py` — nunca
`Path(__file__).parent.parent` de dentro de `editor_reels/`, que apontaria para dentro
de uma atualização baixada.

### Módulos (`editor_reels/`, ~6.200 linhas)

`config.py` é o centro: caminhos, parâmetros de saída, **ESTILOS**, **TIPOS**, legendas,
paletas, sons, e a descoberta de ffmpeg/Chromium/Claude Code. Quase todo módulo importa
só `config` e seus pares diretos.

| Módulo | Papel |
|---|---|
| `media.py` | inventário da pasta, classificação dos clipes (`fala` / `narracao` / `apoio`), `Clip` |
| `analysis.py` | leitura dos frames, rosto, cor, miniaturas (OpenCV) |
| `audio.py` | envelope RMS, efeitos sonoros gerados em código (whoosh/tick/rise) |
| `planner.py` | **o único ponto que fala com o Claude**: prompt, chamada, validação e `plan_offline` |
| `timeline.py` | o plano vira linha do tempo: cortes, zoom, B-roll, câmera lenta |
| `captions.py` | quebra da legenda em blocos sincronizados e escreve o `.ass`, com **presets** e palavra destacada |
| `render.py` | monta e executa os grafos do ffmpeg: vídeo **em lotes**, áudio numa passada |
| `vinheta.py` | fecho com a logo (depende de `logo.png` do usuário) |
| `estilo.py` | resolve/guarda a escolha dos botões (acabamento × ritmo) |
| `erro.py` | relatório de erro: monta, **anonimiza** e manda |
| `pipeline.py` | orquestra as etapas de um trabalho (`Job`) |
| `ui.py` | a janela inteira (1.744 linhas — o maior arquivo) |
| `memory.py` | memória aprendida: marcas, copy, paletas e as **lições** do seu ajuste (fica fora do Git) |
| `conta.py` | descobre qual Claude Code da máquina está logado |
| `atualizacao.py` | compara versão, baixa e troca a camada de código |

### Fluxo de um vídeo

`scan` (inventário e tipo) → `transcrever` → `analisar` → `planejar` (Claude ou offline)
→ revisão do usuário nas abas → `renderizar` → checagem → relatório.

O plano é gravado **duas vezes** quando nasce: `plano.json` (que a revisão edita) e
`plano-original.json` (que ninguém toca). No botão de renderizar, `Job.aprender()`
compara os dois e `memory.aprender` guarda a diferença em `dados/licoes.json`. É daí
que saem `corta_abertura`, `card_rejeitado`, `pos_preferida` e `resumo_para_prompt`,
que o `plan_offline` e o prompt do Claude consultam no vídeo seguinte.

## Fonte do vídeo

`config.PRESETS_LEGENDA` — **três famílias e nada mais**: Montserrat, Poppins, Inter. A
escolha fica em `legendas.json` → `preset`, por trabalho, e entra na assinatura da
legenda **e** na `cards_signature`: a fonte vale para a legenda queimada e para o card.
Um vídeo tem uma letra só.

Antes eram quatro presets que mexiam em tamanho, cor, posição e destaque ao mesmo tempo.
Isso disputava com o acabamento (que já decide tamanho e posição) e com a paleta (que já
decide cor), e ainda pedia que um lojista escolhesse algo que ele não sabe nomear. Fonte
ele olha e reconhece.

- **Corpo igual não é tamanho igual.** Medida a altura da maiúscula a 72 px: Montserrat
  dá 32, Poppins 28, Inter 37. Daí o `escala` de cada preset (1.0 / 1.14 / 0.87),
  aplicado no fim do `captions.spec` — depois do acabamento, para o documentário
  continuar menor que o produto em qualquer uma das três.
- **O `bold` do Inter é `False`.** O estático que vai junto já é peso 700 e se declara
  "Regular"; pedir negrito por cima faz o libass engordar na marra uma fonte que já é
  grossa, e a letra borra.
- **Uma fonte por pasta do `.ass`.** `captions.ttf_do` copia só o arquivo do preset.
  O libass acha a família pelo nome de dentro do arquivo: deixar as três ali ao lado é
  convidar a errada a ganhar.
- **A conferência é da fonte DESTE trabalho** (`fonte_ok(leg)`). Com Poppins escolhida,
  faltar o Montserrat não é motivo para o vídeo sair sem legenda.
- As amostras da aba Legendas saem do próprio material da pessoa, numa faixa de altura
  **fixa** (`previa_legenda.ALTURA_FAIXA`) para as três: tira de altura diferente faz
  comparar moldura em vez de letra.

O maquinário de palavra destacada (`destaque`, `_destaque_idx`, `_palavras_do_bloco`)
continua em `captions.py` e desligado: nenhum preset o liga. Quando voltar, as regras
são as de sempre — **`texto` manda sobre `palavras`** (corrigir a legenda muda `texto` e
não mexe em `palavras`; usar a lista velha escreveria o texto ANTIGO na tela) e a
**quebra de linha conta largura, não caractere** (com dois tamanhos no mesmo bloco,
contar caractere mente).

## Texto dos cards

O card **acrescenta, nunca repete**: se ele diz o que está sendo falado naquele segundo,
não está fazendo nada — a legenda já diz. As regras de copy vivem no prompt do
`planner.py` (bloco `COPY DOS CARDS`) e valem também para o offline:

- 1 a 4 palavras, sem ponto final.
- **Abertura é gancho, não crachá.** Quem está passando o dedo não conhece a marca e não
  para por causa dela. `plan_offline` não põe mais o nome da pasta em caixa alta no
  título: `nome_limpo` descarta `drive-download-2026…`, e de "Infinity Labs - ProNutri"
  fica "PRONUTRI".
- **Número cru ganha de adjetivo.** "ABSORVE 2X MAIS" > "ALTA ABSORÇÃO".
- **`_forte` mantém a ordem da fala.** Pôr o número na frente lia "30 TEM WHEY": trocar
  palavra de lugar inventa uma frase que ninguém disse, e na tela isso soa a erro. O que
  sai são as muletas do começo ("e então a gente tem aqui o…"), não a ordem.

## Estilos de vídeo

Duas dimensões independentes, que o usuário combina nos botões:

- **ritmo** (`config.ESTILOS`): `padrao` · `dinamico` (até 45 s) · `cortado` — decide a
  cadência. Os ritmos se excluem entre si (`estilo.RITMOS`); `cortado` traz a medição
  dos Reels de referência e sugere um preset de legenda (`preset_legenda`), que a
  escolha na aba Legendas continua podendo trocar.
- **acabamento** (`config.TIPOS`): `produto` · `evento` · `mudo` — entra por cima do
  ritmo (menos o limite de duração).

| Acabamento | O que é |
|---|---|
| `produto` | apresentação de produto: cortes limpos, legenda, motion graphics, som |
| `evento` | acabamento de **documentário** para qualquer cobertura: cartela discreta, grade suave, apoio longo, câmera lenta no momento emotivo, sem efeito sonoro, vinheta da logo |
| `mudo` | **só o corte**: clipes de 2,0–3,2 s, zoom alternado, corte seco (sem dissolve). Sem transcrição, sem legenda, sem efeito sonoro, sem cartela/motion e sem a vinheta da logo; a trilha é uma faixa silenciosa e a música entra na pós. A duração entregue é a do corte, sem cauda. O Claude decide só a **ordem** (é aí que está o storytelling) |

**Para acrescentar um estilo basta uma entrada nova em `config.TIPOS`.** Pendentes, que
o usuário já pediu: tutorial, depoimento, oferta.

### As duas réguas (valem para qualquer proposta nova)

1. **Isto torna um vídeo diferente do anterior?** O incômodo que originou os estilos é que
   todos os vídeos ficavam parecidos. Daí vieram a variação por semente (animações de card,
   cadência de B-roll, variantes de whoosh) e os presets de legenda.
2. **O que é de formato pode ser fixo; o que é de um cliente tem de sair do material ou
   ficar editável.** Roteiro, papéis, cor e textos de um trabalho específico não entram no
   código — quando não dá para tirar cor dos clipes, usa-se `config.PALETA_NEUTRA`.

## Versão e release

`editor_reels/versao.py` → `CODIGO` sobe a **cada** mudança no editor.
`RUNTIME_MINIMO` sobe **só** quando entra biblioteca nova.

- **Mudança de código** (95% dos casos): sobe `CODIGO`, sobe a mesma versão em
  `empacotar/versao.json` com uma linha em `notas` (é o texto que a pessoa lê na janela da
  atualização), commit e push. Quem decide a versão é o `versao.json` do `main`: enquanto
  ele não mudar, ninguém recebe atualização. Ver `/nova-versao`.
- **Biblioteca nova**: `requisitos.txt` **e** `hiddenimports` do
  `empacotar/EditorDeReels.spec` (o PyInstaller não analisa o código do editor), sobe
  `empacotar/runtime.json` e `RUNTIME_MINIMO`, gera instalador. Ver `/novo-runtime`.

Commits em português, no imperativo, descrevendo o efeito para quem usa — e quando
subirem versão, com o número entre parênteses:
`Atualização enxerga a camada já baixada (1.0.15)`.

## As duas caras da janela

A mesma máquina de estado, dois rostos. **Modo simples** (o padrão de quem instala) são
três cartões — pasta, tipo, criar — e nada mais; **modo completo** é a janela de sempre,
com a lateral e as abas. Quem decide o que o programa faz continua sendo `self.acao` e
`ACOES`: o modo simples só **mostra** esse estado e chama os mesmos métodos. Duas máquinas
de estado para o mesmo fluxo seria o jeito garantido de uma discordar da outra.

- Os dois modos leem os **mesmos** `var_est`: trocar de modo não perde escolha nenhuma.
- No modo simples o botão do rodapé sai do ar. Dois botões iguais disputando a mesma
  tarefa é exatamente o que a tela veio desfazer — o mesmo motivo pelo qual a tela de
  começo já fazia do cartão inteiro o alvo do clique.
- **Entrar no projeto é botão, no passo 3.** Era um rótulo de 9 pt grudado no pé da
  janela ("Quero conferir antes"). Quem acabou de escolher a pasta está olhando para o
  passo 3, não para o rodapé, e simplesmente não via que dava para conferir antes de
  gastar o render.
- Reabrir um trabalho tem de existir nos dois: é no simples que a pessoa menos sabe se
  virar sem isso. `_pintar_recentes` desenha a lista nas duas telas.

## Relatar um problema

`erro.py` monta o relatório e **o anonimiza antes de ele aparecer na tela**. O registro
está cheio de nome de pasta e de arquivo do cliente, e isso é material de quem usa.

- **Caminho tem espaço.** `Documents\Infinity Labs - ProNutri` é o caso comum. Um padrão
  que pare no primeiro espaço cobre `...\Infinity` e deixa `Labs - ProNutri` na tela —
  ou seja, deixa passar justamente o nome do cliente. O padrão vai até o fim da linha e
  engole o que vier junto; perder um pedaço de frase é barato, vazar cliente não é.
- **Caminho do próprio programa fica.** É ele que diz em que linha quebrou. Só o nome de
  usuário do Windows sai, e com borda de palavra — "User" mora dentro de "Users".
- **A extensão fica, o nome não.** "não abri um .mov" e "não abri um .mp4" são bugs
  diferentes.
- **Nada sai sozinho.** A tela mostra o texto final, editável, e quem aperta enviar é a
  pessoa. Para onde vai fica em `dados/suporte.json`, fora do Git: e-mail cravado em
  repositório público vira alvo de robô de spam em dias.

## Convenções

- Mensagem de erro diz **a causa e o que fazer**, nunca estoura crua do ffmpeg/OpenCV.
  Vários commits do histórico são exatamente isso; não regrida.
- **O render não volta a ser um grafo único do ffmpeg.** Um decodificador por take vivo
  ao mesmo tempo mediu 10,5 GB de pico com 24 takes 4K, e em máquina de 8 ou 16 GB isso
  vira swap: é o antigo "trava e não conclui". `config.RENDER_LOTE` tem a tabela medida.
- **Etapa não crava a própria fatia do progresso**: ela reporta 0 a 1 e quem chama
  decide onde cai, com `media.faixa`. Era por isso que a barra andava para trás.
- Chamada longa do ffmpeg usa `media.run_prog`, que lê o `-progress` e vai dizendo onde
  está. Sem isso a barra fica muda por minutos e a previsão de término congela.
- **Filtro que estica tempo não cria quadro.** `setpts` remarca os tempos e o `zoompan`
  logo abaixo re-crava o stream no `fps` dele, descartando o esticamento: a peça em
  câmera lenta saía curta. Por isso o `fps` explícito em `_broll_filter`. Onde o estilo
  tem transição, uma peça curta trunca a cadeia de xfade inteira e o vídeo congela no
  meio — o sintoma não aparece perto da causa.
- **A checagem de atualização pergunta ao GitHub antes de olhar o disco.** Na ordem
  contrária, uma camada baixada e nunca ativada vira o teto do programa: ele anuncia a
  versão que está na pasta `codigo/`, volta, e nunca enxerga a que acabou de sair.
- **A prévia do card não espera o render.** `timeline.fonte_em` diz qual bruto está na
  tela no tempo `t` do vídeo montado e em que ponto dele; `preview._fundo` recorta esse
  quadro com o MESMO `box` que o render vai usar e o card cai no mesmo pixel (medido:
  caixa idêntica nos dois caminhos). Antes a aba Cards dizia "a prévia aparece depois do
  primeiro render" — o contrário do que uma prévia serve para fazer. O recorte vem em
  pixels da fonte e o quadro já veio reduzido: reescalar a caixa pela razão entre os dois
  não é detalhe, é o que impede a prévia de mentir justamente sobre a posição.
- **Cada cartela custa ~100 capturas de tela do Chromium**, uma por quadro, em 1080×1920 com
  transparência, e depois uma sobreposição no vídeo. Estilo que não pede texto na tela não
  gera card: `plan_mudo` devolve `cards: []` no `sem_audio`, e aí o `render_overlay` sai na
  primeira linha sem nem importar o Playwright.
- **Callback que estoura não pode matar a bomba de eventos.** O `_pump` re-agenda a si mesmo
  na última linha; uma exceção dentro de um `done` escapava da função inteira, o `after`
  nunca rodava e a janela congelava para sempre — com o trabalho terminado e o vídeo já em
  disco. Para quem usa, o sintoma é "travou no fim", e não tem nada a ver com o render:
  foi o que custou três versões para achar. Qualquer valor que um estilo deixe nulo
  (`lufs` no `sem_audio`) tem de ser tratado antes de entrar numa conta na tela.
- Arquivo que o inventário deixou de fora é **listado**, não ignorado em silêncio.
- **Nada de tamanho de janela cravado.** 1280x820 com mínimo de 1120x700 cabia no monitor
  grande e estourava no notebook (1366x768, ou qualquer tela com a escala do Windows em
  125%): a janela nascia mais alta que a tela, o Windows cortava o rodapé e o fim das
  colunas desaparecia — foi assim que a cor dos cards "não existia" numa máquina e
  aparecia em outra. Coluna alta rola (`_coluna_rolavel`); janela abre pelo que a tela
  aguenta (`_geometria_que_cabe`).
- **A posição do card é conta, não constante.** `timeline.area_at` lê o rosto no frame em
  que o card entra e o põe acima da cabeça; quando a pessoa se mexe no meio da frase ou
  há duas na cena, ele cai no rosto assim mesmo. Quem está vendo decide: a aba Cards move
  o card e `timeline.com_posicao` aplica isso por cima, de `plano.json` → `pos` (por card,
  nunca no código — é escolha de um trabalho). `y` é sempre medido do topo do vídeo: com
  `anchor` "top" é a borda de cima do card, com "bottom" é a de baixo.
- **Lição de um vídeo só não manda em nada.** Toda regra aprendida espera
  `memory.MIN_REPETICOES` ocorrências e `MIN_CONFIANCA` de proporção. E errar cortando é
  pior que errar deixando: o que sobra você vê na revisão, o que foi cortado sozinho não
  — por isso devolver uma frase cancela a regra do começo dela (`devolvida`), para sempre.
- **Aprender nunca pode impedir o vídeo de sair.** A chamada em `render()` vive num
  `try`; se a memória estiver corrompida, o vídeo renderiza e o Registro avisa.
- **`rmtree` confere a raiz antes.** `pipeline.delete_job` e `previa_legenda.gerar`
  apagam pasta; os dois checam que o caminho cai mesmo dentro de `trabalhos/` ou de
  `dados/`. Um erro de chamada não pode virar um apagão na pasta errada.
- Som, legenda e textos ficam em `config.py`, não espalhados nos módulos.
- `dados/`, `trabalhos/` e `codigo/` ficam fora do Git: têm material de cliente.
- Só recursos gratuitos e locais — nada de serviço pago de geração.
- O programa é Windows (`.exe` embutidos, `ctypes.wintypes` no `conta.py`). Neste
  container Linux dá para ler, analisar e alterar o código, **não** para rodar a UI nem
  o render.

## Documentos

`README.md` é a porta de entrada (GitHub) · `LEIA-ME.md` é o manual de uso ·
`docs/instalar.md` e `docs/atualizar.md` são o detalhe · `EULA.txt`, `LICENCA.md` e
`AVISOS-DE-TERCEIROS.md` são legais e **vão instalados** (caminhos fixos no
`empacotar/instalador.iss` — não mover).
