# Copyright IBM Corp. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Standalone settings are intentionally isolated from the SaaS .env."""
import json
import os
from pathlib import Path
from urllib.parse import urlparse
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / '.env.standalone.local'


def read_environment(path=ENV_FILE):
    return {k: v for k, v in dotenv_values(path, interpolate=False).items() if v is not None}


def load_environment():
    if not ENV_FILE.is_file():
        raise RuntimeError('Create .env.standalone.local from .env.standalone.example')
    values = read_environment()
    keys = read_environment(ROOT / '.env.standalone.example').keys()
    # Include defaulted/commented variables from the legacy Settings class.
    for key in keys | {'STS_REQUESTED_SCOPE', 'GEMINI_API_KEY', 'ALLOW_LOCAL_UNSIGNED_JWT'}:
        os.environ.pop(key, None)
    os.environ.update({k: v for k, v in values.items() if k in keys or k == 'STS_REQUESTED_SCOPE'})
    required = ('VERIFY_ISSUER', 'VERIFY_AUTHORIZATION_ENDPOINT', 'VERIFY_TOKEN_ENDPOINT', 'VERIFY_JWKS_URI',
                'SUBJECT_CLIENT_ID', 'SUBJECT_CLIENT_SECRET', 'AGENT_ID', 'ACTOR_CLIENT_ID', 'ACTOR_CLIENT_SECRET',
                'STS_CLIENT_ID', 'STS_CLIENT_SECRET', 'VERIFY_MANAGEMENT_CLIENT_ID', 'VERIFY_MANAGEMENT_CLIENT_SECRET',
                'IAI_ISSUER', 'IAI_TOKEN_ENDPOINT', 'IAI_JWKS_URI', 'IAI_INTROSPECTION_ENDPOINT', 'IAI_CA_CERT',
                'IAI_SUBJECT_TOKEN_TYPE', 'IAI_ALLOWED_USERS_JSON', 'SESSION_SECRET')
    for key in required:
        value = os.environ.get(key, '')
        if not value or '<' in value or value.startswith('replace-'):
            raise RuntimeError(f'Standalone setting {key} is missing or not configured')
    for key in ('VERIFY_ISSUER', 'VERIFY_AUTHORIZATION_ENDPOINT', 'VERIFY_TOKEN_ENDPOINT', 'VERIFY_JWKS_URI',
                'IAI_ISSUER', 'IAI_TOKEN_ENDPOINT', 'IAI_JWKS_URI', 'IAI_INTROSPECTION_ENDPOINT'):
        u = urlparse(os.environ[key])
        if u.scheme != 'https' or not u.hostname or u.username or u.password or u.fragment:
            raise RuntimeError(f'{key} must be a trusted HTTPS endpoint')
    if os.environ['VERIFY_ISSUER'].rstrip('/') == os.environ['IAI_ISSUER'].rstrip('/'):
        raise RuntimeError('Standalone requires distinct human and agent issuers')
    if not Path(os.path.expanduser(os.environ['IAI_CA_CERT'])).is_file():
        raise RuntimeError('IAI_CA_CERT is not a readable certificate file')
    if len(os.environ['SESSION_SECRET']) < 32:
        raise RuntimeError('Use a random SESSION_SECRET of at least 32 characters')
    if os.environ.get('ALLOW_LOCAL_UNSIGNED_JWT', 'false').lower() != 'false':
        raise RuntimeError('Standalone requires signature verification')
    if os.environ.get('AGENT_ADT_TYPE') != 'urn:ibm:demo:verify:course_credential_task' or os.environ.get('COURSE_API_AUDIENCE') != 'course-api':
        raise RuntimeError('Standalone policy requires the UC3 task ADT and course-api audience')
    allowed_users()
    if os.environ.get('CREDENTIAL_CLIENT_ID') != 'privileged-' + os.environ['AGENT_ID'] or len(os.environ.get('CREDENTIAL_CLIENT_SECRET','')) < 32:
        raise RuntimeError('Configure a dedicated Privileged client and secret')
    if len({os.environ[k] for k in ('ACTOR_CLIENT_SECRET','STS_CLIENT_SECRET','CREDENTIAL_CLIENT_SECRET')})!=3:
        raise RuntimeError('Use distinct OAuth secrets')
    if os.environ.get('TASK_SCOPE')!='course.enroll' or os.environ.get('CREDENTIAL_SCOPE')!='vault.read' or os.environ.get('VAULT_SECRET_API_PATH')!='course-tools/data/premium-enrollment':
        raise RuntimeError('UC3 requires the exact course and credential scope/path contract')
    if not os.environ.get('CREDENTIAL_AUDIENCE') or '<' in os.environ['CREDENTIAL_AUDIENCE']:
        raise RuntimeError('Set Vault audience')
    if os.environ.get('VAULT_ADDR')!='http://127.0.0.1:8200' or os.environ.get('VAULT_NAMESPACE'):
        raise RuntimeError('This standalone lab requires loopback Vault root namespace')
    if os.environ.get('PREMIUM_API_EXPECTED_KEY')!='course-premium-demo-key-2026' or os.environ.get('PREMIUM_API_URL')!='http://127.0.0.1:4000/api/premium/enroll':
        raise RuntimeError('Only the isolated dummy credential and loopback API are supported')
    ttl = os.environ.get('MAX_CREDENTIAL_TTL','')
    if not ttl.isascii() or not ttl.isdecimal() or not 1 <= int(ttl) <= 3600:
        raise RuntimeError('MAX_CREDENTIAL_TTL must be 1–3600 seconds for the isolated RC2 lab')
    if os.environ.get('ALLOW_DUMMY_TTL_EXCEPTION','false').lower() != 'false':
        raise RuntimeError('Remove the obsolete TTL bypass; use an approved explicit maximum')


def allowed_users():
    users = json.loads(os.environ['IAI_ALLOWED_USERS_JSON'])
    if not isinstance(users, dict) or not users or not all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in users.items()):
        raise RuntimeError('IAI_ALLOWED_USERS_JSON must map SCIM IDs to exact OIDC usernames')
    if len({v.split('@')[0].casefold() for v in users.values()}) != len(users):
        raise RuntimeError('Approved users must have unique course database usernames')
    return users


def canonical_username(subject, observed):
    """Exact SCIM ID; ASCII case variants only; preserve configured RAR label."""
    configured = allowed_users().get(subject) if isinstance(subject, str) else None
    if not isinstance(configured, str) or not isinstance(observed, str):
        raise PermissionError('Human subject or login identity is not approved')
    if configured != observed and not (configured.isascii() and observed.isascii() and configured.lower() == observed.lower()):
        raise PermissionError('Human subject or login identity is not approved')
    return configured
