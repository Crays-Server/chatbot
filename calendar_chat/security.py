"""Verified identity and backend authorization. No client-selected dev identity."""
from dataclasses import dataclass
import os
import json
from urllib.parse import urlparse

from fastapi import HTTPException, Request
import jwt

ROLES = frozenset({'Admin', 'Content Manager', 'Editor', 'User'})


@dataclass(frozen=True)
class Identity:
    subject: str = 'anonymous'
    tenant: str = ''
    roles: tuple[str, ...] = ()

    @property
    def scope(self):
        return json.dumps([self.tenant, self.subject], separators=(',', ':'))

    def require(self, roles=None):
        if not self.tenant or self.subject == 'anonymous':
            raise HTTPException(401, 'Authentication required', headers={'WWW-Authenticate': 'Bearer'})
        if roles and not set(roles).intersection(self.roles):
            raise HTTPException(403, 'Insufficient permissions')


class Authenticator:
    def __init__(self, mode=None, issuer=None, audience=None, jwks_url=None, key_client=None):
        self.mode = mode or os.environ.get('AUTH_MODE', 'public')
        if self.mode not in ('public', 'development', 'oidc'):
            raise ValueError('Unknown AUTH_MODE')
        if self.mode == 'development' and os.environ.get('APP_ENV') == 'production':
            raise ValueError('Development authentication is forbidden in production')
        self.issuer = issuer or os.environ.get('AUTH_ISSUER', '')
        self.audience = audience or os.environ.get('AUTH_AUDIENCE', '')
        self.token_use = os.environ.get('AUTH_TOKEN_USE', '')
        if self.mode == 'oidc':
            url = jwks_url or os.environ.get('AUTH_JWKS_URL', '')
            if urlparse(url).scheme != 'https' or not self.issuer.startswith('https://') or not self.audience or urlparse(url).username or urlparse(self.issuer).username:
                raise ValueError('OIDC requires HTTPS issuer/JWKS and an audience/client ID')
            self.keys = key_client or jwt.PyJWKClient(url, timeout=3, lifespan=300)

    def authenticate(self, authorization):
        if self.mode == 'development':
            return Identity(os.environ.get('DEV_AUTH_USER', 'local-user'),
                            os.environ.get('DEV_AUTH_TENANT', 'local'), ('Admin',))
        if not authorization:
            if self.mode == 'public':
                return Identity()
            raise HTTPException(401, 'Bearer token required', headers={'WWW-Authenticate': 'Bearer'})
        if self.mode != 'oidc' or not authorization.startswith('Bearer '):
            raise HTTPException(401, 'Invalid authentication')
        token = authorization[7:]
        if len(token) > 16384:
            raise HTTPException(401, 'Invalid authentication')
        try:
            key = self.keys.get_signing_key_from_jwt(token).key
            claims = jwt.decode(token, key, algorithms=['RS256'], issuer=self.issuer,
                                audience=self.audience if self.token_use != 'access' else None,
                                options={'require': ['exp', 'iat', 'sub', 'iss'],
                                         'verify_aud': self.token_use != 'access'})
            if self.token_use == 'access' and (claims.get('token_use') != 'access' or claims.get('client_id') != self.audience):
                raise ValueError('Invalid access-token purpose')
            tenant = claims.get('tenant_id', claims.get('custom:tenant_id'))
            roles = claims.get('roles', claims.get('cognito:groups', []))
            if not isinstance(tenant, str) or not 1<=len(tenant)<=200 or not claims['sub'] or len(claims['sub'])>200 or not isinstance(roles, list) or len(roles)>100 or not all(isinstance(role, str) for role in roles):
                raise ValueError('Missing identity context')
            roles=[{'ContentManager':'Content Manager'}.get(role,role) for role in roles]
            return Identity(claims['sub'], tenant, tuple(role for role in roles if role in ROLES))
        except jwt.PyJWKClientConnectionError:
            raise HTTPException(503, 'Identity provider unavailable') from None
        except (jwt.PyJWTError, ValueError, TypeError):
            raise HTTPException(401, 'Invalid authentication', headers={'WWW-Authenticate': 'Bearer'}) from None


def identity(request: Request):
    result = request.app.state.auth.authenticate(request.headers.get('authorization'))
    request.state.identity = result
    return result


def can_read(document, user):
    user.require()
    return document['tenant_id'] == user.tenant and (
        'Admin' in user.roles or document['owner_id'] == user.subject or
        user.subject in document.get('allowed_users', []) or
        bool(set(user.roles).intersection(document.get('allowed_roles', []))))


def browser_auth_config(auth):
    config={key:os.environ.get(name,'') for key,name in {
        'authorization_url':'AUTH_AUTHORIZATION_URL','token_url':'AUTH_TOKEN_URL',
        'client_id':'AUTH_CLIENT_ID','redirect_uri':'AUTH_REDIRECT_URI'}.items()}
    for key in ('authorization_url','token_url','redirect_uri'):
        value=config[key]
        if value and (urlparse(value).username or urlparse(value).password or urlparse(value).fragment):
            raise ValueError('OAuth URLs cannot contain credentials or fragments')
        if value and urlparse(value).scheme!='https' and not (
            os.environ.get('APP_ENV')!='production' and urlparse(value).hostname in ('127.0.0.1','localhost')):
            raise ValueError('Browser OAuth URLs require HTTPS')
    config.update(mode=auth.mode,enabled=auth.mode=='oidc' and bool(config['authorization_url'] and config['token_url'] and config['client_id']),
                  scopes=os.environ.get('AUTH_SCOPES','openid'))
    return config
