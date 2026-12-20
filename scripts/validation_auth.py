"""Credentials for local validation; never print the password."""
import os
from pathlib import Path


def credentials():
    if os.getenv('ANPR_USERNAME') and os.getenv('ANPR_PASSWORD'):
        return {'username': os.environ['ANPR_USERNAME'], 'password': os.environ['ANPR_PASSWORD']}
    lines = Path('state/INITIAL_LOGIN.txt').read_text().splitlines()
    return {'username': next(line.split(': ', 1)[1] for line in lines if line.startswith('Username: ')),
            'password': next(line.split(': ', 1)[1] for line in lines if line.startswith('Password: '))}
