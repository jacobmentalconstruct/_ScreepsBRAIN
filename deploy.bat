@echo off
setlocal

rem ── deploy.bat — copy Screeps game scripts to the game directory ────────────
rem
rem Usage: deploy.bat [game-directory]
rem
rem If no argument is given, the script uses SCREEPS_GAME_DIR (environment variable)
rem or falls back to the standard Screeps scripts directory for the current user.

set "GAME_DIR=%~1"

if "%GAME_DIR%"=="" set "GAME_DIR=%SCREEPS_GAME_DIR%"

if "%GAME_DIR%"=="" (
    set "GAME_DIR=%LOCALAPPDATA%\Screeps\scripts\screeps.com\default"
)

if not exist "%GAME_DIR%" (
    echo ERROR: Game directory does not exist: %GAME_DIR%
    echo Set SCREEPS_GAME_DIR or pass the path as the first argument.
    exit /b 1
)

echo Deploying _ScreepsBRAIN to: %GAME_DIR%
echo.

rem Copy all JS game scripts
for %%F in ("%~dp0*.js") do (
    copy /Y "%%F" "%GAME_DIR%\%%~nxF" >nul
    echo   %%~nxF
)

rem Copy test helpers (optional, harmless if present)
if not exist "%GAME_DIR%\test" mkdir "%GAME_DIR%\test"
copy /Y "%~dp0test\shim.js"       "%GAME_DIR%\test\shim.js"       >nul
copy /Y "%~dp0test\acceptance.js" "%GAME_DIR%\test\acceptance.js" >nul

echo.
echo Done.
endlocal
