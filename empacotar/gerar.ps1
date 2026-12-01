# Gera o instalador do Editor de Reels, do zero.
#
# Rode da raiz do projeto:
#     powershell -ExecutionPolicy Bypass -File empacotar\gerar.ps1
#
# Etapas:
#   1. confere/baixa o que vai embutido (ffmpeg, Chromium, modelos do Whisper)
#   2. monta a pasta do programa com o PyInstaller
#   3. fecha tudo num instalador, se o Inno Setup estiver na máquina
#
# O que já estiver baixado é reaproveitado: rodar de novo é rápido.

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $raiz
$vendor = Join-Path $raiz "empacotar\vendor"

function Passo($texto) { Write-Host "`n=== $texto ===" -ForegroundColor Cyan }

# ------------------------------------------------------------------ 1. o que vai embutido
Passo "Conferindo o que vai embutido"

if (-not (Test-Path "$vendor\ffmpeg\ffmpeg.exe")) {
    Write-Host "Falta o ffmpeg em $vendor\ffmpeg\."
    Write-Host "Copie ffmpeg.exe e ffprobe.exe de uma build do gyan.dev para lá e rode de novo."
    exit 1
}
if (-not (Get-ChildItem "$vendor\chromium" -Recurse -Filter "chrome.exe" -ErrorAction SilentlyContinue)) {
    Write-Host "Baixando o Chromium do Playwright..."
    python -m playwright install chromium
    $origem = Get-ChildItem "$env:LOCALAPPDATA\ms-playwright" -Directory |
              Where-Object { $_.Name -like "chromium-*" } |
              Sort-Object Name -Descending | Select-Object -First 1
    if (-not $origem) { Write-Host "Nao achei o Chromium baixado."; exit 1 }
    New-Item -ItemType Directory -Force "$vendor\chromium" | Out-Null
    Copy-Item "$($origem.FullName)\*" "$vendor\chromium" -Recurse -Force
}
if (-not (Test-Path "$vendor\modelos\medium\model.bin")) {
    Write-Host "Baixando os modelos do Whisper (~2 GB, uma vez so)..."
    python empacotar\baixar_modelos.py
}

$tamanho = [math]::Round((Get-ChildItem $vendor -Recurse -File |
            Measure-Object -Property Length -Sum).Sum / 1GB, 2)
Write-Host "Embutido: $tamanho GB"

# ------------------------------------------------------------------ 2. a pasta do programa
Passo "Montando o programa (PyInstaller)"
python -m pip install --quiet --upgrade pyinstaller
python -m PyInstaller --noconfirm --clean `
    --distpath empacotar\dist --workpath empacotar\build `
    empacotar\EditorDeReels.spec
if ($LASTEXITCODE -ne 0) { Write-Host "O PyInstaller falhou. Veja o log acima."; exit 1 }

$exe = "empacotar\dist\EditorDeReels\EditorDeReels.exe"
if (-not (Test-Path $exe)) { Write-Host "Nao gerou $exe."; exit 1 }

Passo "Testando a pasta gerada"
# o autoteste roda cada peca de verdade: ffmpeg, Whisper, Chromium, fonte, conta.
# E aqui que se descobre se faltou alguma DLL no pacote, antes de mandar para alguem.
& "empacotar\dist\EditorDeReels\editar-cli.exe" --autoteste
if ($LASTEXITCODE -ne 0) { Write-Host "O autoteste falhou: nao mande este pacote."; exit 1 }

Passo "Testando a camada de atualizacao"
python empacotar\testar_atualizacao.py
if ($LASTEXITCODE -ne 0) { Write-Host "A atualizacao nao funciona neste pacote."; exit 1 }

# ------------------------------------------------------------------ 3. o instalador
Passo "Fechando o instalador"
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
          "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1

if ($iscc) {
    & $iscc "empacotar\instalador.iss"
    if ($LASTEXITCODE -eq 0) {
        Get-ChildItem "empacotar\saida\*.exe" | ForEach-Object {
            Write-Host ("Instalador: {0} ({1} MB)" -f $_.FullName,
                        [math]::Round($_.Length / 1MB)) -ForegroundColor Green
        }
    }
} else {
    Write-Host "Inno Setup nao encontrado — o programa esta pronto, sem instalador." -ForegroundColor Yellow
    Write-Host "Instale com  winget install --id JRSoftware.InnoSetup  e rode este script de novo,"
    Write-Host "ou mande a pasta empacotar\dist\EditorDeReels inteira (zipada) para quem vai usar."
}
