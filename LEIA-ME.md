# Editor de Reels

Programa local que edita takes brutos em um Reels vertical 9:16, no padrão aprovado.
Todo o trabalho pesado roda no seu computador. O Claude é chamado **uma vez por vídeo**, só para o plano criativo.

## Como abrir
Dê dois cliques no atalho **Editor de Reels** na área de trabalho.

Rodando do código, em vez do instalado: dois cliques em **Abrir Editor de Reels.vbs**.

## Como usar
A lateral mostra os quatro passos, os números do vídeo (duração, cards, trechos, tokens, volume), a paleta e os trabalhos recentes.

1. **Escolher pasta…** — a pasta com os takes brutos de um vídeo.
2. **Estilo do vídeo** — marque como este vídeo deve ser editado (veja abaixo) e clique em
   **Analisar e planejar**: transcreve, limpa os cortes e monta o plano criativo.
3. Revise nas abas:
   - **Sequência**: espaço (ou clique duplo) tira e devolve uma frase. Na linha do take — a que mostra o nome do arquivo — a mesma tecla **tira o take inteiro**, para quando um take não ficou bom; apertando de novo ele volta com as mesmas frases que estavam marcadas. Clique duplo na coluna *Apoio* troca o B-roll da narração.
   - **Cards**: clique mostra a **prévia** do card sobre o frame do vídeo; clique duplo edita o texto; espaço remove. Abaixo da prévia você troca a **cor dos cards** e **move o card** que caiu no rosto (arrastando).
   - **Legendas**: a fala já vem quebrada em blocos sincronizados. Clique duplo (ou Enter) corrige o texto de um bloco.
4. **Renderizar** — gera o vídeo, confere e escreve o relatório.
5. **▶ Ver vídeo** abre o resultado; **Abrir pasta do resultado** mostra os arquivos.

Desmarque *Usar o Claude* para trabalhar offline, sem gastar nada: o plano sai de regras locais e você ajusta na revisão.

## Estilo do vídeo (botões da lateral)
Quatro botões: três acabamentos, que se excluem, e um ritmo, que soma com qualquer um.

| Botão | O que faz |
|---|---|
| **Produto** | o fluxo de sempre: cortes limpos e motion graphics no padrão aprovado |
| **Evento** | acabamento documentário: cartelas sóbrias, apoio mais longo, câmera lenta no momento emotivo, sem efeito sonoro e vinheta da logo no fim |
| **Sem áudio** | Reels mudo: clipes curtos em corte rápido, zoom alternado e transição entre eles, sem trilha e sem legenda. A música você põe no CapCut |
| **Dinâmico até 45 s** | ritmo rápido e teto de 45 segundos. Soma com qualquer um dos três |

Produto, Evento e Sem áudio se excluem; **Dinâmico até 45 s** se soma a qualquer um deles. Ao
escolher a pasta, o programa já marca Produto ou Evento pelo nome dos arquivos — é só conferir.
**Sem áudio** nunca vem marcado sozinho: é escolha sua.

### O que o Evento faz de diferente
É um acabamento inteiro, não só um aviso ao Claude. Vale para qualquer cobertura de evento —
ação social, institucional, inauguração, feira, workshop, aula, bastidor: alguém falando em
câmera, B-roll e fotos do dia. O acabamento é do formato; o conteúdo sai do que os takes mostram.

| | Produto | Evento (documentário) |
|---|---|---|
| Pausa removida | a partir de 0,18 s | só acima de 0,40 s, deixando 0,15 s — a fala respira |
| Fala cortada ao meio | pode, para caber no tempo | nunca: sai tropeço, falso começo e repetição, nada mais |
| Motion graphic | pílula, carimbo, selo, CTA | só **cartela**: barra fina na cor da marca + título discreto no canto superior esquerdo, com subtítulo opcional |
| Quantas | 1 a cada 3–5 s | no máximo 5 em 100 s (uma a cada ~18 s); a abertura e o fecho nunca saem |
| B-roll sobre a fala | 1,2 a 2,2 s, a partir de 2 s do take | 2,3 a 3,5 s, só depois de 3,5 s — a pessoa aparece primeiro |
| Câmera lenta | não | 0,82× nos apoios que o plano marcou como momento emotivo (abraço, mãos, close) |
| Cor | contraste e saturação de produto | grade documentário: sombra levantada, vinheta discreta, pouca saturação |
| Legenda | Montserrat 72 px no rodapé | Montserrat 58 px mais acima, até 22 caracteres ou 5 palavras por bloco, sem terminar linha em "de", "para", "que" |
| Efeito sonoro | whoosh, tick e rise | nenhum — a música você põe no CapCut |
| Volume | loudnorm numa passada | mede e aplica ganho fixo + limitador, para não comer a fala do fecho |
| Fim | acaba no último frame | dissolve de 0,42 s para a vinheta da logo, 3,3 s |

### Sem áudio (Reels mudo)
Para material em que não há fala, ou em que a fala não interessa: cobertura, bastidor,
making-of, produto em uso, antes e depois. O vídeo sai **sem trilha nenhuma e sem legenda** —
a música entra depois, no CapCut, e o corte já está no ritmo dela.

- **Não transcreve.** O Whisper nem roda, então a análise acaba em segundos em vez de minutos.
- **Clipes curtos:** 1,6 a 3,2 s cada, com os tempos alternando (longo, curto, médio, curto) —
  dois clipes seguidos nunca têm a mesma duração, que é o que faz o corte parecer montado.
  O primeiro e o último respiram um pouco mais (2,8 s e 3,0 s).
- **Zoom alternado:** um clipe entra fechando, o seguinte abrindo, 12% em cada um.
- **Transição entre todos:** 0,30 s, alternando dissolve com varreduras (`smoothleft`,
  `smoothup`, `smoothright`, `circleopen`).
- **Ordem decidida pelo Claude:** ele recebe uma miniatura de cada clipe e devolve a ordem —
  abre no plano que situa o lugar, alterna aberto/médio/detalhe e guarda a imagem mais forte
  para o fim. Também escolhe quais clipes ganham um tempo a mais, quais entram em câmera lenta
  (0,75×) e o texto da cartela de abertura. Com o Claude desligado, fica a ordem da pasta.
- **Acabamento do Evento:** mesma grade de cor, mesma cartela discreta e a mesma vinheta da
  logo no fim.
- No relatório saem a ordem final, o sentido do zoom de cada clipe e as transições usadas.

O arquivo sai com uma faixa de áudio em silêncio, porque muito aplicativo não toca um mp4 sem
faixa nenhuma. É silêncio de verdade (−91 dB), não som de ambiente baixo.

### Evento sem fala (compilado)
Nem todo evento tem depoimento: às vezes são três clipes do dia, com o som do ambiente e
mais nada. O corte normal não serve aí, porque ele é construído em cima das palavras
transcritas — sem fala, não há palavra e não haveria o que montar.

Quando o programa não reconhece **nenhuma** fala e o estilo é Evento, ele monta um
compilado, e avisa no registro:

- os clipes entram na ordem em que estão na pasta, cada um com o som do ambiente dele;
- cada clipe fica com até 10 s (menos, se você marcou *Dinâmico até 45 s*), com push-in
  suave e recorte no centro;
- clipe sem trilha de áudio entra em silêncio, em vez de ficar de fora;
- o som do ambiente vai para −18 LUFS, não para os −14 da fala: é fundo, e ainda vai
  entrar música no CapCut;
- sai uma cartela de abertura com o nome da pasta — troque o texto na aba *Cards*;
- sem legenda (não há o que legendar) e sem chamar o Claude, então não gasta token;
- a vinheta da logo fecha igual.

Se você esperava fala e caiu no compilado, é sinal de que o áudio não chegou: confira a
trilha dos arquivos, apague o trabalho em *Trabalhos recentes* e rode **Analisar** de novo.

**A logo da vinheta é um arquivo seu.** Ponha um PNG de fundo transparente chamado `logo.png`
na pasta dos brutos (vale só para aquele vídeo) ou em `%LOCALAPPDATA%\EditorDeReels\dados`
(vale para todos). O fundo sai num gradiente da cor primária escolhida na aba *Cards*. Sem
logo, o vídeo é entregue sem vinheta e o registro diz onde pôr o arquivo.

O que muda em cada ritmo:

| | Padrão | Dinâmico até 45 s |
|---|---|---|
| Pausa removida | a partir de 0,18 s (0,05 antes / 0,07 depois) | a partir de 0,12 s (0,04 / 0,05) |
| Plano mínimo antes de trocar o zoom | 0,9 s | 0,6 s |
| B-roll | um a cada 4–6 s | um a cada 3–4 s |
| Entrada / saída do motion graphic | 0,30 s / 0,22 s | 0,20 s / 0,15 s |
| Duração | sem limite | no máximo 45 s |

Se o corte passar de 45 s, o programa encurta nesta ordem: repetição de frase, conectivo, apoio
sem função, benefício secundário, B-roll sobrando. **Abertura, argumento principal e CTA nunca
saem.** Se ainda assim não couber, ele avisa no registro e no relatório em vez de acelerar o
áudio — aí você tira uma frase na aba *Sequência*.

Pode trocar o estilo depois de analisar: a duração se recalcula na hora, sem chamar o Claude de novo.

## Efeitos sonoros
Sem música. O programa gera três sons por código, sempre abaixo da narração:

| Som | Quando entra | Nível |
|---|---|---|
| **whoosh** (0,5 s) | troca de take e troca de B-roll | −22 dB |
| **tick / impacto grave** | entrada de título, carimbo, selo ou equação (um por bloco) | −24 dB |
| **rise** (1,5 s) | 1,5 s antes do CTA | −26 dB |

Cada som cai no frame exato da animação, tem fade de 20 ms nas pontas, e a trilha nunca passa de
**um som a cada 2 segundos** — quando dois caem perto, fica o mais importante. Os efeitos abaixam
sozinhos quando a voz entra, e o vídeo termina normalizado em −14 LUFS. O relatório lista cada som
com o tempo e o motivo.

Para desligar tudo, `SOM_LIGADO = False` em `editor_reels\config.py` (os níveis e a densidade
também estão lá, no bloco `SOM_*`).

## Cor dos cards
Na aba **Cards**, abaixo da prévia, fica a faixa **COR DOS CARDS**:

- clique em um dos temas prontos (rosa, vermelho, laranja, amarelo, verde, azul, roxo, preto)
  e a cor troca na hora, com a prévia junto;
- **Principal** e **Fecho** abrem o seletor de cores do Windows para qualquer cor. A principal
  pinta pílulas, a palavra em destaque, os selos e as barras; o fecho fecha o gradiente;
- marque **só no card selecionado** para dar cor própria a um card só: ele aparece na lista
  escrito nessa cor, com um ponto na frente. Trocar a cor do vídeo inteiro limpa as cores próprias;
- **Guardar como cor da marca** salva a dupla em `dados\marcas.json`. Os próximos vídeos dessa
  marca já nascem com ela, inclusive no plano que o Claude monta;
- se a cor ficar clara demais para o texto branco, o aviso aparece embaixo dos botões.

A cor vive no `plano.json`: clicar em **Renderizar** reaproveita o vídeo base e refaz só os
motion graphics. É rápido e não gasta token nenhum.

## Mover um card que caiu no rosto
O programa põe o card acima da cabeça de quem fala, lendo o rosto no frame em que o card
entra. Quando a pessoa se mexe no meio da frase, ou quando há duas pessoas na cena, o card
pode cair bem no rosto mesmo assim. Na aba **Cards**, abaixo da prévia, fica **POSIÇÃO DO
CARD**:

- **arraste a prévia** com o mouse: enquanto você arrasta, um contorno pontilhado mostra onde
  o card vai parar; ao soltar, a prévia é refeita já no lugar novo;
- as **setas do teclado** ajustam de 8 em 8 px (com **Shift**, de 40 em 40) — clique na prévia
  uma vez para ela receber as setas;
- cards centralizados andam só para cima e para baixo; a **cartela** do acabamento
  documentário, que fica encostada na margem esquerda, anda também para os lados;
- o card movido aparece na lista com **✥** na frente, e embaixo da prévia o texto diz a altura
  escolhida, em pixels do vídeo (1080×1920, contados do topo);
- **Voltar à posição automática** devolve o card ao cálculo do programa.

A posição é de um card só e vive no `plano.json`, em `pos` — reabrir o trabalho mantém o que
você escolheu, e **Renderizar** refaz só os motion graphics.

## Legendas
O programa queima a legenda no vídeo: **Montserrat Bold**, branca com contorno escuro, no rodapé,
até duas linhas de 26 caracteres. Não precisa abrir outro editor.

- A legenda sai da própria transcrição, já sincronizada com o corte.
- Na aba **Legendas** você corrige qualquer bloco. O texto corrigido fica salvo em
  `trabalhos\<nome>\legendas.json` e sobrevive a um novo render.
- **Legenda no vídeo** (na mesma aba) liga e desliga a legenda desse vídeo.
- **Refazer da transcrição** joga fora as correções e monta os blocos de novo.
- Corrigiu e clicou em **Renderizar**? Só a última etapa é refeita (cortes e motion graphics
  são reaproveitados): leva segundos, não precisa refazer o vídeo.

O desenho da legenda (tamanho, cor, contorno, posição, caracteres por linha) está em
`editor_reels\config.py`, no bloco `LEGENDA_*`. A fonte vai junto do programa em
`editor_reels\assets\fonts\Montserrat-Bold.ttf` — não precisa instalar nada no Windows.

## O dicionário de correções
`dados\correcoes.json` guarda o que o Whisper erra e como deve sair:

```json
{
  "nutri maxi": "NutriMax",
  "lin apura": "Linha Pura",
  "laquetose": "lactose"
}
```

A chave é o errado (em minúsculas, pode ter várias palavras), o valor é o certo, escrito
exatamente como deve aparecer na legenda. O programa aplica sozinho em toda transcrição.

O programa **recusa** correção de palavra comum (`você`, `ser`, `vem`, `para`...) e par invertido
(`A → B` junto com `B → A`): regra assim serve para um vídeo e estraga todos os outros. Entradas
desse tipo que já estejam no arquivo continuam lá, mas não são aplicadas.

Três jeitos de alimentar:
1. **Corrigindo uma legenda** na aba Legendas — é o caminho normal. O programa compara o antes
   e o depois e guarda o par sozinho ("nutri maxi" → "NutriMax"), inclusive de várias palavras.
2. **Corrigindo o texto de um card** — igual ao anterior, para palavras soltas.
3. **Editando o arquivo à mão**, se preferir.

`dados\vocabulario.json` é a lista de nomes de marca e produto que vai no prompt do Whisper
antes de transcrever (os nomes das marcas que você edita, creatina, colágeno...). Escreva
os nomes **acentuados e do jeito certo**: a forma do
prompt contagia a saída. Nomes que você corrige na aba Legendas entram aqui automaticamente.

## Motion graphics
O desenho continua o aprovado (paleta da embalagem, faixa superior ou selo lateral, nada cobrindo
rosto ou produto, sem emoji e sem loop). O que mudou foi o acabamento:

- entrada em duas etapas: passa de 3% na escala e assenta;
- o texto é revelado por máscara, com uma barra fina na cor da marca correndo na frente — não é mais só opacidade;
- um brilho percorre a borda do card uma vez, na entrada;
- fundo dos cards com gradiente e grão muito sutil, e as partes entram em velocidades diferentes (parallax);
- número vira contagem até o valor em 0,5 s (ex.: 2 displays);
- títulos com tracking mais fechado e sombra mais limpa;
- halo suave atrás do produto só nos trechos de B-roll;
- wipe curto de 0,3 s na cor da marca quando um bloco entra logo depois de outro.

Tudo isso está em `editor_reels\assets\motion.html`.

## Corrigir um vídeo já feito
Clique duas vezes no nome em **Trabalhos recentes**. O programa recarrega a sequência, os cards e a prévia.
Ajuste e clique em **Renderizar**:

- mudou só a legenda → reaproveita tudo e refaz só a última etapa (segundos);
- mudou só o estilo → recalcula a duração na hora; o render refaz o que precisar;
- mudou só a cor, o card ou o texto → reaproveita o vídeo base e refaz só os motion graphics (bem mais rápido);
- mudou frase ou apoio → refaz o corte também.

Nada é pedido ao Claude de novo: o plano já está salvo em `trabalhos\<nome>\plano.json`.

## Nomes dos arquivos (modo produto)
- `take 1.MOV`, `take 3.MOV` — apresentador em câmera (a ordem é o número).
- `take 2 - narrado.MOV` — só o áudio, que toca sobre o B-roll.
- `videos de apoio (1).MOV` — B-roll do produto.

## O que o programa aprende
Em `dados/`:
- `correcoes.json` — correções de transcrição (ex.: laquetose → lactose, "nutri maxi" → NutriMax). Aplicadas sozinhas nos próximos vídeos.
- `vocabulario.json` — nomes de marca e produto que vão no prompt do Whisper.
- `marcas.json` — paleta e termos por marca.
- `exemplos.jsonl` — planos aprovados, enviados como exemplo nas próximas chamadas.

Quando você corrige uma palavra de um card ou de uma legenda, o programa guarda a correção.

## Transcrição
Modelo `medium` do Whisper, em português, rodando no seu PC (`WHISPER_MODEL` em `config.py`).
Foi medido num take real: o `small` quebrava o nome da marca em três palavras erradas, nas
três vezes em que ele aparece; o `medium`, com o vocabulário acentuado no prompt, escreve o
nome certo e acerta também cafeína, líquido, retenção e compulsão. Custa cerca de
0,8 segundo por segundo de áudio — uns 30 segundos a mais por vídeo. A retranscrição de
checagem no fim continua no modelo pequeno, que só procura palavra cortada pela edição.

## Saída
`trabalhos\<nome>\` guarda o vídeo final, o relatório, o contact sheet e os arquivos de trabalho
(`plano.json`, `timeline.json`, `legendas.json` e `estilo.json`, que podem ser editados à mão).
O relatório traz o estilo usado, o que foi cortado pelo limite de tempo e a lista dos efeitos sonoros.

## Precisa ter instalado
Nada. O instalador já traz Python, bibliotecas, ffmpeg, Chromium e os modelos de transcrição —
veja [INSTALAR.md](docs/instalar.md).

A única coisa a configurar é a **sua conta do Claude**, em **Minha conta…** na lateral: o app
Claude logado na sua assinatura, ou a sua chave da API, ou nada (modo offline, zero tokens).

Rodando do código, em vez do instalado: Python 3.12 com o `requisitos.txt`, mais ffmpeg,
Chrome e o Claude Code na máquina (ou a pasta `empacotar\vendor\` já gerada, que o programa
usa primeiro).
