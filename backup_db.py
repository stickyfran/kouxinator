"""
backup_db.py — Backup de la base de datos MySQL/MariaDB.

Uso:
    python backup_db.py              # backup manual
    python backup_db.py --rotate 7   # mantener solo los últimos 7 backups

Genera: backups/koux_flexible_YYYYMMDD_HHMMSS.sql.gz
"""

import gzip
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / '.env')

BACKUP_DIR = BASE_DIR / 'backups'
BACKUP_DIR.mkdir(exist_ok=True)

DB_ENGINE = os.environ.get('DB_ENGINE', 'sqlite3')
DB_NAME = os.environ.get('DB_NAME', '')
DB_USER = os.environ.get('DB_USER', '')
DB_PASSWORD = os.environ.get('DB_PASSWORD', '')
DB_HOST = os.environ.get('DB_HOST', 'localhost')
DB_PORT = os.environ.get('DB_PORT', '3306')


def backup_mysql():
    """Backup MySQL/MariaDB usando mysqldump."""
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f'koux_flexible_{timestamp}.sql.gz'
    filepath = BACKUP_DIR / filename

    cmd = [
        'mysqldump',
        f'--host={DB_HOST}',
        f'--port={DB_PORT}',
        f'--user={DB_USER}',
        f'--password={DB_PASSWORD}',
        '--single-transaction',
        '--routines',
        '--triggers',
        DB_NAME,
    ]

    print(f'Ejecutando backup de {DB_NAME}@{DB_HOST}...')
    result = subprocess.run(cmd, capture_output=True)

    if result.returncode != 0:
        print(f'ERROR mysqldump: {result.stderr.decode("utf-8", errors="replace")}')
        sys.exit(1)

    with gzip.open(filepath, 'wb') as f:
        f.write(result.stdout)

    size_mb = filepath.stat().st_size / (1024 * 1024)
    print(f'Backup guardado: {filepath} ({size_mb:.2f} MB)')
    return filepath


def backup_sqlite():
    """Backup SQLite copiando el archivo."""
    import shutil
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    src = BASE_DIR / 'db.sqlite3'
    if not src.exists():
        print('No se encontró db.sqlite3')
        sys.exit(1)
    dst = BACKUP_DIR / f'koux_flexible_{timestamp}.sqlite3'
    shutil.copy2(src, dst)
    size_mb = dst.stat().st_size / (1024 * 1024)
    print(f'Backup guardado: {dst} ({size_mb:.2f} MB)')
    return dst


def rotate_backups(keep=7):
    """Elimina backups antiguos, manteniendo solo los últimos `keep`."""
    backups = sorted(BACKUP_DIR.glob('koux_flexible_*'), key=lambda p: p.stat().st_mtime)
    to_delete = backups[:-keep] if len(backups) > keep else []
    for f in to_delete:
        f.unlink()
        print(f'  Eliminado: {f.name}')
    if to_delete:
        print(f'Rotación: {len(to_delete)} backup(s) eliminado(s), {min(len(backups), keep)} conservado(s).')


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Backup de la base de datos Koux Flexible')
    parser.add_argument('--rotate', type=int, default=7, help='Cantidad de backups a conservar (default: 7)')
    args = parser.parse_args()

    if DB_ENGINE == 'mysql':
        backup_mysql()
    else:
        backup_sqlite()

    rotate_backups(keep=args.rotate)
    print('Backup completado.')


if __name__ == '__main__':
    main()
