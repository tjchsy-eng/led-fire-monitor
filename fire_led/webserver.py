"""폰용 웹 화면 서버. 기본 HTTPS(자체 서명 인증서) -> 폰 브라우저에서 실시간 카메라 사용 가능."""
from __future__ import annotations

import datetime
import functools
import http.server
import ipaddress
import os
import shutil
import socket
import ssl
import subprocess

WEB_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
CERT_DIR = os.path.join(os.path.expanduser("~"), ".fire_led")


def lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def _gen_cryptography(ip: str, cert: str, key: str) -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, ip)])
    now = datetime.datetime.now(datetime.timezone.utc)
    san = x509.SubjectAlternativeName([
        x509.IPAddress(ipaddress.ip_address(ip)),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
        x509.DNSName("localhost"),
    ])
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
         .serial_number(x509.random_serial_number())
         .not_valid_before(now - datetime.timedelta(days=1))
         .not_valid_after(now + datetime.timedelta(days=825))
         .add_extension(san, critical=False)
         .sign(k, hashes.SHA256()))
    with open(key, "wb") as f:
        f.write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                serialization.NoEncryption()))
    with open(cert, "wb") as f:
        f.write(c.public_bytes(serialization.Encoding.PEM))


def _gen_openssl(ip: str, cert: str, key: str) -> None:
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "825",
                    "-keyout", key, "-out", cert, "-subj", f"/CN={ip}",
                    "-addext", f"subjectAltName=IP:{ip},IP:127.0.0.1,DNS:localhost"],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ensure_cert(ip: str):
    os.makedirs(CERT_DIR, exist_ok=True)
    cert = os.path.join(CERT_DIR, f"cert_{ip}.pem")
    key = os.path.join(CERT_DIR, f"key_{ip}.pem")
    if os.path.exists(cert) and os.path.exists(key):
        return cert, key
    try:
        _gen_cryptography(ip, cert, key)
    except ImportError:
        if not shutil.which("openssl"):
            raise SystemExit("인증서 생성 불가: pip install cryptography 를 먼저 실행하세요")
        _gen_openssl(ip, cert, key)
    return cert, key


def make_server(port: int, use_https: bool = True, ip: str = None):
    ip = ip or lan_ip()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=WEB_ROOT)
    srv = http.server.ThreadingHTTPServer(("0.0.0.0", port), handler)
    if use_https:
        cert, key = ensure_cert(ip)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    url = f"{'https' if use_https else 'http'}://{ip}:{port}/"
    return srv, url


def serve(port: int = 8443, use_https: bool = True) -> None:
    srv, url = make_server(port, use_https)
    print(f"같은 Wi-Fi의 폰에서 접속: {url}")
    if use_https:
        print("처음 접속 시 '안전하지 않음' 경고 -> [고급] -> [계속 진행]을 누르면 실시간 카메라가 켜집니다.")
    print("종료: Ctrl+C")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
