"""Hook PostToolUse (Edit|Write): revisa la sintaxis de un .py recién editado con `python -m py_compile`.

Claude Code le pasa por stdin un JSON con la herramienta usada y el archivo. Si el archivo es .py y
tiene un error de sintaxis, sale con código 2: Claude Code le muestra el error a Claude para que lo
corrija. Si todo está bien (o no es un .py), sale con 0 sin decir nada.
"""
import json
import os
import subprocess
import sys
import tempfile

try:
    datos = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
except ValueError:
    sys.exit(0)  # datos inesperados: no bloquear nada
ruta = (datos.get("tool_input") or {}).get("file_path") or (datos.get("tool_response") or {}).get("filePath")
if not ruta or not ruta.lower().endswith(".py") or not os.path.isfile(ruta):
    sys.exit(0)

# Los .pyc que genera py_compile van a una carpeta temporal, para no llenar el proyecto de __pycache__.
entorno = dict(os.environ, PYTHONPYCACHEPREFIX=os.path.join(tempfile.gettempdir(), "pycache_hook"))
r = subprocess.run([sys.executable, "-m", "py_compile", ruta], capture_output=True, text=True, env=entorno)
if r.returncode != 0:
    print(f"Error de sintaxis en {ruta}:\n{(r.stderr or r.stdout).strip()}", file=sys.stderr)
    sys.exit(2)
