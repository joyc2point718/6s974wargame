@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    py -m warehouse visualize --runs examples/runs.csv --open
) else (
    python -m warehouse visualize --runs examples/runs.csv --open
)
if errorlevel 1 pause
