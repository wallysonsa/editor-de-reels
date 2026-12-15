---
description: Publica um instalador novo (só quando entra biblioteca nova)
---

O caminho raro: a mudança precisa de algo que o `.exe` antigo não tem dentro — uma
biblioteca Python nova, outro ffmpeg, outro modelo de transcrição.

Antes de tudo, confirme comigo que é mesmo o caso. Se a mudança roda com o que já está
embutido, é `/nova-versao`.

Passos:

1. Acrescente a dependência em `requisitos.txt` **e** em `hiddenimports`, dentro de
   `empacotar/EditorDeReels.spec`. O PyInstaller não analisa o código do editor, então
   o que ele importa precisa estar listado lá — esquecer isso quebra só no `.exe`, nunca
   rodando do código.
2. Suba `"versao"` em `empacotar/runtime.json`.
3. Em `editor_reels/versao.py`, marque `RUNTIME_MINIMO` com essa mesma versão, e suba
   `CODIGO` também.
4. Suba `CODIGO` e as `notas` em `empacotar/versao.json`.
5. Commit e push.

O instalador em si (`empacotar/gerar.ps1`) só roda no Windows do usuário — eu não gero
daqui. Lembre a ele o comando e que quem estiver com o instalador antigo **não** recebe
esse código: o programa compara `RUNTIME_MINIMO` e avisa que precisa de um instalador
mais novo, em vez de quebrar na mão da pessoa.
