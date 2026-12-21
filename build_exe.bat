@echo off
rem Builds dist\PhoneDeck.exe: a single file you can double-click (no Python needed to run it).
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller aiohttp pynput psutil || goto :fail
python -m PyInstaller --noconfirm --clean --onefile --windowed --name PhoneDeck --icon icon.ico ^
  --add-data "deck_page.html;." --add-data "icon.ico;." ^
  --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 ^
  "Phone Deck.pyw" || goto :fail
echo.
echo Done: %~dp0dist\PhoneDeck.exe
pause
exit /b 0
:fail
echo.
echo Build failed. See the messages above.
pause
exit /b 1
