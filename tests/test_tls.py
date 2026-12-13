import datetime
import ipaddress
import os
import socket
import ssl
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from retail.service import Handler, Runtime, server_tls_context
from retail.storage import Problem


class InternalHttpsTests(unittest.TestCase):
    def test_internal_root_extends_default_trust_and_hostname_validation_remains_required(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "unit-test-only")])
            now = datetime.datetime.now(datetime.UTC)
            certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(minutes=1))
                .not_valid_after(now + datetime.timedelta(days=1))
                .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                .add_extension(x509.SubjectAlternativeName([
                    x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
                .sign(key, hashes.SHA256()))
            pem = certificate.public_bytes(serialization.Encoding.PEM)
            certfile, keyfile = root / "cert.pem", root / "key.pem"
            certfile.write_bytes(pem)
            keyfile.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            server.app = Runtime("orders", root, {})
            server.socket = server_tls_context(certfile, keyfile).wrap_socket(
                server.socket, server_side=True, do_handshake_on_connect=False)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"https://127.0.0.1:{server.server_port}"
                with patch.dict(os.environ, {"RETAIL_INTERNAL_CA_CERT": pem.decode(),
                        "RETAIL_ORDERS_URL": url, "RETAIL_API_SCOPE": "api://unit-test/.default"}), patch(
                        "retail.cloud.AzureServices") as cloud, patch("retail.auth.Entra"):
                    cloud.return_value.identity.get_token.return_value = SimpleNamespace(token="unit-test")
                    client = Runtime("orders", root, {}, azure=True)
                    baseline = ssl.create_default_context().cert_store_stats()["x509"]
                    self.assertGreater(client.internal_tls_context.cert_store_stats()["x509"], baseline)
                    self.assertEqual(client.call("orders", "/healthz")["role"], "orders")
                    with socket.create_connection(("127.0.0.1", server.server_port), timeout=2):
                        self.assertEqual(client.call("orders", "/healthz")["role"], "orders")
                    with patch.dict(os.environ, {"RETAIL_ORDERS_URL": f"https://localhost:{server.server_port}"}):
                        with self.assertRaises(Problem) as mismatch:
                            client.call("orders", "/healthz")
                        self.assertEqual(mismatch.exception.status, 503)
                    client.internal_tls_context = ssl.create_default_context()
                    with self.assertRaises(Problem) as untrusted:
                        client.call("orders", "/healthz")
                    self.assertEqual(untrusted.exception.status, 503)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
