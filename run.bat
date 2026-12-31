@echo off
rem Martek PRF Studio v1.5.2 - run from source without building an .exe
cd /d "%~dp0"
if not exist .venv ( python -m venv .venv & call .venv\Scripts\activate.bat & python -m pip install -r requirements.txt ) else ( call .venv\Scripts\activate.bat )
python run_prfstudio.py %*
