@echo off
rem Martek PRF Studio v1.5.2 - build script (run on Windows with Python 3.10+)
setlocal
cd /d "%~dp0"
echo === Martek PRF Studio 1.5.2 build ===
python -m venv .venv || goto :err
call .venv\Scripts\activate.bat || goto :err
python -m pip install --upgrade pip || goto :err
python -m pip install -r requirements.txt || goto :err
python -m PyInstaller --noconfirm --clean --windowed --name "Martek PRF Studio" ^
  --icon installer\prfstudio.ico --add-data "prfstudio\assets;prfstudio\assets" --collect-submodules keyring.backends run_prfstudio.py || goto :err
echo.
echo Done. Your app is in: dist\Martek PRF Studio\Martek PRF Studio.exe
pause
exit /b 0
:err
echo BUILD FAILED
pause
exit /b 1
