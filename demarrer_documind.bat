@echo off
rem Lance DocuMind AI : base de donnees + n8n (Docker), API (port 8000) et interface (port 8501).
title DocuMind AI - demarrage
cd /d "%~dp0"

echo [1/3] Base de donnees et n8n (Docker)...
docker compose up -d
if errorlevel 1 (
  echo.
  echo Docker ne repond pas : ouvrez Docker Desktop, attendez "Engine running", puis relancez ce fichier.
  pause
  exit /b 1
)

echo [2/3] API...
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul
if errorlevel 1 (
  start "DocuMind API" cmd /k "cd /d "%~dp0backend" && "%~dp0.venv\Scripts\python.exe" -m uvicorn app.main:app --reload --host 0.0.0.0"
) else (
  echo      deja lancee.
)

echo [3/3] Interface...
netstat -ano | findstr /r /c:":8501 .*LISTENING" >nul
if errorlevel 1 (
  timeout /t 6 /nobreak >nul
  start "DocuMind Interface" cmd /k "cd /d "%~dp0" && "%~dp0.venv\Scripts\python.exe" -m streamlit run frontend\app.py"
) else (
  echo      deja lancee.
)

echo.
echo DocuMind AI : http://localhost:8501
timeout /t 5 >nul
