#!/bin/bash
# Double-click to open the clip review editor (starts the local server and the browser).
cd "$(dirname "$0")"
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
echo "Editor de revisión: deja esta ventana abierta mientras trabajas. Ctrl+C para cerrar."
exec "$PY" review.py "$@"
