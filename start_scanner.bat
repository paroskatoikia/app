@echo off
cd /d "C:\Users\Dell\PycharmProjects\DjangoProject1\business_manager"
start "" /min cmd.exe /c ""C:\Users\Dell\PycharmProjects\DjangoProject1\.venv\Scripts\python.exe" scanner_helper.py >> "%LOCALAPPDATA%\paros-scanner.log" 2>&1"
exit