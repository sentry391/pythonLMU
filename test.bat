@echo off
cd /d "%~dp0"

REM Tests with Python 3.12
py -3.12 -m pytest tests\test_integration.py -m integration -q
py -3.12 -m pytest tests\test_integration.py --runslow -q
py -3.12 -m pytest tests/ --cov=src --cov-report=term --cov-report=html