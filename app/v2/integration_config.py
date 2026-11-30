"""Local V2 integration settings with backend-only secret storage.

The browser never receives stored credentials. Prefer operating-system keyring
(Windows Credential Manager) when available; fall back to encrypted local files
for permitted local development environments only. No production SSO claims.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import secrets
from urllib.parse import urlsplit
from cryptography.fernet import Fernet

DATA = Path(os.environ.get('AI_DLC_V2_DATA', './data/v2')).resolve() / 'settings'
PUBLIC = {
 'github': {'github_api_url', 'github_organization', 'github_app_id', 'github_installation_id', 'github_private_key_path'},
 'jira': {'jira_base_url', 'jira_email', 'jira_project_key', 'jira_auth_type', 'jira_api_version'},
 'sonar': {'sonar_url', 'sonar_project_key'},
 'dynatrace': {'dynatrace_url'},
 'confluence': {'confluence_url', 'confluence_email', 'confluence_auth_type'},
 'copilot': {'copilot_model'},
 'rag': {'rag_embedding_api_url', 'rag_embedding_model'},
 'runtime': {'mock_mode', 'ci_poll_interval_seconds', 'ci_timeout_seconds', 'sonar_required'},
}
SECRET = {
 'github': {'github_token'}, 'jira': {'jira_api_token'},
 'sonar': {'sonar_token'}, 'dynatrace': {'dynatrace_api_token'},
 'confluence': {'confluence_api_token'},
 'copilot': {'copilot_github_token'}, 'rag': {'rag_embedding_api_key'}, 'runtime': set(),
}
ALL = {section: PUBLIC[section] | SECRET[section] for section in PUBLIC}
ENV_NAMES = {key: key.upper() for fields in ALL.values() for key in fields}
# Explicitly validate URLs before they can be used for connection testing.
URL_FIELDS = {'github_api_url','jira_base_url','sonar_url','dynatrace_url','confluence_url','rag_embedding_api_url'}


def _save_json(path: Path, value: object):
    DATA.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.new')
    with temp.open('w', encoding='utf-8') as handle:
        json.dump(value, handle, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    if os.name != 'nt': os.chmod(temp, 0o600)
    os.replace(temp, path)


def _public() -> dict:
    try:
        data = json.loads((DATA/'configuration.json').read_text('utf-8'))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def _fernet() -> Fernet:
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA/'.local-secrets-key'
    if not path.exists():
        # Exclusive creation avoids silently replacing existing secrets.
        try:
            with path.open('xb') as handle: handle.write(Fernet.generate_key())
            if os.name != 'nt': os.chmod(path, 0o600)
        except FileExistsError: pass
    return Fernet(path.read_bytes())


def _secrets() -> dict:
    try:
        encrypted = (DATA/'secrets.enc').read_bytes()
        data = json.loads(_fernet().decrypt(encrypted))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}


def _get_secret(name: str) -> str:
    try:
        import keyring
        value = keyring.get_password('AI-DLC-2.0', name)
        if value is not None: return value
    except Exception: pass
    return str(_secrets().get(name) or '')


def _put_secret(name: str, value: str):
    try:
        import keyring
        # If the system keyring works, avoid writing a file copy.
        if value: keyring.set_password('AI-DLC-2.0', name, value)
        else:
            try: keyring.delete_password('AI-DLC-2.0', name)
            except Exception: pass
        other = _secrets()
        if name in other:
            other.pop(name)
            _save_encrypted(other)
        return
    except Exception: pass
    other = _secrets()
    if value: other[name] = value
    else: other.pop(name, None)
    _save_encrypted(other)


def _save_encrypted(data: dict):
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA/'secrets.enc'
    temp = path.with_name(path.name+'.new')
    temp.write_bytes(_fernet().encrypt(json.dumps(data).encode()))
    if os.name != 'nt': os.chmod(temp, 0o600)
    os.replace(temp, path)


def validate(field: str, value: str):
    if len(value) > 4000: raise ValueError('Value exceeds maximum allowed length')
    if field in URL_FIELDS and value:
        url = urlsplit(value)
        if url.scheme not in {'https', 'http'} or not url.hostname or url.username or url.password or url.fragment:
            raise ValueError('Enter a valid service URL without embedded credentials')
        if url.scheme == 'http' and url.hostname not in {'127.0.0.1','localhost','::1'}:
            raise ValueError('Use HTTPS for remote integrations')
    if field in {'mock_mode','sonar_required'} and value not in {'true','false'}: raise ValueError('Expected true or false')
    if field in {'ci_poll_interval_seconds','ci_timeout_seconds'} and (not value.isdigit() or not 5 <= int(value) <= 86400): raise ValueError('Expected a number between 5 and 86400')
    if field == 'jira_auth_type' and value not in {'basic','bearer'}: raise ValueError('Jira auth must be basic or bearer')
    if field == 'jira_api_version' and value not in {'2','3'}: raise ValueError('Jira API version must be 2 or 3')
    if field == 'confluence_auth_type' and value not in {'basic','bearer'}: raise ValueError('Confluence auth must be basic or bearer')
    if field == 'github_organization' and value and not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', value):
        raise ValueError('Invalid GitHub organization')


def get_value(name: str) -> str:
    if any(name in values for values in SECRET.values()):
        if name in _public().get('_cleared_secrets', []): return ''
        value=_get_secret(name) or os.getenv(ENV_NAMES[name], '')
        if value:return value
        try:
            from app.core.config import settings as bootstrap
            return str(getattr(bootstrap,name,'') or '')
        except (ImportError, AttributeError):return ''
    override = _public().get(name)
    if override is not None: return str(override)
    env=os.getenv(ENV_NAMES[name], '')
    if env:return env
    try:
        from app.core.config import settings as bootstrap
        value=getattr(bootstrap,name,'')
        if isinstance(value,bool):return str(value).lower()
        return str(value) if value is not None else ''
    except (ImportError, AttributeError):return ''


def settings_view() -> dict:
    result = {}
    for section in ALL:
        result[section] = {'values': {name:get_value(name) for name in sorted(PUBLIC[section])},
                           'secrets_configured': {name:bool(get_value(name)) for name in sorted(SECRET[section])}}
    result['storage'] = 'Windows/system credential manager (if available), otherwise encrypted local development vault'
    return result


def update(section: str, public: dict, secret_changes: dict, remove_secrets: list[str]):
    if section not in ALL: raise ValueError('Unknown integration')
    if not isinstance(public, dict) or not isinstance(secret_changes, dict): raise ValueError('Expected configuration object')
    if set(public) - PUBLIC[section] or set(secret_changes) - SECRET[section] or set(remove_secrets) - SECRET[section]:
        raise ValueError('Field not allowed for this integration')
    state = _public()
    for field, value in public.items():
        if not isinstance(value, str): raise ValueError('Fields must be text')
        validate(field, value)
        if value: state[field]=value
        else: state.pop(field, None)
    cleared = set(state.get('_cleared_secrets', []))
    for field, value in secret_changes.items():
        if isinstance(value, str) and value.strip(): cleared.discard(field)
    cleared.update(remove_secrets)
    state['_cleared_secrets'] = sorted(cleared)
    _save_json(DATA/'configuration.json', state)
    for field, value in secret_changes.items():
        if not isinstance(value, str): raise ValueError('Credential must be text')
        if not value.strip(): continue  # Empty means leave existing secret untouched.
        validate(field, value)
        _put_secret(field, value.strip())
    for field in remove_secrets: _put_secret(field, '')
    return settings_view()[section]


def apply_overrides(settings):
    """Called before client construction; never overwrites explicit .env bootstrap token."""
    cleared = set(_public().get('_cleared_secrets', []))
    for section in ALL:
        for name in ALL[section]:
            value = get_value(name)
            if hasattr(settings, name) and (value or name in cleared):
                if name in {'mock_mode','sonar_required'}: value = value.lower()=='true'
                elif name in {'ci_poll_interval_seconds','ci_timeout_seconds'}: value=int(value)
                setattr(settings, name, value)


def refresh_clients(settings, main):
    """Mutate existing client instances so the LangGraph references remain valid."""
    apply_overrides(settings)
    from app.integrations.github_client import GitHubClient
    from app.integrations.jira_client import JiraClient
    from app.integrations.sonarqube_client import SonarClient
    github = GitHubClient(settings.github_token, settings.github_api_url, settings.mock_mode,
                          settings.github_organization, settings.github_app_id,
                          settings.github_installation_id, settings.github_private_key_path)
    jira = JiraClient(settings.jira_base_url, settings.jira_email, settings.jira_api_token,
                      settings.mock_mode, auth_type=settings.jira_auth_type, api_version=settings.jira_api_version)
    sonar = SonarClient(settings.sonar_url, settings.sonar_token, settings.mock_mode)
    for old,new in [(main.github,github),(main.jira,jira),(main.sonar,sonar)]:
        old.__dict__.update(new.__dict__)
    for item in (main.github,main.jira,main.sonar,main.copilot):item.mock=settings.mock_mode
    main.copilot.model = settings.copilot_model
    main.copilot.github_token = settings.copilot_github_token
    main.copilot.quota_token = settings.github_token
