@echo off
python -m venv venv
call venv\Scripts\activate
pip install flask flask_sqlalchemy flask_login
python app.py
pause
