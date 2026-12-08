# Instala o Editor de Reels nesta maquina, baixando tudo que ele precisa.
#
# Nao precisa de senha de administrador: instala na pasta do usuario.
# Pode rodar de novo quando quiser: o que ja estiver baixado e reaproveitado.
#
#     powershell -ExecutionPolicy Bypass -File instalar.ps1
#
# O que ele deixa pronto, em ~2 GB de download:
#   Python 3.12, as bibliotecas do editor, ffmpeg, Chromium e o modelo de
#   transcricao. Depois disso o programa roda sem internet, menos o plano com IA.

param(
    [string]$Destino = "$env:LOCALAPPDATA\Programs\Editor de Reels",
    [switch]$SemAtalho,
    [switch]$SemPausa          # para rodar sem ninguem olhando (teste, script)
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"      # sem a barra do IWR: ela e lenta
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$REPO = "https://codeload.github.com/wallysonsa/editor-de-reels/zip/refs/heads/main"
$FFMPEG = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path

function Passo($n, $texto) {
    Write-Host ""
    Write-Host "[$n/7] $texto" -ForegroundColor Cyan
}
function Aviso($texto) { Write-Host "      $texto" -ForegroundColor Yellow }
function Feito($texto) { Write-Host "      $texto" -ForegroundColor Green }
function Parar($texto) {
    Write-Host ""
    Write-Host "Nao deu para continuar: $texto" -ForegroundColor Red
    Write-Host ""
    if (-not $SemPausa) { Read-Host "Aperte Enter para fechar" }
    exit 1
}

function Baixar($url, $arquivo) {
    # WebClient em vez de Invoke-WebRequest: muito mais rapido em arquivo grande
    (New-Object Net.WebClient).DownloadFile($url, $arquivo)
}

Write-Host ""
Write-Host "  Editor de Reels - instalacao" -ForegroundColor White
Write-Host "  Vai para: $Destino"
Write-Host "  Baixa cerca de 2 GB. Pode demorar; da para deixar rodando."

# ------------------------------------------------------------------ 1. Python
Passo 1 "Procurando o Python 3.12"

function Achar-Python {
    $tentativas = @()
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) { $tentativas += ,@($py.Source, @("-3.12")) }
    foreach ($nome in @("python3.12", "python")) {
        $c = Get-Command $nome -ErrorAction SilentlyContinue
        if ($c) { $tentativas += ,@($c.Source, @()) }
    }
    foreach ($t in $tentativas) {
        $exe = $t[0]; $extra = $t[1]
        try {
            # sem aspas dentro do codigo: o PowerShell 5.1 as come ao chamar um .exe
            $codigo = 'import sys; print(sys.version_info[0], sys.version_info[1])'
            $v = & $exe @extra -c $codigo 2>$null
        } catch { continue }
        if ($LASTEXITCODE -ne 0 -or -not $v) { continue }
        $p = $v.Trim().Split(" ")
        if ([int]$p[0] -eq 3 -and [int]$p[1] -ge 10 -and [int]$p[1] -le 12) {
            return ,@($exe, $extra, ($p -join "."))
        }
    }
    return $null
}

$python = Achar-Python
if (-not $python) {
    Aviso "Nao achei. Instalando o Python 3.12 pela loja do Windows (winget)..."
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Parar ("este computador nao tem o winget para instalar o Python sozinho.`n" +
               "Instale o Python 3.12 de https://www.python.org/downloads/ " +
               "(marque 'Add python.exe to PATH') e rode este instalador de novo.")
    }
    winget install --id Python.Python.3.12 --source winget --silent --accept-package-agreements --accept-source-agreements
    # o PATH so vale para processos novos: releio o do registro
    $daMaquina = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $doUsuario = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$daMaquina;$doUsuario"
    $python = Achar-Python
    if (-not $python) {
        Parar ("o Python foi instalado mas ainda nao aparece neste terminal.`n" +
               "Feche esta janela, abra de novo e rode o instalador outra vez.")
    }
}
$pyExe = $python[0]; $pyArgs = $python[1]
Feito "Python $($python[2]) em $pyExe"

# ------------------------------------------------------------------ 2. o codigo
Passo 2 "Baixando o programa"

New-Item -ItemType Directory -Force $Destino | Out-Null
$tmp = Join-Path $env:TEMP ("editor-reels-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force $tmp | Out-Null
try {
    $zip = Join-Path $tmp "codigo.zip"
    Baixar $REPO $zip
    Expand-Archive $zip -DestinationPath $tmp -Force
    $raiz = Get-ChildItem $tmp -Directory | Where-Object { Test-Path "$($_.FullName)\EditorReels.py" } |
            Select-Object -First 1
    if (-not $raiz) { Parar "o pacote baixado do GitHub veio sem o programa dentro." }
    # copia por cima: a pasta dados\, a .venv e as atualizacoes ja baixadas ficam
    Copy-Item "$($raiz.FullName)\*" $Destino -Recurse -Force
    Feito "Codigo em $Destino"
} finally {
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

# a memoria de fabrica, se veio junto com este instalador
$semente = Join-Path $aqui "dados"
if ((Test-Path $semente) -and -not (Test-Path "$Destino\dados\exemplos.jsonl")) {
    New-Item -ItemType Directory -Force "$Destino\dados" | Out-Null
    Copy-Item "$semente\*" "$Destino\dados" -Recurse -Force
    Feito "Memoria de fabrica copiada"
}

# ------------------------------------------------------------------ 3. bibliotecas
Passo 3 "Montando o ambiente e instalando as bibliotecas"

$venv = Join-Path $Destino ".venv"
$vpy = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $vpy)) {
    & $pyExe @pyArgs -m venv $venv
    if (-not (Test-Path $vpy)) { Parar "nao consegui criar o ambiente em $venv." }
}
& $vpy -m pip install --quiet --upgrade pip
& $vpy -m pip install --quiet -r (Join-Path $Destino "requisitos.txt")
if ($LASTEXITCODE -ne 0) { Parar "a instalacao das bibliotecas falhou. Veja as linhas acima." }
Feito "Bibliotecas prontas"

# ------------------------------------------------------------------ 4. ffmpeg
Passo 4 "Baixando o ffmpeg"

$vendor = Join-Path $Destino "empacotar\vendor"
$dirFF = Join-Path $vendor "ffmpeg"
if (Test-Path "$dirFF\ffmpeg.exe") {
    Feito "Ja estava aqui"
} else {
    $tmp = Join-Path $env:TEMP ("ffmpeg-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Force $tmp | Out-Null
    try {
        $zip = Join-Path $tmp "ffmpeg.zip"
        Baixar $FFMPEG $zip
        Expand-Archive $zip -DestinationPath $tmp -Force
        New-Item -ItemType Directory -Force $dirFF | Out-Null
        foreach ($nome in @("ffmpeg.exe", "ffprobe.exe")) {
            $achado = Get-ChildItem $tmp -Recurse -Filter $nome | Select-Object -First 1
            if (-not $achado) { Parar "o pacote do ffmpeg veio sem o $nome." }
            Copy-Item $achado.FullName $dirFF -Force
        }
        Feito "ffmpeg e ffprobe prontos"
    } finally {
        Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

# ------------------------------------------------------------------ 5. Chromium
Passo 5 "Baixando o Chromium (ele desenha os cards e as legendas)"

$dirCr = Join-Path $vendor "chromium"
if (Get-ChildItem $dirCr -Recurse -Filter "chrome.exe" -ErrorAction SilentlyContinue) {
    Feito "Ja estava aqui"
} else {
    & $vpy -m playwright install chromium
    if ($LASTEXITCODE -ne 0) { Parar "o download do Chromium falhou." }
    $origem = Get-ChildItem "$env:LOCALAPPDATA\ms-playwright" -Directory -ErrorAction SilentlyContinue |
              Where-Object { $_.Name -like "chromium-*" } |
              Sort-Object Name -Descending | Select-Object -First 1
    if (-not $origem) { Parar "o Chromium foi baixado mas nao achei a pasta dele." }
    # copiado para dentro do programa: assim o editor acha sozinho, sem depender
    # de onde o playwright guardou
    New-Item -ItemType Directory -Force $dirCr | Out-Null
    Copy-Item "$($origem.FullName)\*" $dirCr -Recurse -Force
    Feito "Chromium pronto"
}

# ------------------------------------------------------------------ 6. modelo de transcricao
Passo 6 "Baixando o modelo de transcricao (~1,5 GB, a parte demorada)"

if (Test-Path "$vendor\modelos\medium\model.bin") {
    Feito "Ja estava aqui"
} else {
    & $vpy (Join-Path $Destino "empacotar\baixar_modelos.py")
    if ($LASTEXITCODE -ne 0) { Parar "o download do modelo falhou." }
    Feito "Modelo pronto"
}

# ------------------------------------------------------------------ 7. atalho e conferencia
Passo 7 "Criando o atalho e conferindo a instalacao"

if (-not $SemAtalho) {
    $pyw = Join-Path $venv "Scripts\pythonw.exe"
    $sh = New-Object -ComObject WScript.Shell
    foreach ($pasta in @([Environment]::GetFolderPath("Desktop"),
                         (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"))) {
        $lnk = $sh.CreateShortcut((Join-Path $pasta "Editor de Reels.lnk"))
        $lnk.TargetPath = $pyw
        $lnk.Arguments = "EditorReels.py"
        $lnk.WorkingDirectory = $Destino
        $lnk.Description = "Editor de Reels"
        $lnk.Save()
    }
    Feito "Atalho na area de trabalho e no menu Iniciar"
}

& $vpy (Join-Path $Destino "editar_cli.py") --autoteste
$testeOk = ($LASTEXITCODE -eq 0)

Write-Host ""
if ($testeOk) {
    Write-Host "  Pronto. O Editor de Reels esta instalado." -ForegroundColor Green
} else {
    Write-Host "  Instalado, mas o autoteste reclamou de alguma peca (veja acima)." -ForegroundColor Yellow
    Write-Host "  Rodar este instalador de novo costuma resolver: ele refaz so o que falta."
}
Write-Host ""
Write-Host "  Abra pelo atalho 'Editor de Reels'."
Write-Host "  Na primeira vez: engrenagem (canto de cima, a direita) -> Minha conta..."
Write-Host "  e ligue a SUA conta do Claude, ou deixe offline."
Write-Host ""
if (-not $SemPausa) { Read-Host "Aperte Enter para fechar" }
