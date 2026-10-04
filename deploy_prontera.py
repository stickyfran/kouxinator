#!/usr/bin/env python3
"""
Deploy Prontera Plugin to Production FTP (prontera.com.ar)
"""
import os
import sys
import time
import ftplib

FTP_HOST = '46.202.145.173'
FTP_PORT = 21
FTP_USER = 'u195825958.pronteraftp'
FTP_PASS = 'Elprogramon24'
REMOTE_PLUGIN_DIR = '/wp-content/plugins/prontera-plugin'

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LOCAL_PLUGIN_DIR = os.path.join(SCRIPT_DIR, 'wp_plugins', 'prontera-plugin')

CYAN = '\033[96m'
GREEN = '\033[92m'
YELLOW = '\033[93m'
RED = '\033[91m'
BOLD = '\033[1m'
RESET = '\033[0m'

IGNORE_NAMES = {'.git', '.DS_Store', '__pycache__', '.idea', '.vscode'}
IGNORE_EXTS = {'.bak', '.swp', '.tmp'}

def format_size(bytes_num):
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes_num < 1024.0:
            return f"{bytes_num:.1f} {unit}"
        bytes_num /= 1024.0
    return f"{bytes_num:.1f} TB"

def get_local_files(base_dir):
    file_list = []
    for root, dirs, files in os.walk(base_dir):
        dirs[:] = [d for d in dirs if d not in IGNORE_NAMES]
        for f in files:
            if f in IGNORE_NAMES:
                continue
            if any(f.endswith(ext) for ext in IGNORE_EXTS):
                continue
            full_path = os.path.join(root, f)
            rel_path = os.path.relpath(full_path, base_dir)
            file_list.append((full_path, rel_path))
    return file_list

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

def main():
    print(f"\n{BOLD}{CYAN}══════════════════════════════════════════════════════════════════{RESET}")
    print(f"{BOLD}{CYAN}  🚀 DESPLIEGUE RÁPIDO: PRONTERA PLUGIN -> PRONTERA.COM.AR {RESET}")
    print(f"{BOLD}{CYAN}══════════════════════════════════════════════════════════════════{RESET}\n")

    if not os.path.exists(LOCAL_PLUGIN_DIR):
        print(f"{RED}❌ Error: No se encontró la carpeta local: {LOCAL_PLUGIN_DIR}{RESET}")
        sys.exit(1)

    files = get_local_files(LOCAL_PLUGIN_DIR)
    total_files = len(files)
    total_bytes = sum(os.path.getsize(f[0]) for f in files)

    print(f"📦 {BOLD}Archivos a sincronizar:{RESET} {total_files} archivos ({format_size(total_bytes)})")
    print(f"🌐 {BOLD}Servidor FTP:{RESET} {FTP_HOST}:{FTP_PORT} (Usuario: {FTP_USER})")
    print(f"📁 {BOLD}Destino remoto:{RESET} {REMOTE_PLUGIN_DIR}\n")

    start_time = time.time()
    uploaded_count = 0
    uploaded_bytes = 0

    try:
        print(f"🔄 Conectando al servidor FTP...", end=" ", flush=True)
        ftp = ftplib.FTP()
        ftp.connect(FTP_HOST, FTP_PORT, timeout=20)
        ftp.login(FTP_USER, FTP_PASS)
        print(f"{GREEN}✓ Conectado.{RESET}\n")

        ensure_remote_dir(ftp, REMOTE_PLUGIN_DIR)

        for idx, (local_path, rel_path) in enumerate(files, 1):
            file_size = os.path.getsize(local_path)
            rel_dir = os.path.dirname(rel_path)
            target_remote_dir = os.path.normpath(os.path.join(REMOTE_PLUGIN_DIR, rel_dir)).replace("\\", "/")

            ensure_remote_dir(ftp, target_remote_dir)
            filename = os.path.basename(rel_path)

            file_start = time.time()
            print(f"[{idx:>2}/{total_files}] ⬆️  {rel_path:<48} ({format_size(file_size):>8}) ... ", end="", flush=True)

            with open(local_path, 'rb') as fp:
                ftp.storbinary(f'STOR {filename}', fp, blocksize=65536)

            file_duration = time.time() - file_start
            uploaded_count += 1
            uploaded_bytes += file_size
            print(f"{GREEN}✓ OK{RESET} ({file_duration:.2f}s)")

        ftp.quit()

        # Disparar sincronización hacia koux.com.ar
        print(f"\n🔄 {CYAN}Sincronizando con koux.com.ar y purgando OPcache...{RESET} ", end="", flush=True)
        try:
            import urllib.request
            sync_res = urllib.request.urlopen('https://prontera.com.ar/sync_to_koux.php', timeout=10).read().decode('utf-8')
            urllib.request.urlopen('https://koux.com.ar/?koux_force_purge=1&token=Temporal207PurgeAuthKey', timeout=5)
            print(f"{GREEN}✓ Sincronizado.{RESET}")
        except Exception as se:
            print(f"{YELLOW}⚠️ Aviso sync: {se}{RESET}")

        elapsed = time.time() - start_time
        print(f"\n{BOLD}{GREEN}══════════════════════════════════════════════════════════════════{RESET}")
        print(f"{BOLD}{GREEN}  ✨ ¡DESPLIEGUE EXITOSO EN PRONTERA Y KOUX.COM.AR! {RESET}")
        print(f"{BOLD}{GREEN}  ✓ {uploaded_count} archivos actualizados ({format_size(uploaded_bytes)}) en {elapsed:.2f} segundos{RESET}")
        print(f"{BOLD}{GREEN}══════════════════════════════════════════════════════════════════{RESET}\n")

    except Exception as e:
        print(f"\n{RED}❌ Error durante el despliegue:{RESET} {e}")
        sys.exit(1)

if __name__ == '__main__':
    main()
