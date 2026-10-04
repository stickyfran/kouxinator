#!/usr/bin/env python3
"""
Despliegue unificado y seguro de Prontera Plugin a Producción
Sincroniza directamente a prontera.com.ar y koux.com.ar vía FTP
"""
import os
import sys
import time
import ftplib
import urllib.request

SERVERS = [
    {
        'name': 'PRONTERA.COM.AR',
        'host': '46.202.145.173',
        'user': 'u195825958.pronteraftp',
        'pass': 'Elprogramon24',
        'remote_dir': '/wp-content/plugins/prontera-plugin'
    },
    {
        'name': 'KOUX.COM.AR',
        'host': '46.202.145.173',
        'user': 'u195825958.temporal207',
        'pass': 'Temporal207',
        'remote_dir': '/wp-content/plugins/prontera-plugin'
    }
]

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCAL_PLUGIN_DIR = os.path.join(BASE_DIR, 'wp_plugins', 'prontera-plugin')

IGNORE_NAMES = {'.git', '.DS_Store', '__pycache__', '.idea', '.vscode'}
IGNORE_EXTS = {'.bak', '.swp', '.tmp'}

def ensure_remote_dir(ftp, remote_dir):
    parts = remote_dir.strip('/').split('/')
    current = ""
    for part in parts:
        current += "/" + part
        try:
            ftp.cwd(current)
        except ftplib.error_perm:
            try:
                ftp.mkd(current)
                ftp.cwd(current)
            except Exception:
                pass

def deploy_to_server(srv):
    print(f"\n🚀 Desplegando en {srv['name']}...")
    ftp = ftplib.FTP()
    ftp.connect(srv['host'], 21, timeout=30)
    ftp.login(srv['user'], srv['pass'])
    
    count = 0
    for root, dirs, files in os.walk(LOCAL_PLUGIN_DIR):
        dirs[:] = [d for d in dirs if d not in IGNORE_NAMES]
        for f in files:
            if f in IGNORE_NAMES or any(f.endswith(ext) for ext in IGNORE_EXTS):
                continue
            local_path = os.path.join(root, f)
            rel_path = os.path.relpath(local_path, LOCAL_PLUGIN_DIR)
            rel_dir = os.path.dirname(rel_path)
            target_dir = os.path.normpath(os.path.join(srv['remote_dir'], rel_dir)).replace("\\", "/")
            ensure_remote_dir(ftp, target_dir)
            filename = os.path.basename(rel_path)
            with open(local_path, 'rb') as fp:
                ftp.storbinary(f'STOR {filename}', fp, blocksize=65536)
            count += 1
            print(f"  ✓ {rel_path}")

    ftp.quit()
    print(f"✅ {count} archivos actualizados en {srv['name']}.")

def main():
    start = time.time()
    for srv in SERVERS:
        deploy_to_server(srv)

    print("\n🧹 Purgando caché autorizada en koux.com.ar...")
    try:
        req = urllib.request.Request(
            'https://koux.com.ar/?koux_force_purge=1&token=Temporal207PurgeAuthKey',
            headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        )
        urllib.request.urlopen(req, timeout=10)
        print("✓ Caché purgada correctamente.")
    except Exception as e:
        print(f"⚠️ Aviso al purgar: {e}")

    print(f"\n🎉 Despliegue completado con éxito en {time.time() - start:.1f} segundos.")

if __name__ == '__main__':
    main()
