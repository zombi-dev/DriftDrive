"""Discover existing Drive folder roots, without creating My Drive substitutes."""

import configparser
import json
import re
from urllib.parse import parse_qs, urlencode, urlsplit

from .oauth import request_json

FOLDER = 'application/vnd.google-apps.folder'
ID = re.compile(r'[a-zA-Z0-9_-]{8,160}')
PREFIX = 'computer:'
COMPUTERS_URL = 'https://drive.google.com/drive/computers'


def folder_id(value):
    value = value.strip()
    url = urlsplit(value)
    if url.scheme == 'https' and url.hostname == 'drive.google.com':
        match = re.fullmatch(r'/drive/(?:u/\d+/)?folders/([\w-]+)/?', url.path)
        value = match[1] if match else parse_qs(url.query).get('id', [''])[0]
    if not ID.fullmatch(value):
        raise ValueError('Paste a folder link from Google Drive’s Computers view.')
    return value


def root_id(drive):
    if not drive.startswith(PREFIX):
        return None
    value = drive[len(PREFIX):]
    if not ID.fullmatch(value):
        raise ValueError('Invalid computer folder ID.')
    return value


def discover(engine, account, command, link=None):
    """Parentless folders are candidates, not a guarantee of device identity."""
    from .backend import Cancelled

    folder = folder_id(link) if link is not None else None
    # Let rclone refresh an expired grant and use only this account's token.
    engine.query(engine.argv(account.id, 'about', 'drive:', '--json'), command)
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(engine.store.remote_config(account.id))
    token = json.loads(cfg['drive']['token'])['access_token']

    def get(path, **params):
        if command.cancelled:
            raise Cancelled('Stopped.')
        return request_json('www.googleapis.com', 'GET',
                            '/drive/v3/files' + path + '?' + urlencode(params), access=token)

    my_drive = get('/root', fields='id')['id']
    candidates = set()
    if folder:
        candidates.add(folder)
    else:
        cursor = None
        while True:
            params = dict(q=f"trashed = false and mimeType='{FOLDER}' and 'me' in owners",
                          fields='nextPageToken,incompleteSearch,files(id,parents)',
                          spaces='drive', pageSize=1000)
            if cursor:
                params['pageToken'] = cursor
            data = get('', **params)
            if data.get('incompleteSearch'):
                raise RuntimeError('Drive returned a partial folder list. Try again or use a folder link.')
            candidates.update(row['id'] for row in data.get('files', []) if not row.get('parents'))
            cursor = data.get('nextPageToken')
            if not cursor:
                break
    result = {}
    for key in sorted(candidates - {my_drive}):
        meta = get('/' + folder_id(key),
                   fields='id,name,mimeType,ownedByMe,parents,trashed,capabilities(canListChildren)')
        if (meta.get('mimeType') == FOLDER and meta.get('ownedByMe') and not meta.get('parents')
                and not meta.get('trashed') and meta.get('capabilities', {}).get('canListChildren')):
            result[key] = meta['name']
    if folder and not result:
        raise ValueError('Select a computer at the top of Computers, then copy its folder link.')
    return result
