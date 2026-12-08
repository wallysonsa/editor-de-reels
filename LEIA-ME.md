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
   - **Sequência**: espaço (ou clique duplo) tira e devolve uma frase; clique duplo na coluna *Apoio* troca o B-roll da narração.
   - **Cards**: clique mostra a **prévia** do card sobre o frame do vídeo; clique duplo edita o texto; espaço remove. Abaixo da prévia você troca a **cor dos cards**.
   - **Legendas**: a fala já vem quebrada em blocos sincronizados. Clique duplo (ou Enter) corrige o texto de um bloco.
4. **Renderizar** — gera o vídeo, confere e escreve o relatório.
5. **▶ Ver vídeo** abre o resultado; **Abrir pasta do resultado** mostra os arquivos.

Desmarque *Usar o Claude* para trabalhar offline, sem gastar nada: o plano sai de regras locais e você ajusta na revisão.

## Estilo do vídeo (lateral)
Dois estilos, que se excluem, mais dois seletores ao lado deles:

| Estilo | O que faz |
|---|---|
| **Legendas / cortes dinâmicos** | o fluxo do dia a dia: corte apertado, legenda animada com a palavra forte em destaque, motion graphics variados e punch de zoom nos cortes que caem numa palavra forte |
| **Evento (recap)** | compilado de um evento em ordem cronológica. Respira mais, o momento é o protagonista: cards mais curtos e menos frequentes, legenda discreta |

Ao escolher a pasta, o programa já marca um dos dois pelo nome dos arquivos — é só conferir.

| Seletor | O que faz |
|---|---|
| **Duração** | o teto do vídeo: sem limite, 30, 45, 60 ou 90 s. Deixou de ser um estilo porque qualquer estilo pode ter (ou não) limite |
| **Legenda** | qual preset de legenda queima no vídeo (veja abaixo). Trocar de estilo traz de volta o preset que combina com ele |
| **Variar motion** | sorteia outras animações de card, outro ritmo de B-roll e outros whooshes. O corte e os textos não mudam |

O limite de duração também aperta o ritmo — quanto mais curto, mais rápido o corte:

| | Sem limite | Até 90/60 s | Até 45/30 s |
|---|---|---|---|
| Pausa removida (estilo Legendas) | a partir de 0,16 s | 0,14 s | 0,12 s |
| Plano mínimo antes de trocar o zoom | 0,8 s | 0,7 s | 0,6 s |
| B-roll | um a cada 4–6 s | 3,5–5 s | 3–4 s |
| Entrada / saída do motion graphic | 0,28 / 0,20 s | 0,24 / 0,18 s | 0,20 / 0,15 s |
| Cards pedidos ao Claude | 1 a cada 3–5 s | 3–4,5 s | 2–4 s |

Se o corte passar do limite, o programa encurta nesta ordem: repetição de frase, conectivo, apoio
sem função, benefício secundário, B-roll sobrando. **Abertura, argumento principal e CTA nunca
saem.** Se ainda assim não couber, ele avisa no registro e no relatório em vez de acelerar o
áudio — aí você tira uma frase na aba *Sequência*.

Pode trocar o estilo depois de analisar: a duração se recalcula na hora, sem chamar o Claude de novo.

## Legenda queimada
A legenda é parte do estilo, não um detalhe. Três presets:

| Preset | Como fica |
|---|---|
| **Palavra-chave em destaque** | blocos de até 5 palavras, caixa alta, corpo 78, e a palavra forte do bloco na cor da marca |
| **Palavra por palavra** | até 3 palavras por vez, corpo 96, e a palavra que está sendo falada acende na cor da marca, 12% maior |
| **Bloco limpo** | a legenda discreta de sempre: duas linhas, branca, sem destaque |

A palavra que acende é a mesma que o plano usou para disparar o card (ou, se nenhuma do bloco
for, a palavra mais longa com conteúdo). É isso que faz legenda e motion graphic parecerem
uma coisa só. A entrada de cada bloco é animada pelo próprio libass, sem custo de render.

Corrigir o texto de um bloco na aba *Legendas* continua funcionando: o programa redistribui
os tempos das palavras novas para o destaque não acender na palavra errada.

## Variação: por que dois vídeos não saem iguais
Cada trabalho guarda uma **semente**. Dela saem a animação de entrada de cada card (máscara,
pop, slide, giro, desfoque, abertura pelo meio, letra por letra), a inclinação dos carimbos e
selos, o alinhamento de algumas pílulas, a cadência do B-roll e qual dos três desenhos de
whoosh toca em cada corte. Duas regras: a animação **nunca repete** a do card anterior, e a
mesma semente dá sempre o mesmo vídeo — re-renderizar não muda nada. O botão **Variar motion**
sorteia outra.

## Punch de zoom
No estilo *Legendas*, um corte que cai em cima de uma palavra forte entra 6% maior e assenta
em 4 frames. No máximo um a cada 3,5 s, e nunca no estilo *Evento*. Como a janela visível
nunca passa do tamanho do recorte, o punch não amplia pixel nenhum além do que já seria
ampliado. O relatório lista onde cada punch caiu.

## Efeitos sonoros
Sem música. O programa gera os sons por código, sempre abaixo da narração:

| Som | Quando entra | Nível |
|---|---|---|
| **whoosh de título** (0,46 s) | entrada de título, carimbo e selo de destaque: o ar sobe e no fim cai um grave curto, junto com o card assentando | −19 dB |
| **whoosh de corte** (0,5 s) | troca de take e troca de B-roll, em 3 desenhos que a semente alterna | −22 dB |
| **tick / impacto grave** | cards menores: chips, pílula, selos, equação | −24 dB |
| **rise** (1,5 s) | 1,5 s antes do CTA | −26 dB |

Cada som cai no frame exato da animação e tem fade de 20 ms nas pontas. A trilha segue duas
distâncias: **0,9 s entre dois sons quaisquer** e **2 s entre dois sons do mesmo tipo** — um
whoosh de corte logo antes de um whoosh de título é justamente o acabamento que se quer, mas
dois whooshes de corte colados soam repetitivos. Quando dois brigam pelo mesmo instante, fica o
mais importante. Os efeitos abaixam sozinhos quando a voz entra, e o vídeo termina normalizado
em −14 LUFS. O relatório lista cada som com o tempo e o motivo.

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
veja [INSTALAR.md](INSTALAR.md).

A única coisa a configurar é a **sua conta do Claude**, em **Minha conta…** na lateral: o app
Claude logado na sua assinatura, ou a sua chave da API, ou nada (modo offline, zero tokens).

Rodando do código, em vez do instalado: Python 3.12 com o `requisitos.txt`, mais ffmpeg,
Chrome e o Claude Code na máquina (ou a pasta `empacotar\vendor\` já gerada, que o programa
usa primeiro).
