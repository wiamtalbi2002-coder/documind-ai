@echo off
title DocuMind AI - comptes de l'equipe
cd /d "%~dp0backend"
"%~dp0.venv\Scripts\python.exe" "%~dp0outils\creer_comptes_equipe.py" > "%~dp0outils\creer_comptes_equipe.log" 2>&1
type "%~dp0outils\creer_comptes_equipe.log"
if exist "%~dp0comptes_documind.txt" start "" notepad "%~dp0comptes_documind.txt"
timeout /t 8 >nul
