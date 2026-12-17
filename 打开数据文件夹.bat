@echo off
cd /d "%~dp0"
if not exist "data" mkdir "data"
start "" explorer "%~dp0data"
