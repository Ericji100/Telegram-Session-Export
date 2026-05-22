@echo off
chcp 65001 >nul
cd /d D:\code\tg_chat_export_tool
if not exist logs mkdir logs
set PYTHONUTF8=1

echo Importing Telegram Desktop official exports...
echo Log: logs\import_official_export.log
powershell -NoProfile -ExecutionPolicy Bypass -Command ".\.venv\Scripts\python.exe -u import_official_export.py 2>&1 | Tee-Object -FilePath 'logs\import_official_export.log'"
pause
