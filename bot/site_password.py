"""Local password setup for the website only. Never pass the password in argv."""
import getpass
import hashlib
import hmac
import os
from pathlib import Path
import pwd
import secrets
import subprocess
import sys
import tempfile

FILE = Path('/etc/aromatno/admin-password')
ROUNDS = 600000


def derive(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), salt, ROUNDS)


def save(password, uid):
    if not password.strip() or len(password.encode()) > 512:
        raise ValueError('Введите непустой пароль до 512 байт.')
    salt = secrets.token_bytes(32)
    record = salt + derive(password, salt)
    FILE.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=FILE.parent, delete=False) as f:
        try:
            f.write(record)
            f.flush()
            os.fsync(f.fileno())
            if uid != os.getuid():
                os.fchown(f.fileno(), uid, -1)
            os.replace(f.name, FILE)
        finally:
            Path(f.name).unlink(missing_ok=True)


def verify(password):
    record = FILE.read_bytes()
    return len(record) == 64 and hmac.compare_digest(derive(password, record[:32]), record[32:])


if __name__ == '__main__':
    if not sys.stdin.isatty():
        sys.exit('Запустите в интерактивной консоли сервера.')
    user = subprocess.check_output(['systemctl','show','aromatbot','-p','User','--value'],text=True).strip() or 'root'
    uid = int(user) if user.isdigit() else pwd.getpwnam(user).pw_uid
    password = getpass.getpass('Новый пароль админки: ')
    if password != getpass.getpass('Повторите пароль: '):
        sys.exit('Пароли различаются. Запустите команду ещё раз.')
    save(password, uid)
    print('Пароль сохранён.')
