@echo off
chcp 65001 >nul
cd /d D:\code\tg_chat_export_tool
set PYTHONUTF8=1
.\.venv\Scripts\python.exe list_chats.py
pause
