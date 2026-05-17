uv run pyinstaller --onefile --noconsole --name WarsimTranslator ^
  --add-binary ".venv\Lib\site-packages\winpty\winpty.dll;winpty" ^
  --add-binary ".venv\Lib\site-packages\winpty\conpty.dll;winpty" ^
  --add-binary ".venv\Lib\site-packages\winpty\winpty-agent.exe;winpty" ^
  --add-binary ".venv\Lib\site-packages\winpty\OpenConsole.exe;winpty" ^
  --name WarsimTranslator main.py
