@echo off
rem Martek PRF Studio v1.5.2 - builds the app and the Windows installer (run on Windows, Python 3.10+)
setlocal
cd /d "%~dp0"
set VER=1.5.2
echo === Martek PRF Studio %VER%: app + installer ===
python -m venv .venv || goto :err
call .venv\Scripts\activate.bat || goto :err
python -m pip install --upgrade pip || goto :err
python -m pip install -r requirements.txt || goto :err
python -m PyInstaller --noconfirm --clean --windowed --name "Martek PRF Studio" ^
  --icon installer\prfstudio.ico --add-data "prfstudio\assets;prfstudio\assets" --collect-submodules keyring.backends run_prfstudio.py || goto :err

set ISCC=
for %%P in ("%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe") do if exist %%P set ISCC=%%~P
if not defined ISCC (
  echo Inno Setup 6 not found. Trying to install it with winget ...
  winget install --id JRSoftware.InnoSetup -e --silent --accept-package-agreements --accept-source-agreements
  for %%P in ("%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe") do if exist %%P set ISCC=%%~P
)
if not defined ISCC (
  echo Could not find Inno Setup. Install it from https://jrsoftware.org/isdl.php and run this file again.
  goto :err
)
"%ISCC%" /DMyAppVersion=%VER% installer\PRFStudio.iss || goto :err

rem portable zip (no install needed)
powershell -NoProfile -Command "Compress-Archive -Force -Path 'dist\Martek PRF Studio\*' -DestinationPath 'dist-installer\Martek_PRF_Studio_Portable_v%VER%.zip'"
echo.
echo Done:
echo   Installer: dist-installer\Martek_PRF_Studio_Setup_v%VER%.exe
echo   Portable:  dist-installer\Martek_PRF_Studio_Portable_v%VER%.zip
pause
exit /b 0
:err
echo BUILD FAILED
pause
exit /b 1
