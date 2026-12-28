---
name: zapret-windows-service
description: Update zapret Windows service when YouTube video stalls.
---

# zapret on Windows (service install / update)

**When:** YouTube opens but video spinner hangs, or zapret needs updating/repair.

**Diagnose:** service `zapret` RUNNING + `winws.exe`/`winws2.exe` alive is NOT enough. Test video CDN: `curl --max-time 8 https://redirector.googlevideo.com/generate_204` and in a real browser open a watch page and read `document.querySelector('video').readyState` / `.currentTime` and `performance.getEntriesByType('resource')` for `/googlevideo/` entries with `responseStatus===0`. Site 200 + video stuck = strategy no longer beats googlevideo blocking.

**Update flow (Flowseal/zapret-discord-youtube):** GitHub API `releases/latest`; 2.0.0 (zapret2, `winws2.exe`, lua profiles) adds `YouTube WS` mode — set `utils/youtube_ws.enabled` to `mode=ws-disorder` (default when file missing), key for video.

**Pitfalls (cost hours):**
- `service.bat` is an interactive menu; feeding `echo 1 | service.bat admin` or `< input.txt` does NOT work (stdin already consumed or EOF -> infinite menu loop, log grows MB/s, process is elevated -> taskkill needs UAC). Do not pipe into it.
- Non-interactive install: copy `service.bat` to `service_auto.bat`, replace `set /p "menu_choice=..."` with `set "menu_choice=1"` (Reinstall) and `set /p "choice=Select option..."` with `set "choice=N"` (1-based index of the sorted strategy .bat: general, ALT2..ALT14, EXP, FAKE..., SIMPLE..., general.bat — ALT11 is #11), and replace the `pause`/`goto menu` after service creation with `exit /b`. Run elevated; delete the copy afterwards (any extra .bat shows up in the strategy list).
- Bat files written from Python: use `newline=""` and `\r\n`, or LF only — `\r\n` in text mode becomes `\r\r\n` and breaks cmd parsing. `for /f` in service.bat skips empty lines — mirror that when parsing a strategy .bat yourself.
- UAC from this shell: `powershell -NoProfile -Command "Start-Process <bat|ps1> -Verb RunAs -Wait"` (user clicks prompt). Elevated child processes cannot be killed from the non-admin shell; include the kill inside the elevated script.
- `curl` (schannel) can fail TLS to googlevideo even when Chromium plays fine — trust the browser test, not curl, for final verification.
- `curl` on MSYS needs `MSYS_NO_PATHCONV=1` and native `C:/...` paths for cmd.exe.

**Verify:** `sc query zapret` RUNNING, `winws2.exe` running, `reg query HKLM\SYSTEM\CurrentControlSet\Services\zapret /v ImagePath` points at new folder, browser video `readyState 4` + googlevideo 200s. Ask user to close browser tabs left open from testing.
