@echo off
chcp 65001 >nul
title MildManager
cd /d "%~dp0"

if not exist ".env" (
    echo [ERRO] Arquivo .env nao encontrado.
    echo Copie .env.example para .env e preencha o DISCORD_TOKEN.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Criando ambiente virtual...
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if errorlevel 1 (
        echo [ERRO] Nao foi possivel criar o ambiente virtual. Instale o Python 3.11 ou superior.
        pause
        exit /b 1
    )
    echo Instalando dependencias...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERRO] Falha ao instalar as dependencias.
        pause
        exit /b 1
    )
)

echo Iniciando MildManager... Pressione Ctrl+C para parar.
:loop
".venv\Scripts\python.exe" -u bot.py
if errorlevel 1 (
    echo.
    echo O bot parou com erro. Reiniciando em 10 segundos...
    timeout /t 10 /nobreak >nul
    goto loop
)
pause
