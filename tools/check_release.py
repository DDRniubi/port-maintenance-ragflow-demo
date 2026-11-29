"""Validate distributable files without calling an external model or service."""
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
from runtime import ROOT

def selected_files():
    result=subprocess.run(['git','ls-files','-z','--cached','--others','--exclude-standard'],cwd=ROOT,capture_output=True,check=True)
    return [ROOT/str(x,'utf-8') for x in result.stdout.split(b'\0') if x]

def check():
    files=selected_files();errors=[];python_count=0
    patterns=[re.compile(rb'\bsk-[A-Za-z0-9_-]{20,}\b'),re.compile(rb'\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}\b'),re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')]
    denied={'private','__pycache__','.venv'}
    for path in files:
        rel=path.relative_to(ROOT)
        if any(p in denied for p in rel.parts) or path.suffix.lower() in {'.sqlite','.db','.log','.onnx','.pyc'} or path.name=='.env':errors.append('Forbidden release path: '+rel.as_posix())
        data=path.read_bytes()
        if len(data)>90*1024**2:errors.append('Oversized Git object: '+rel.as_posix())
        if any(p.search(data) for p in patterns):errors.append('Potential credential pattern: '+rel.as_posix())
        if path.suffix=='.py':
            ast.parse(data.decode('utf-8-sig'),filename=rel.as_posix());python_count+=1
    pointer=ROOT/'app/outputs/dynamic_kb_presentation_20261104/current_session.json'
    record=dict(release_files=len(files),python_files_parsed=python_count,errors=errors,
                no_live_database_in_release=not any(p.suffix in {'.sqlite','.db'} for p in files),
                fresh_runtime_generated=pointer.exists())
    target=ROOT/'validation/release-checks.json';target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps(record))
    if errors:raise SystemExit(1)
    return record

if __name__=='__main__':check()
