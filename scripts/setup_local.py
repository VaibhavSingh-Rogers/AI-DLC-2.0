"""Idempotent local bootstrap: create .env automatically, no editing required.
Only creates a local API login secret. Configure enterprise credentials in the UI.
"""
from pathlib import Path
import secrets
import re

root=Path(__file__).resolve().parents[1]
path=root/'.env'
if path.exists():
    current=path.read_text(encoding='utf-8')
else:
    current=(root/'.env.example').read_text(encoding='utf-8')
match=re.search(r'^API_TOKEN=(.*)$',current,re.M)
if match and match.group(1).strip():
    print('Local bootstrap credentials already configured. Open AI DLC and use your existing API token.')
else:
    token=secrets.token_urlsafe(28)
    if match:current=current[:match.start(1)]+token+current[match.end(1):]
    else:current+='\nAPI_TOKEN='+token+'\n'
    path.write_text(current,encoding='utf-8')
    try:path.chmod(0o600)
    except OSError:pass
    print('\n'+'='*72)
    print('AI DLC 2.0 FIRST-RUN LOGIN TOKEN (keep it private)')
    print(token)
    print('Enter this token in the login screen at http://localhost:4200')
    print('Save it securely. You can reset it by editing API_TOKEN in .env.')
    print('='*72+'\n')
