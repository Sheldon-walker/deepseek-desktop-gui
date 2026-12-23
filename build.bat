@echo off
REM ============================================================
REM  Build DeepSeekDesktop single-file exe
REM  Requires: python (with tkinter, e.g. Anaconda) + pyinstaller
REM  If the Anaconda path below differs on this machine, change LIB.
REM ============================================================

set LIB=D:\ProgramData\anaconda3\Library\bin

REM Build from the spec file. The spec trims Viser frontend sources/caches.
call .venv\Scripts\python.exe -m PyInstaller --noconfirm --clean DeepSeekDesktop.spec

echo.
echo Done: dist\DeepSeekDesktop.exe
