@echo off

REM 1) Go to project directory
cd /d "C:\Users\StarBlue\OneDrive\Desktop\Software Development\Memex"

REM 2) Activate conda env
call "C:\Users\StarBlue\anaconda3\Scripts\activate.bat" starGPU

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

REM Option A: open project folder
start "" "C:\Users\StarBlue\OneDrive\Desktop\Software Development\Memex"

REM Option B (alternative): just open CMD here
REM cmd

:end
pause
