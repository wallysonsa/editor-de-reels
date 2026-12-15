# Como atualizar o Editor de Reels depois de distribuído

O programa é dividido em duas camadas, e é isso que faz a atualização ser fácil:

| Camada | O que tem dentro | Tamanho | Com que frequência muda |
|---|---|---|---|
| **Runtime** (o instalador) | Python, bibliotecas, ffmpeg, Chromium, modelo do Whisper | 1,7 GB para baixar, 2,8 GB instalados | Quase nunca — só quando entra biblioteca nova |
| **Código** | os 17 arquivos do editor e os assets (`editor_reels\`) | 360 KB de download | Toda vez que você muda algo |

Quando você mexe no editor, muda só a segunda camada. Então a atualização que chega
em quem usa é um download de 360 KB, não de 1,7 GB.

---

## O caminho normal: mudança de código

É o que acontece em 95% das vezes — você ajustou um card, mudou o ritmo, melhorou o
prompt, corrigiu um bug.

**No seu computador:**

```powershell
cd "$HOME\Documents\editor-de-reels"
```

1. Peça a mudança ao Claude (ou edite à mão) e teste rodando do código, como sempre:
   `python EditorReels.py`.
2. Suba a versão em `editor_reels\versao.py` → `CODIGO = "1.0.1"`.
3. Suba a mesma versão em `empacotar\versao.json` e escreva uma linha em `notas`
   (é o texto que a pessoa vê na janela da atualização).
4. Mande para o GitHub:

```powershell
git add -A; git commit -m "ajuste no card de CTA"; git push
```

**No computador de quem usa:** a pessoa clica em **Checar atualizações**, na lateral do
programa. Ele compara a versão, mostra a sua nota, pergunta se pode baixar, baixa os
360 KB e pergunta se pode reiniciar — se ela aceitar, o programa se fecha e abre de novo
já na versão nova. Um botão, nenhum reinstalar, nenhum passo à mão.

Se um render estiver rodando, o botão fica fora do ar até terminar: atualizar no meio
mataria o trabalho.

O código novo fica em `%LOCALAPPDATA%\EditorDeReels\codigo\1.0.1\`, ao lado da versão
que veio no instalador. Se der problema, apagar essa pasta volta para a anterior —
o programa nunca fica sem código para rodar.

### Quem decide a versão é o `versao.json` do GitHub

O programa lê `empacotar/versao.json` do branch `main`. Enquanto você não mexer nesse
arquivo, ninguém recebe atualização, mesmo que você já tenha dado `push` no código.
Então dá para enviar código e só "liberar" depois, quando tiver testado.

O GitHub serve esse arquivo com cache de cinco minutos. Da 1.0.12 em diante a checagem
passa por cima do cache (carimbo de tempo na URL), então a versão nova aparece assim que
você publica. Em versões anteriores, clicar logo depois do `push` podia responder "você
já está na versão mais nova" — era só esperar um minuto e clicar de novo. E, se o zip
vier atrasado enquanto o manifesto já está novo, o programa recusa a instalação e manda
tentar de novo, em vez de guardar código velho numa pasta com nome de versão nova.

---

## O caminho raro: biblioteca nova

Só quando a mudança precisa de algo que o `.exe` antigo não tem dentro — uma biblioteca
Python nova, uma versão nova do ffmpeg, outro modelo de transcrição.

1. Acrescente a biblioteca em `requisitos.txt` **e** em `hiddenimports`, dentro de
   `empacotar\EditorDeReels.spec` (o código do editor não é analisado pelo PyInstaller,
   então o que ele importa precisa estar listado lá).
2. Suba a versão do runtime em `empacotar\runtime.json` → `"versao": "1.1.0"`.
3. Em `editor_reels\versao.py`, marque que o código novo exige esse runtime:
   `RUNTIME_MINIMO = "1.1.0"`.
4. Gere o instalador novo:

```powershell
powershell -ExecutionPolicy Bypass -File empacotar\gerar.ps1
```

5. Mande o `EditorDeReels-Setup-1.1.0.exe` para quem usa (WhatsApp, Drive, link).

O detalhe que evita o programa quebrar na mão de outra pessoa: quem estiver com o
instalador antigo e clicar em **Checar atualizações** não recebe esse código. O programa compara
`RUNTIME_MINIMO` com o runtime instalado e avisa: *"a versão 1.1.0 precisa de um
instalador mais novo"*. Ela continua usando a versão que funciona até você mandar o
instalador.

---

## O pacote leve: instalar numa máquina nova sem mandar 1,7 GB

O instalador grande leva tudo dentro de si. Existe um caminho mais leve para quando a
pessoa tem internet boa: `empacotar\instalar.ps1`, um script de 10 KB que **baixa** o que
precisa na máquina dela.

Monte o pacote com três arquivos (mais a pasta `dados\` se você quiser semear a memória):

```powershell
Compress-Archive empacotar\instalar.ps1,empacotar\Instalar.cmd,empacotar\LEIA-PRIMEIRO.txt EditorDeReels-Instalador.zip
```

A pessoa extrai, dá dois cliques em `Instalar.cmd` e espera. O script instala o Python
3.12 pelo winget se não houver, baixa o código do GitHub, monta um ambiente próprio,
baixa ffmpeg, Chromium e o modelo de transcrição, cria o atalho e roda o autoteste.
Cerca de 2 GB, sem senha de administrador, tudo em
`%LOCALAPPDATA%\Programs\Editor de Reels`.

Rodar de novo é seguro: ele refaz só o que estiver faltando.

**Por que o código vem do GitHub em `.zip` e não por `git clone`:** sem a pasta `.git`, o
programa não se considera em modo de desenvolvimento, e o botão **Checar atualizações**
funciona normalmente. Num clone, ele se recusa a baixar — para não cobrir código-fonte
com uma camada baixada.

| | Instalador `.exe` | Pacote leve |
|---|---|---|
| O que você manda | 1,7 GB | 10 KB |
| O que ela baixa | nada | ~2 GB |
| Precisa de internet boa na máquina dela | não | sim |
| Precisa de Inno Setup e PyInstaller aqui | sim | não |

---

## Resumo do que você faz em cada caso

| Você mudou… | Sobe versão em | A pessoa… |
|---|---|---|
| código do editor | `versao.py` + `empacotar\versao.json` | clica em **Checar atualizações** (360 KB) |
| biblioteca, ffmpeg, modelo | `runtime.json` + `RUNTIME_MINIMO` | instala o setup novo (1,7 GB) |
| nada (só teste) | nada | não recebe nada |

---

## Gerar o instalador

```powershell
powershell -ExecutionPolicy Bypass -File empacotar\gerar.ps1
```

O script confere o que vai embutido (baixa o que faltar), monta a pasta do programa com
o PyInstaller, roda o autoteste dentro do `.exe` gerado e o teste da camada de
atualização, e só então fecha tudo num instalador. Se um dos dois testes falhar, ele
para e não gera instalador nenhum — é de propósito: pacote quebrado não sai daqui.

O instalador exige o [Inno Setup](https://jrsoftware.org/isdl.php) na máquina:

```powershell
winget install --id JRSoftware.InnoSetup
```

Sem ele o script para na pasta pronta — que também serve: dá para zipar
`empacotar\dist\EditorDeReels` e mandar assim.

O que já foi baixado antes é reaproveitado, então da segunda vez em diante o build leva
poucos minutos.

## Quando algo não funciona na máquina de outra pessoa

Peça o autoteste — ele roda cada peça de verdade e aponta a que falhou:

```powershell
& "$env:LOCALAPPDATA\Programs\Editor de Reels\editar-cli.exe" --autoteste
```

E o diagnóstico, que é mais curto e diz de onde o código está sendo carregado:

```powershell
& "$env:LOCALAPPDATA\Programs\Editor de Reels\editar-cli.exe" --diagnostico
```

Os dois estão no Menu Iniciar, em **Editor de Reels**. É por aí que se descobre se o
problema é instalação, atualização ou conta. O `gerar.ps1` roda o autoteste antes de
fechar o instalador, justamente para um pacote incompleto não sair daqui.

## Conferir qual versão está rodando
O número aparece no título da janela (*Editor de Reels 1.0.15*) e no rodapé das configurações (engrenagem), como `código 1.0.15 · instalador 1.0.0`.

Se o rodapé disser *“1.0.16 baixada, entra ao reabrir”*, a versão nova já está no computador e só falta fechar e abrir o programa — clicar em Checar atualizações de novo não adianta, e desde a 1.0.15 o programa oferece reiniciar em vez de baixar outra vez.
