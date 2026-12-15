---
name: padrao-de-edicao
description: O padrão de edição aprovado do Editor de Reels — o que decide um corte, uma legenda, um card ou um acabamento. Use ao mexer no planner, na timeline, nas legendas, no render ou ao criar/ajustar um estilo de vídeo, e ao avaliar um vídeo que o usuário mandou. Não é um pipeline manual: quem edita é o programa.
---

# Padrão de edição aprovado

Substitui as quatro skills antigas (`edicao-reels-produto`, `edicao-reels-evento`,
`edicao-reels-documentario-social`, `reels-produto-briefing`), que descreviam um pipeline
**manual** — transcrever no container, cortar à mão, montar com ffmpeg a cada vídeo.
Isso virou o programa. Hoje:

> **Quem edita é `editor_reels/`. O Claude é chamado uma vez por vídeo, só para o plano
> criativo.** Nenhum vídeo é editado à mão no container.

Os **números** vivem em `config.py` e são a fonte da verdade. Esta skill guarda o
**porquê** — o julgamento editorial, que não está em nenhuma constante.

## O que decide um corte

- **Capriche nos começos e finais dos takes.** É o ponto de atenção nº 1 do usuário.
  Nada de respiração, "é...", olhar para o celular, mão indo parar a gravação. O
  envelope RMS acha o ataque real da primeira palavra; os timestamps do Whisper nas
  bordas não são confiáveis.
- Frase repetida (tropeço no fim de um take, regravação no começo do seguinte): fica só
  a versão boa. Frase truncada e falso começo saem.
- Conectivo solto no começo ("E...", "Então...") sai quando a frase funciona sem ele.
- **Nunca corte uma fala no meio para caber num tempo.** Se a fala é boa, o vídeo fica
  mais longo e corta-se só o silêncio. Encurtar depoimento se pergunta antes.
- Nunca cortar dentro de uma palavra. Fade de áudio em toda emenda.
- O corte é validado retranscrevendo o áudio já cortado: nenhuma palavra pode sair
  mutilada.
- Transcreva também os B-roll longos — pode haver um depoimento escondido num "take de
  apoio". Foi assim que apareceu a senhorinha recitando um poema, que virou o melhor
  momento de um vídeo.

## O que decide o acabamento

Dois eixos, descritos no `CLAUDE.md`: **ritmo** (`ESTILOS`) e **acabamento** (`TIPOS`).

- `produto` — o produto é o protagonista. Motion graphics harmônicos, sem exagero.
- `evento` — acabamento de **documentário**, para qualquer cobertura. A história do dia é
  a protagonista. Tudo mais contido: a fala respira (pausa maior antes de cortar), apoio
  mais longo, cartela discreta no canto em vez de pílula, câmera lenta no momento
  emotivo, sem efeito sonoro.
- `mudo` — o mesmo acabamento sem trilha e sem legenda. O Claude decide só a ordem dos
  clipes; o storytelling está na ordem.

Medidas de referência, do vídeo de evento aprovado (102 s): 25 cortes, plano médio 2,7 s,
legenda trocando a cada 0,6–0,9 s, duas transições especiais no vídeo inteiro, selo final
de 4 s.

## Entrega

Vertical 1080×1920, 30 fps. **Sem música** — o usuário põe no CapCut. Só recursos
gratuitos e locais, motion design em código. A vinheta precisa de um `logo.png` de fundo
transparente na pasta dos brutos ou na pasta de dados; sem o arquivo, o vídeo sai sem
vinheta.

## As duas réguas

1. **Isto torna um vídeo diferente do anterior?** O que originou os estilos foi todos os
   vídeos ficarem parecidos. Qualquer proposta nova passa por aqui primeiro.
2. **Formato pode ser fixo; cliente, não.** Roteiro, papéis, cor e textos de um trabalho
   específico saem do material ou ficam editáveis. Vitta+ é um cliente, não um modelo —
   o que o trabalho dele deixou foi o acabamento e a logo animada no fim, não o conteúdo.

## Ao avaliar um vídeo que o usuário mandou

Ele às vezes manda um vídeo pronto, editado fora do programa, para virar régua de
estilo. Meça antes de opinar: número de cortes, duração média do plano, cadência da
legenda, quantas transições especiais, duração do selo final. São esses números que
viram parâmetro em `config.py`.
