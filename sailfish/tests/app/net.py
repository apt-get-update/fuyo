"""The mock internet of the app tests: DNS, http and https, all on 127.0.0.1, inside the network
namespace of ns.sh (loopback alone: nothing can leave the PC). Every name under .test is ours; any
other name asked for, by a page, by Fuyo or by the engine itself, is refused and kept in `outside`."""
import functools
import http.server
import pathlib
import socket
import socketserver
import ssl
import struct
import subprocess
import threading
import time

WWW = pathlib.Path(__file__).parent / "www"


def certificates(folder):
    """The run's own certificates, made here and gone with it: a CA the test's machine trusts, one
    for every site under .test, and a self-signed one (bad.test)."""
    def openssl(*args):
        subprocess.run(["openssl", *args], cwd=folder, check=True, capture_output=True)
    (folder / "sites.ext").write_text("subjectAltName=" + ",".join(
        f"DNS:{n}" for n in ("*.test", "a.test", "b.test", "www.a.test", "*.a.test")))
    key = ("-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes")
    openssl("req", "-x509", *key, "-keyout", "ca.key", "-out", "ca.pem", "-days", "2", "-subj", "/CN=Fuyo tests CA")
    openssl("req", *key, "-keyout", "sites.key", "-out", "sites.csr", "-subj", "/CN=sites.test")
    openssl("x509", "-req", "-in", "sites.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial",
            "-out", "sites.pem", "-days", "2", "-extfile", "sites.ext")
    for name in ("bad", "bad2"):  # bad2: the same site's certificate, changed
        openssl("req", "-x509", *key, "-keyout", f"{name}.key", "-out", f"{name}.pem", "-days", "2",
                "-subj", "/CN=bad.test", "-addext", "subjectAltName=DNS:bad.test")
    (folder / "nssdb").mkdir()
    subprocess.run(["certutil", "-N", "-d", f"sql:{folder}/nssdb", "--empty-password"], check=True, capture_output=True)
    subprocess.run(["certutil", "-A", "-d", f"sql:{folder}/nssdb", "-n", "Fuyo tests CA", "-t", "C,,", "-i", str(folder / "ca.pem")],
                   check=True, capture_output=True)
    (folder / "resolv.conf").write_text("nameserver 127.0.0.1\n")
    (folder / "nsswitch.conf").write_text("hosts: files dns\n")
    (folder / "hosts").write_text("127.0.0.1 localhost\n")
    (folder / "trusted").mkdir()
    (folder / "trusted" / "ca-certificates.crt").write_bytes((folder / "ca.pem").read_bytes())
    digest = subprocess.run(["openssl", "x509", "-hash", "-noout", "-in", "ca.pem"], cwd=folder, check=True,
                            capture_output=True, text=True).stdout.strip()
    (folder / "trusted" / f"{digest}.0").write_bytes((folder / "ca.pem").read_bytes())


class Request:
    def __init__(self, handler, scheme):
        self.scheme, self.method, self.headers = scheme, handler.command, handler.headers
        self.host = (handler.headers.get("Host") or "").split(":")[0]
        self.path, _, self.query = handler.path.partition("?")
        length = int(handler.headers.get("Content-Length") or 0)
        self.body = handler.rfile.read(length) if length else b""
        self.handler = handler

    def __repr__(self):
        return f"{self.method} {self.scheme}://{self.host}{self.path}{'?' + self.query if self.query else ''}"


class Handler(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".webm": "video/webm", ".mp4": "video/mp4"}

    def __init__(self, *args, net, scheme, **kwargs):
        self.net, self.scheme = net, scheme
        super().__init__(*args, directory=str(WWW), **kwargs)

    def log_message(self, *args):
        pass

    def answer(self):
        request = Request(self, self.scheme)
        self.net.requests.append(request)
        page = self.net.pages.get(request.host + request.path) or self.net.pages.get(request.path)
        if page is None:
            return False
        if callable(page):
            page = page(request)
            if page is None:  # it answered by itself
                self.close_connection = True
                return True
        status, headers, body = page
        self.send_response(status)
        headers = {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", **headers}
        for name, value in headers.items():
            for v in value if isinstance(value, list) else [value]:
                self.send_header(name, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if request.method != "HEAD":
            self.wfile.write(body)
        return True

    def do_GET(self):
        if not self.answer():
            super().do_GET()

    def do_HEAD(self):
        if not self.answer():
            super().do_HEAD()

    def do_POST(self):
        if not self.answer():
            self.send_error(404)

    do_OPTIONS = do_POST


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 64

    def handle_error(self, request, client_address):  # a page left, a load stopped
        pass


class Dns(socketserver.BaseRequestHandler):
    def handle(self):
        data, sock = self.request
        labels, at = [], 12
        while data[at]:
            labels.append(data[at + 1:at + 1 + data[at]].decode("latin1").lower())
            at += data[at] + 1
        name, kind = ".".join(labels), struct.unpack(">H", data[at + 1:at + 3])[0]
        ours = name == "test" or name.endswith(".test") or name == "localhost"
        if not ours:
            self.server.net.outside.append(name)
        address = ours and kind == 1 and not name.startswith("nowhere.")
        code = 0 if ours and not name.startswith("nowhere.") else 3
        head = data[:2] + struct.pack(">HHHHH", 0x8180 | code, 1, int(address), 0, 0)
        sock.sendto(head + data[12:at + 5] + (b"\xc0\x0c" + struct.pack(">HHIH", 1, 1, 0, 4) + b"\x7f\0\0\x01" if address else b""),
                    self.client_address)


class Net:
    def __init__(self, certs):
        self.requests, self.outside, self.pages = [], [], {}
        self.certs = certs
        self.servers = []
        dns = socketserver.ThreadingUDPServer(("127.0.0.1", 53), Dns)
        dns.net = self
        self.servers.append(dns)
        self.servers.append(Server(("127.0.0.1", 80), functools.partial(Handler, net=self, scheme="http")))
        secure = Server(("127.0.0.1", 443), functools.partial(Handler, net=self, scheme="https"))
        self.contexts = {}
        for name in ("sites", "bad", "bad2"):
            c = self.contexts[name] = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            c.load_cert_chain(certs / f"{name}.pem", certs / f"{name}.key")
        self.bad = "bad"  # bad.test's certificate: "bad" or "bad2"

        def by_name(sock, name, context):
            if name == "bad.test":
                sock.context = self.contexts[self.bad]
        self.contexts["sites"].sni_callback = by_name
        secure.socket = self.contexts["sites"].wrap_socket(secure.socket, server_side=True, do_handshake_on_connect=False)
        self.servers.append(secure)
        # The first tests' site: a port of its own on 127.0.0.1.
        self.servers.append(Server(("127.0.0.1", 0), functools.partial(Handler, net=self, scheme="http")))
        self.port = self.servers[-1].server_port
        for s in self.servers:
            threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()

    # --- what a test puts there
    def page(self, where, body="", status=200, **headers):
        """A page at "/path" (on every site) or "host/path"; headers: Content_Type="text/plain"."""
        if isinstance(body, str):
            body = body.encode()
        if "Content_Type" not in headers:
            body = b"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>" + body
        self.pages[where] = (status, {k.replace("_", "-"): v for k, v in headers.items()}, body)

    def answer(self, where, function):
        """function(request) -> (status, headers, body), or None once it answered by itself."""
        self.pages[where] = function

    def slow(self, where, seconds=20, first="", **headers):
        """A page (or file) that starts, then keeps its reader waiting."""
        def answer(request):
            h = request.handler
            h.send_response(200)
            for name, value in {"Content-Type": "text/html", **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
                h.send_header(name, value)
            h.end_headers()
            end = time.monotonic() + seconds
            try:
                h.wfile.write(first.encode() if isinstance(first, str) else first)
                while time.monotonic() < end:
                    h.wfile.write(b" " * 1024)
                    h.wfile.flush()
                    time.sleep(0.05)
            except (OSError, ValueError):  # the reader went
                self.left.append(request.path)
        self.pages[where] = answer

    left = []  # the slow pages whose reader went away

    def asked(self, path, host=None):
        """The requests for a path, oldest first."""
        return [r for r in list(self.requests) if r.path == path and host in (None, r.host)]


def wait_for_port(port, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            return
        except OSError:
            time.sleep(0.05)
    raise AssertionError(f"nothing listens on {port}")
