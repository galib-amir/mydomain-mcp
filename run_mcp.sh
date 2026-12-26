#!/bin/bash
# Admin MCP server for Claude. Listens on 127.0.0.1:5002
# (server API uses 5000, site uses 5001).
cd "$(dirname "$0")"

if [ ! -f secrets.sh ]; then
  echo "Missing secrets.sh -- copy secrets.example.sh to secrets.sh and fill in a token first." >&2
  exit 1
fi
source secrets.sh

[ -d venv ] || { python3 -m venv venv && venv/bin/pip install -q -r requirements.txt; }
exec venv/bin/python app.py
