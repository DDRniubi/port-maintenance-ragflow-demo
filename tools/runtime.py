"""Shared portable paths; local .env is never committed."""
from pathlib import Path
import os
import sys

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'app'

def environment():
    path=ROOT/'.env'
    if path.exists():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            line=line.strip()
            if not line or line.startswith('#') or '=' not in line:continue
            key,value=line.split('=',1)
            os.environ.setdefault(key.strip(),value.strip().strip('\"\''))
    sys.path.insert(0,str(APP))
    os.chdir(APP)

