@echo off
REM ─────────────────────────────────────────
REM  Memex — launcher
REM  Runs Memex from this folder with uv, which builds .venv from uv.lock on
REM  first use. Works from any clone path; no conda needed.
REM ─────────────────────────────────────────

cd /d "%~dp0"

where uv >nul 2>nul
if errorlevel 1 (
    echo uv is not installed. Install it from https://docs.astral.sh/uv/
    echo   then run this script again.
    pause
    exit /b 1
)

uv run --frozen python main.py

pause
