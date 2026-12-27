"""写 T243 时试的：requests.Session.close() 以后还能不能接着用、会不会换新连接。
只连本机 127.0.0.1 上自己起的小服务，不出网。"""
import fcntl
import http.server
import socket
import struct
import threading

import requests

def loopback_up():
    """断网的名字空间里回环口默认是关的，先打开（只动这个临时名字空间）。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    request = struct.pack("16sH14s", b"lo", 0, b"")
    flags = struct.unpack("16sH14s", fcntl.ioctl(sock, 0x8913, request))[1]
    fcntl.ioctl(sock, 0x8914, struct.pack("16sH14s", b"lo", flags | 1, b""))
    sock.close()


loopback_up()
ports = []


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        ports.append(self.client_address[1])
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_address[1]}/"
session = requests.Session()
session.trust_env = False
for step in ("first", "second"):
    assert session.get(url, timeout=5).text == "ok"
session.close()
for step in ("after-close-1", "after-close-2"):
    assert session.get(url, timeout=5).text == "ok"
server.shutdown()
print("requests", requests.__version__)
print("同一条连接复用（第 1、2 次端口相同）:", ports[0] == ports[1])
print("close 以后换了新连接（第 3 次端口不同）:", ports[2] != ports[1])
print("新连接接着复用（第 3、4 次端口相同）:", ports[2] == ports[3])
