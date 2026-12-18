@echo off
title Apagar Servidores TCS (Orquestador y Frontend)
echo ========================================================
echo   Deteniendo procesos en puertos 8002 (Backend), 5175 (Frontend) y 4175 (Vista previa)...
echo ========================================================

powershell -Command "Get-NetTCPConnection -State Listen -LocalPort 8002, 5175, 4175 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -gt 0 } | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }"

echo.
echo ========================================================
echo   Servidores apagados exitosamente.
echo ========================================================
timeout /t 3
