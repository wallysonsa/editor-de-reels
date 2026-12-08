; Instalador do Editor de Reels (Inno Setup 6).
;
; Gera um único EditorDeReels-Setup-<versao>.exe com tudo dentro: Python, bibliotecas,
; ffmpeg, Chromium e os modelos do Whisper. Quem recebe dá dois cliques e usa — não
; precisa instalar Python, nem ffmpeg, nem Chrome.
;
; Instala em %LOCALAPPDATA%\Programs (PrivilegesRequired=lowest), então não pede senha de
; administrador e a pasta fica gravável. Os dados de quem usa ficam em
; %LOCALAPPDATA%\EditorDeReels e NÃO são apagados na desinstalação.
;
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" empacotar\instalador.iss

#define Nome "Editor de Reels"
#define Versao "1.0.0"
#define Exe "EditorDeReels.exe"

[Setup]
AppId={{8E2C5A41-7D3B-4C19-9F6E-11A2B3C4D5E6}
AppName={#Nome}
AppVersion={#Versao}
AppVerName={#Nome} {#Versao}
DefaultDirName={localappdata}\Programs\Editor de Reels
DefaultGroupName={#Nome}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=.\saida
OutputBaseFilename=EditorDeReels-Setup-{#Versao}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#Nome} {#Versao}
; o EULA aparece como passo do assistente; os avisos de terceiros vao instalados
LicenseFile=..\EULA.txt
AppPublisher=[NOME OU RAZAO SOCIAL]
AppCopyright=Copyright (c) 2026 [NOME OU RAZAO SOCIAL]
; o pacote é grande: avisa o espaço necessário antes de começar
DirExistsWarning=no

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "dist\EditorDeReels\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; licenca e avisos ficam legiveis na pasta do programa, nao so no assistente
Source: "..\EULA.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENCA.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\AVISOS-DE-TERCEIROS.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#Nome}"; Filename: "{app}\{#Exe}"
Name: "{group}\Diagnóstico do {#Nome}"; Filename: "{app}\editar-cli.exe"; Parameters: "--diagnostico"
Name: "{group}\Testar a instalação"; Filename: "{app}\editar-cli.exe"; Parameters: "--autoteste"
Name: "{autodesktop}\{#Nome}"; Filename: "{app}\{#Exe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Exe}"; Description: "Abrir o {#Nome} agora"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
