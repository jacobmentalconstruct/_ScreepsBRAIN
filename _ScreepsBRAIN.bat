@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    .venv\Scripts\python.exe tools\player_gui.py
) else (
    python tools\player_gui.py
)
