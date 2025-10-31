# Script para iniciar o backend do Finchat
$ErrorActionPreference = "Stop"

Write-Host "Iniciando servidor Finchat..." -ForegroundColor Cyan

# Garantir que estamos no diretório correto
Set-Location $PSScriptRoot

# Verificar se node_modules existe
if (-not (Test-Path "node_modules")) {
    Write-Host "Instalando dependências..." -ForegroundColor Yellow
    npm install
}

# Iniciar o servidor
Write-Host "Iniciando servidor..." -ForegroundColor Green
node server.js
