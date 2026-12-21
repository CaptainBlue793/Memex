# Clean-machine test in Windows Sandbox

Windows Sandbox is a throwaway Windows with no Ollama, no uv cache, no models and no
NVIDIA driver, which makes it the closest thing to a stranger's PC. Closing it deletes
everything.

**One-time setup:** *Turn Windows features on or off* → tick **Windows Sandbox** → reboot
(Windows 10/11 Pro or Enterprise, with virtualization on in the BIOS).

## Run it

```bat
set UV_PROJECT_ENVIRONMENT=installer/build/venv
uv run --only-group release python -m installer.build --dev
python -m installer.sandbox.make_wsb
start installer\build\memex-test.wsb
```

At logon, `start.cmd` builds a stand-in `nvidia-smi.exe` (an 8 GB RTX 4060, driver 581.57)
and opens Memex Setup from `C:\memex-dist`. Sandbox has no NVIDIA driver, so the stand-in
only gets the installer past its hardware check. The installed Memex itself needs a real GPU
and isn't expected to answer questions in here.

## What to check

1. **System check:** GPU *NVIDIA GeForce RTX 4060*, 8 GB, and the qwen3:4b tier recommended.
   RAM may show a warning (the sandbox has 8 GB); that's allowed.
2. **Ollama is missing**, so setup downloads and installs it **without any Ollama window
   needing a click**. This proves the silent switches
   `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-`.
3. Python and libraries, qwen3:4b, bge-m3 and the reranker all finish; *Finish* creates the
   Start-menu entry.
4. **Uninstall** from *Settings → Apps → Installed apps → Memex*: the app folder and the
   entry are gone, and a minute later `%TEMP%` holds no `memex-uninstall-*.exe`.

Note the total time: it's the cold-cache install time a new user sees.
