@echo off
chcp 65001 >nul
cd /d D:\code\tg_chat_export_tool
if not exist logs mkdir logs
set PYTHONUTF8=1
echo Running Telegram interactive export...
echo Log: logs\run_export.log
powershell -NoProfile -ExecutionPolicy Bypass -Command ".\.venv\Scripts\python.exe -u sync_tg.py 2>&1 | Tee-Object -FilePath 'logs\run_export.log'"
pause
