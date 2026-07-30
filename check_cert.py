"""Verify SSL full chain validation with the CA."""
import ssl
import socket
import sys

# Test 1: Validate using the CA pem file directly
print("=== Test 1: Validate with CA pem file ===")
sys.stdout.flush()
ctx = ssl.create_default_context(cafile="ssl/ca.pem")
ctx.check_hostname = True
s = socket.socket()
s.settimeout(5)
try:
    ss = ctx.wrap_socket(s, server_hostname='localhost')
    ss.connect(('127.0.0.1', 8000))
    cert = ss.getpeercert()
    print("OK - Certificate validated with CA pem")
    for sub in cert.get('subject', []):
        print(f"  Subject: {sub}")
    ss.close()
except Exception as e:
    print(f"FAILED: {e}")
    s.close()

# Test 2: Validate using Windows system store (what Chrome would do)
print()
print("=== Test 2: Validate with Windows system store ===")
sys.stdout.flush()
ctx2 = ssl.create_default_context()
ctx2.check_hostname = True
s2 = socket.socket()
s2.settimeout(5)
try:
    ss2 = ctx2.wrap_socket(s2, server_hostname='localhost')
    ss2.connect(('127.0.0.1', 8000))
    cert2 = ss2.getpeercert()
    print("OK - Certificate validated with Windows store")
    ss2.close()
except Exception as e:
    print(f"FAILED: {e}")
    s2.close()
