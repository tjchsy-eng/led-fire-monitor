@echo off
cd /d %~dp0
pip install -r requirements.txt
python -m fire_led web
pause
