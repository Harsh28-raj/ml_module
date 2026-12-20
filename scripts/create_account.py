"""Create/reset a local account. Passwords are read privately, never as CLI arguments."""
import argparse
import getpass
import json
import os
import secrets
from app.config import settings
from app.core.auth import ACCOUNT_FILE, accounts, password_hash


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('username')
    parser.add_argument('--role', choices=['admin', 'operator', 'viewer'], default='viewer')
    parser.add_argument('--print-env', action='store_true',
                        help='Print the AUTH_ACCOUNTS_JSON value instead of writing state/accounts.json '
                             '(for hosts with an ephemeral disk, e.g. Render). Accounts already in the '
                             'AUTH_ACCOUNTS_JSON environment variable are kept; the local file is not used.')
    args = parser.parse_args()
    password = getpass.getpass('Password (at least 12 characters): ')
    if len(password) < 12 or password != getpass.getpass('Confirm password: '):
        parser.error('Use matching passwords of at least 12 characters')
    salt = secrets.token_hex(16)
    users = json.loads(settings.AUTH_ACCOUNTS_JSON or '{}') if args.print_env else accounts()
    users[args.username] = {'salt': salt, 'hash': password_hash(password, salt),
                            'role': args.role, 'version': secrets.token_hex(16)}
    if args.print_env:
        print('AUTH_ACCOUNTS_JSON=' + json.dumps(users, separators=(',', ':')))
        return
    ACCOUNT_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = ACCOUNT_FILE.with_suffix('.tmp')
    temporary.write_text(json.dumps(users, indent=2))
    os.replace(temporary, ACCOUNT_FILE)
    print(f'Account {args.username} saved; existing sessions for it are invalidated.')


if __name__ == '__main__':
    main()
