@echo off
rem Windows Sandbox logon command: build the stand-in nvidia-smi, then open Memex Setup.
rem Windows looks in System32 before PATH, and Sandbox may carry the host's real (but
rem driverless) nvidia-smi there. The current folder is searched before System32, so the
rem setup is started from the stub's folder; PATH covers the case where System32 has none.
set STUB=C:\stub
mkdir "%STUB%" 2>nul
"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /out:"%STUB%\nvidia-smi.exe" "%~dp0nvidia-smi-stub.cs"
set NoDefaultCurrentDirectoryInExePath=
set "PATH=%STUB%;%PATH%"
start "" /D "%STUB%" "C:\memex-dist\MemexSetup.exe"
