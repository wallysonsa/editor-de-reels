@echo off
rem Abre o instalador do Editor de Reels. Dois cliques aqui e so esperar.
rem O PowerShell nao roda um .ps1 com dois cliques; este arquivo existe para isso.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1"
