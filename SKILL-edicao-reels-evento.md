---
name: "edicao-reels-evento"
description: "Edita takes brutos de um evento (cobertura, bastidores, recap, ação social) em um Reels vertical 9:16 de até 2 minutos, contando a história em ordem cronológica, com legendas queimadas, fala principal intercalada com B-roll, flashes quentes pontuais e motion graphics sóbrios."
---

# Edição de Reels de evento (recap narrativo)

Skill separada da edicao-reels-produto. Não substitui nem altera aquela. Use esta quando o material for um evento e o objetivo for contar a história para quem não pôde estar presente. O foco é narrativa, ritmo e qualidade visual, não apresentação de produto.

## Referência aprovada
"Vitta+ · Treino Solidário / Casa de Nazaré" (dez/2026), 102 s, aprovado pelo usuário. Os números abaixo foram medidos nesse vídeo e são o alvo, não um limite rígido:

- Duração: 102 s, dos quais 4 s de selo final.
- 25 cortes. Plano médio 2,7 s, mediana 2,6 s. Mais curto 1,9 s, mais longo 10,8 s.
- Planos longos (6 a 11 s) só onde há fala contínua que sustenta; o B-roll fica entre 1,9 e 3 s.
- Legendas queimadas o tempo todo, trocando a cada 0,6 a 0,9 s.
- Duas transições especiais no vídeo inteiro, nada além disso.
- Loudness integrado -14,1 LUFS, LRA 5,2.

Quando o usuário disser "igual ao da Vitta+", é essa régua.

## Entrada
- Uma pasta no computador do usuário com os takes (vídeos MOV/MP4 e, se houver, fotos JPG/HEIC).
- Antes de tudo, liste a pasta e confirme o conteúdo: quantidade de vídeos, duração total e formatos. Se houver fotos, decida com o usuário se entram no vídeo.
- Separe os takes em **fala principal** (quem conduz o vídeo, falando para a câmera), **entrevista** (terceiros falando no local) e **apoio / B-roll** (ação, ambiente, detalhes, sem fala útil). Essa separação comanda a montagem inteira.
- Ordem: pela data e hora de gravação (metadados creation_time via ffprobe, ou a data no nome do arquivo, como dji_fly_AAAAMMDD_HHMMSS). Não use a data de upload do Drive, que pode não refletir a gravação. Se a ordem for ambígua, pergunte.
- Se a pasta for do Google Drive e não estiver no computador, peça ao usuário para baixá-la ou conectá-la antes de começar. O conector do Drive não entrega vídeo grande; o arquivo precisa estar em disco ou vir por link aberto.

## Parâmetros padrão (o usuário pode mudar)
- Formato: vertical 1080×1920, 30 fps, H.264 (crf 18), áudio AAC.
- Duração: até 120 segundos. Não é preciso atingir um tempo exato; priorize ritmo e clareza. Se o material pedir mais, condense.
- **Legendas queimadas no vídeo**, no padrão descrito abaixo. (Mudou: antes a skill entregava sem legenda. O vídeo aprovado tem legenda do início ao fim.)
- Sem música, para o usuário adicionar no CapCut, a menos que ele peça o contrário.
- Áudio ambiente: mantenha os sons do evento em volume baixo quando houver fala relevante, e normalize com loudnorm I=-14:TP=-1.5.

## Estrutura narrativa
Antes de montar, faça um roteiro e mostre ao usuário. Duas aberturas valem, escolha pelo material:

- **Abertura falada** (foi a do vídeo aprovado): quem conduz fala direto para a câmera nos primeiros 10 a 15 s, dizendo o que é e quando foi, com o título do evento na tela. Use quando houver um take de fala forte e limpo.
- **Abertura visual**: a imagem mais forte do evento, com título e data por cima. Use quando a fala de abertura for fraca ou não existir.

Depois:
1. Contexto e chegada (10 a 20 s): onde é, quem recebe, card com o nome do local.
2. Desenvolvimento (50 a 70 s): os momentos principais em ordem cronológica. Intercale fala e B-roll — nunca deixe mais de ~10 s de cabeça falante sem cobrir com imagem da ação.
3. Entrevista (quando houver): dê 15 a 25 s a quem é do local. A legenda identifica a pessoa pela própria fala; não é preciso lower third.
4. Encerramento (10 a 15 s): o melhor momento final (festa, dança, abraço, entrega) e o selo da marca.

A ordem cronológica é a regra. Não embaralhe os blocos sem motivo claro e explique qualquer desvio ao usuário.

## Pipeline
1. Inventário: ffprobe em todos os arquivos (duração, resolução, orientação, data de gravação). Descarte takes tremidos, desfocados, escuros ou sem nada útil, e informe quais foram descartados e por quê.
2. Proxies de análise em 540p para revisar rapidamente. Gere um contact sheet com um frame por take para ver o conteúdo.
3. Transcreva a fala principal e as entrevistas. A transcrição define o esqueleto do vídeo: escolha as frases que contam a história e corte o resto.
4. Seleção: escolha os melhores trechos de cada take (início e fim limpos, sem olhar para a câmera de forma constrangedora, sem mãos cobrindo a lente).
5. Limpeza de bordas: comece cada corte no momento de movimento ou ação, não no meio de uma pausa. Evite cortes que parem alguém no meio de um gesto.
6. Enquadramento vertical: recorte a partir do original, sempre com o ponto de interesse entre o terço superior e o centro. Alterne planos abertos e fechados para dar ritmo.
7. Ritmo: mire plano médio de 2,5 a 3 s. B-roll entre 1,9 e 3 s; só estenda além de 6 s quando houver fala sustentando. Se a média passar de 3,5 s, o vídeo está arrastado; se ficar abaixo de 2 s, está picotado.
8. Zoom in dinâmico: aplique um push-in suave (de 100% a 108% em 0,6 a 0,9 s) em cortes de ação. Use o mesmo zoom em sequências de menos de 0,9 s para não parecer tremido.
9. Transições: cortes secos são o padrão. Dissolves curtos (0,2 a 0,3 s) quando a passagem for de tempo. **No máximo dois flashes quentes no vídeo inteiro**, usados só para marcar virada de bloco (ver abaixo).
10. Cor: uma correção única e consistente em todo o vídeo, por exemplo eq=contrast=1.05:saturation=1.1:gamma=1.02. Não misture looks.
11. Áudio: fades de 12 a 15 ms em cada corte. Remova pausas longas dentro de falas, mantendo 0,15 s antes e depois de cada palavra.
12. Legendas e motion graphics: montados em HTML com Playwright (render determinístico, fundo transparente) e sobrepostos com ffmpeg.
13. Render final e checagem.

## Legendas
- Posição: centralizadas, com a base do texto por volta de 72 a 75% da altura. Nunca sobre o rosto.
- Estilo: sem serifa, peso 700 a 800, branco, com sombra suave para separar do fundo. Sem caixa de fundo, sem contorno grosso, sem emoji.
- Blocos de 2 a 5 palavras, trocando a cada 0,6 a 0,9 s, acompanhando a fala. Uma linha sempre que couber; duas no máximo.
- Pontuação só quando muda o sentido. Vírgula no fim do bloco quando a frase continua.
- Transcreva o que a pessoa disse, sem corrigir a fala. Nomes próprios e números precisam ser conferidos com o usuário antes de renderizar.
- Sem legenda sobre o selo final.

## Motion graphics (sóbrios e harmônicos)
- Paleta: pegue as cores da marca ou do evento. Se não houver, pergunte antes de definir. Use no máximo duas cores além de branco e preto.
- Tipografia: uma família só (por exemplo Montserrat, pesos 600 e 800). Títulos em caixa alta, textos curtos.
- **Título de abertura**: alinhado à esquerda, por volta de 12% da altura, com uma barra vertical fina de acento à esquerda. Nome do evento em caixa alta peso 800; abaixo, linha menor em caixa alta com espaçamento entre letras, trazendo data e contexto (ex.: "07 DE NOVEMBRO · 1 ANO DA VITTA+"). Fica na tela 3 a 4 s.
- **Card de local**: mesmo formato do título, com o nome do lugar e a cidade/bairro abaixo (ex.: "CASA DE NAZARÉ / FORTALEZA · MONTESE"). Entra quando a imagem apresenta o local.
- **Rótulo de bloco**: linha única em caixa alta com a barra de acento, para marcar uma etapa (ex.: "| ALIMENTOS ENTREGUES"). No máximo dois no vídeo.
- **Selo final**: 4 s, fundo chapado na cor escura da marca (na referência, um verde-petróleo próximo de #064e50), logo centralizado, nada mais. Sem legenda e sem texto extra.
- **Flash quente**: clarão branco-quente de cerca de 0,8 s (sobe em 0,4 s, cai em 0,4 s), estourando perto do branco com tom amarelado. É a única transição chamativa permitida, no máximo duas vezes, sempre em virada de bloco.
- Entrada e saída dos cards: 0,3 s de entrada com ease-out e 0,2 s de saída. Nada de efeitos aleatórios.
- Nunca cobrir rostos ou a ação principal. No máximo um elemento principal por vez.
- Sem emojis; use ícones SVG simples se precisar.

## Variação entre vídeos
Dois vídeos de eventos diferentes não podem sair iguais. A cada trabalho, varie dentro das faixas acima: qual abertura (falada ou visual), onde caem os dois flashes, quantos rótulos de bloco entram, a ordem de planos abertos e fechados. O que não varia é o padrão de legenda, o selo final e a ordem cronológica.

## Checagem antes de entregar
- Contact sheet de ~12 frames: aberturas, cortes, transições, motion graphics e encerramento. Nada sobreposto ao rosto ou à ação, e nenhum erro de texto.
- Duração final de até 120 s e resolução 1080×1920 (ffprobe). Se sair menor, o render ou a exportação reduziu: confira antes de entregar.
- Loudness integrado em torno de -14 LUFS **e true peak em -1,5 dBTP ou abaixo**. No vídeo de referência o true peak ficou em +0,19 dBTP, o que estoura; não repita.
- Plano médio entre 2,5 e 3 s (conte os cortes e divida).
- Transcrição rápida das falas para confirmar que nenhuma palavra foi cortada e que a legenda bate com o áudio.
- Na mensagem final, informe a duração, o plano médio, a ordem usada, os takes descartados e os textos aplicados nos motion graphics.

## Entrega
- Envie o arquivo com SendUserFile.
- Se a pasta estiver conectada ao computador, grave o arquivo lá com um nome claro, por exemplo "<Evento> - Reels recap.mp4".
