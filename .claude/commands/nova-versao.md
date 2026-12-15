---
description: Publica uma versão nova do código (o caminho de 95% das mudanças)
---

Publicar a mudança que acabamos de fazer como versão nova do **código** — a camada de
360 KB que chega por "Checar atualizações", sem reinstalar nada.

Use este caminho quando a mudança **não** precisa de biblioteca nova. Se precisar, pare
e use `/novo-runtime`.

Passos:

1. Leia `editor_reels/versao.py` e decida o número novo a partir de `CODIGO`
   (terceiro dígito para correção e ajuste; segundo para recurso novo, como um estilo).
2. Suba `CODIGO` em `editor_reels/versao.py`.
3. Suba a **mesma** versão em `empacotar/versao.json` e escreva a linha de `notas`:
   é o texto que a pessoa lê na janela da atualização. Uma frase, do ponto de vista de
   quem usa o programa — o que mudou para ela, não o que mudou no código.
4. Confira que `RUNTIME_MINIMO` continua certo (só muda com biblioteca nova).
5. Commit em português, no imperativo, com a versão entre parênteses no fim, e push
   para o branch de desenvolvimento.

No fim, diga ao usuário qual é a versão, o que está na nota e que a atualização só chega
às pessoas quando o `versao.json` do `main` mudar.
