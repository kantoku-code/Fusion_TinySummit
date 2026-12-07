@echo off
setlocal
chcp 65001 >nul

rem Keep this script in the installer folder next to the TinySummit folder.
for %%I in ("%~dp0..\TinySummit") do set "SOURCE=%%~fI"
set "DESTINATION=%APPDATA%\Autodesk\Autodesk Fusion 360\API\AddIns\TinySummit"

if not exist "%SOURCE%\TinySummit.manifest" (
    echo ERROR: TinySummit folder was not found next to the installer folder.
    echo Expected: "%SOURCE%"
    pause
    exit /b 1
)

echo TinySummit will be copied to:
echo "%DESTINATION%"
echo.
choice /C YN /M "Copy TinySummit to the Fusion add-ins folder?"
if errorlevel 2 (
    echo Installation cancelled.
    pause
    exit /b 0
)

robocopy "%SOURCE%" "%DESTINATION%" /E /R:2 /W:1
if errorlevel 8 (
    echo.
    echo ERROR: TinySummit installation failed. See the copy errors above.
    pause
    exit /b 1
)

echo.
echo TinySummit installation completed. Restart Fusion if it is running.
explorer.exe "%DESTINATION%"
pause
exit /b 0
