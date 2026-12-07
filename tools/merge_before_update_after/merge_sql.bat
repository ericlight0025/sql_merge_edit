@echo off
chcp 65001 >nul
REM 用法: 把根目錄拖到這個 bat 上，或執行 merge_sql.bat D:\path\to\root
if "%~1"=="" (
  set /p ROOT=請輸入要掃描的根目錄: 
) else (
  set ROOT=%~1
)
python "%~dp0merge_sql.py" "%ROOT%"
pause
