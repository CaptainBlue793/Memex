@echo off
REM ─────────────────────────────────────────
REM  Memex — launcher
REM  Resolves its own location and finds conda automatically, so this works
REM  from any clone path. Override the env name with:  set MEMEX_ENV=myenv
REM ─────────────────────────────────────────

REM 1) Go to the project directory (this script's own folder)
cd /d "%~dp0"

REM 2) Pick the conda env (default: starGPU)
if "%MEMEX_ENV%"=="" set "MEMEX_ENV=starGPU"

REM 3) Locate conda's activate.bat — check the usual install roots
set "CONDA_ACTIVATE="
for %%R in (
    "%CONDA_PREFIX%"
    "%USERPROFILE%\anaconda3"
    "%USERPROFILE%\miniconda3"
    "%USERPROFILE%\Anaconda3"
    "%USERPROFILE%\Miniconda3"
    "%LOCALAPPDATA%\anaconda3"
    "%LOCALAPPDATA%\miniconda3"
    "%ProgramData%\anaconda3"
    "%ProgramData%\miniconda3"
) do (
    if not defined CONDA_ACTIVATE if exist "%%~R\Scripts\activate.bat" set "CONDA_ACTIVATE=%%~R\Scripts\activate.bat"
)

if defined CONDA_ACTIVATE (
    echo Activating conda env "%MEMEX_ENV%"...
    call "%CONDA_ACTIVATE%" %MEMEX_ENV%
) else (
    echo Could not find a conda install - using whatever "python" is on PATH.
    echo   Set MEMEX_ENV, or activate your environment before running this script.
)

REM ---- TRY 1: main.py ----
echo Running main.py...
python main.py
IF %ERRORLEVEL% EQU 0 (
    echo main.py ran successfully.
    goto :end
)

REM ---- TRY 2: Streamlit ----
echo main.py failed. Trying Streamlit...
streamlit run ui/app.py
IF %ERRORLEVEL% EQU 0 (
    echo Streamlit started successfully.
    goto :end
)

REM ---- FALLBACK (both failed) ----
echo Both main.py and Streamlit failed.
echo Running default fallback...
start "" "%~dp0"

:end
pause
