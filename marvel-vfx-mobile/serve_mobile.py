"""Serve Marvel VFX Arena mobile game over HTTPS (for phone camera access) + HTTP (localhost)."""

from __future__ import annotations

import functools
import http.server
import os
import shutil
import socket
import ssl
import subprocess
import threading

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CERT_DIR = os.path.join(APP_DIR, "certs")
CERT_FILE = os.path.join(CERT_DIR, "cert.pem")
KEY_FILE = os.path.join(CERT_DIR, "key.pem")
HTTP_PORT = 8080
HTTPS_PORT = 8443


def get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def find_openssl() -> str | None:
    found = shutil.which("openssl")
    if found:
        return found
    for candidate in (
        r"C:\Program Files\Git\usr\bin\openssl.exe",
        r"C:\Program Files\Git\mingw64\bin\openssl.exe",
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def ensure_tls_cert(lan_ip: str) -> bool:
    os.makedirs(CERT_DIR, exist_ok=True)
    if os.path.isfile(CERT_FILE) and os.path.isfile(KEY_FILE):
        return True
    openssl = find_openssl()
    if not openssl:
        return False
    san = f"subjectAltName=IP:{lan_ip},IP:127.0.0.1,DNS:localhost"
    cmd = [
        openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-keyout", KEY_FILE,
        "-out", CERT_FILE,
        "-days", "365",
        "-subj", "/CN=MarvelVFXArena",
        "-addext", san,
    ]
    try:
        subprocess.check_call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return os.path.isfile(CERT_FILE) and os.path.isfile(KEY_FILE)
    except Exception:
        return False


class MobileHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".mjs": "application/javascript",
        ".js": "application/javascript",
        ".wasm": "application/wasm",
        ".json": "application/json",
        ".png": "image/png",
        ".css": "text/css",
    }

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:
        pass


def main() -> None:
    lan_ip = get_lan_ip()
    handler = functools.partial(MobileHandler, directory=APP_DIR)

    # Local HTTP server (works directly on PC localhost)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", HTTP_PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    print("=" * 60)
    print("  MARVEL VFX ARENA — MOBILE GAME SERVER")
    print("=" * 60)
    print(f"  PC Browser (Test):   http://localhost:{HTTP_PORT}")

    has_tls = ensure_tls_cert(lan_ip)
    if has_tls:
        httpsd = http.server.ThreadingHTTPServer(("0.0.0.0", HTTPS_PORT), handler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certfile=CERT_FILE, keyfile=KEY_FILE)
        httpsd.socket = ctx.wrap_socket(httpsd.socket, server_side=True)
        print(f"  Phone Camera (WiFi): https://{lan_ip}:{HTTPS_PORT}")
        print("-" * 60)
        print("  1. Connect your phone to the SAME Wi-Fi as this PC.")
        print(f"  2. Open https://{lan_ip}:{HTTPS_PORT} in Chrome/Safari.")
        print("  3. Tap Advanced -> Proceed (once for local HTTPS cert).")
        print("  4. Tap 'Add to Home Screen' to install as a fullscreen game!")
        print("=" * 60)
        print("  Press Ctrl+C to stop the server.")
        try:
            httpsd.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            httpsd.server_close()
            httpd.server_close()
    else:
        print("  (OpenSSL not found — phone camera requires HTTPS)")
        print("  Press Ctrl+C to stop.")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            httpd.server_close()


if __name__ == "__main__":
    main()
