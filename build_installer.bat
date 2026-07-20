@echo off
REM ============================================================
REM  GOAT Gearsmith -- build_installer.bat
REM  Packages the app with PyInstaller, then compiles the
REM  password-protected installer with Inno Setup.
REM
REM  Run this from the DJsplit folder:
REM      build_installer.bat
REM  (it activates venv\ itself if one exists next to this script,
REM   and installs PyInstaller automatically if it's missing)
REM
REM  Requires:
REM    - Inno Setup 6  (free: https://jrsoftware.org/isdl.php)
REM      -> installed to the default location, or edit ISCC_PATH below
REM ============================================================

set ISCC_PATH="C:\Program Files (x86)\Inno Setup 6\ISCC.exe"

if exist venv\Scripts\activate.bat (
    echo Activating venv...
    call venv\Scripts\activate.bat
) else (
    echo No venv\ folder found next to this script -- using whatever
    echo Python is currently on PATH. If that's not what you expect,
    echo activate your venv yourself first, then re-run this script.
)

where pyinstaller >nul 2>nul
if errorlevel 1 (
    echo.
    echo PyInstaller not found -- installing it now...
    pip install pyinstaller
    if errorlevel 1 (
        echo.
        echo *** pip install pyinstaller failed. See errors above. ***
        pause
        exit /b 1
    )
)

echo.
echo === Step 1/2: Building the app with PyInstaller ===
echo.

pyinstaller --noconfirm --onedir --windowed ^
  --name "GOATGearsmith" ^
  --hidden-import dj_segmenter ^
  --hidden-import music_organizer ^
  --add-data "mixxx-analyzer;mixxx-analyzer" ^
  djsplit_gui.py

if errorlevel 1 (
    echo.
    echo *** PyInstaller build failed. See the errors above. ***
    echo *** Paste them back for a fix -- don't guess at this blind. ***
    pause
    exit /b 1
)

echo.
echo === Step 2/2: Compiling the installer with Inno Setup ===
echo.

if not exist %ISCC_PATH% (
    echo *** Inno Setup not found at %ISCC_PATH% ***
    echo *** Install it from https://jrsoftware.org/isdl.php ***
    echo *** or edit ISCC_PATH at the top of this .bat to match your install. ***
    pause
    exit /b 1
)

%ISCC_PATH% installer.iss

if errorlevel 1 (
    echo.
    echo *** Inno Setup compile failed. See the errors above. ***
    pause
    exit /b 1
)

echo.
echo === Done ===
echo Installer is in the "installer_output" folder.
echo Install password: DJOctaVon
echo.
pause