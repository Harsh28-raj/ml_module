"""Create/reset a local account. Passwords are read privately, never as CLI arguments."""
import argparse
import getpass
import json
import os
import secrets
from app.core.auth import ACCOUNT_FILE, accounts, password_hash


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('username')
    parser.add_argument('--role', choices=['admin', 'operator', 'viewer'], default='viewer')
    args = parser.parse_args()
    password = getpass.getpass('Password (at least 12 characters): ')
    if len(password) < 12 or password != getpass.getpass('Confirm password: '):
        parser.error('Use matching passwords of at least 12 characters')
    salt = secrets.token_hex(16)
    users = accounts()
    users[args.username] = {'salt': salt, 'hash': password_hash(password, salt),
                            'role': args.role, 'version': secrets.token_hex(16)}
    ACCOUNT_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = ACCOUNT_FILE.with_suffix('.tmp')
    temporary.write_text(json.dumps(users, indent=2))
    os.replace(temporary, ACCOUNT_FILE)
    print(f'Account {args.username} saved; existing sessions for it are invalidated.')


if __name__ == '__main__':
    main()
