---
description: Acrescenta um estilo de vídeo novo (tutorial, depoimento, oferta...)
---

Acrescentar um acabamento novo a `config.TIPOS`. Pendentes que o usuário já pediu:
**tutorial**, **depoimento**, **oferta**.

Antes de escrever código, me pergunte o que caracteriza o estilo — e traduza a resposta
em parâmetros, não em roteiro fixo:

- cadência: pausa cortada (`gap_cut`), plano mínimo antes de trocar zoom, duração do apoio
- acabamento: grade de cor, cartela ou pílula, som ligado ou não, vinheta
- legenda: tamanho, posição, quantas palavras por bloco — ou nenhuma
- o que o Claude decide no plano, e o que é regra local

Depois:

1. Entrada nova em `config.TIPOS` (herde de `EVENTO` com `**EVENTO` quando o acabamento
   for de documentário, como faz `MUDO`).
2. Botão na `ui.py` e o caso em `estilo.py`.
3. Se o plano criativo mudar de forma, ajuste `planner.system_prompt` e a validação —
   e garanta que `plan_offline` também sabe montar esse estilo, porque o usuário
   trabalha sem o Claude quando quer.
4. Uma linha em `LEIA-ME.md`, na lista de estilos.

Cheque contra as duas réguas do `CLAUDE.md`: o estilo torna um vídeo diferente do
anterior? E nada de um cliente específico entrou no código?

Termine com `/nova-versao` (segundo dígito: é recurso novo).
