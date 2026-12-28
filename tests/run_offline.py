"""Run all unittest cases in a Linux sandbox without IP sockets.

The WeChat JS uses a fixture DOM. The real HTTP client, server,
thread limits, deadlines, handlers and response parsing run over socket pairs.
"""
import asyncio
import itertools
import os
from pathlib import Path
import queue
import select
import socket
import socketserver
import sys
import unittest
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
servers = {}
ports = itertools.count(12000)


class Endpoint(socket.socket):
    def recv(self, *args):
        try:
            return super().recv(*args)
        except OSError:
            if getattr(self, "disconnected", False):
                return b""
            raise

    def sendall(self, data, flags=0):
        assert not flags
        view = memoryview(data)
        while view:
            if not select.select([], [self], [], self.gettimeout())[1]:
                raise socket.timeout()
            view = view[os.write(self.fileno(), view):]

    def shutdown(self, how):
        # Unblock a pending read even on hosts that prohibit shutdown(2).
        if how == socket.SHUT_RDWR:
            self.peer.disconnected = True
            self.peer.close()
        elif how == socket.SHUT_WR and self.fileno() >= 0:
            # An early 4xx can race the client's second write. Drain outstanding
            # request bytes before closing the pair (no half-close in this sandbox).
            for _ in range(4):
                if not select.select([self], [], [], 0.025)[0] or not self.recv(65536):
                    break
        self.close()

    def setsockopt(self, level, optname, value):
        if level != socket.IPPROTO_TCP:
            super().setsockopt(level, optname, value)


def connect(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, **kwargs):
    if address not in servers or source_address:
        raise OSError("Offline suite only connects to its own local HTTP servers")
    a, b = socket.socketpair()
    client = Endpoint(socket.AF_UNIX, socket.SOCK_STREAM, 0, fileno=a.detach())
    server = Endpoint(socket.AF_UNIX, socket.SOCK_STREAM, 0, fileno=b.detach())
    server.peer = client
    if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
        client.settimeout(timeout)
    listener = servers[address]
    listener.pending.put(server)
    os.write(listener.notify, b'x')
    return client


def init(self, address, handler, bind_and_activate=True):
    assert address == ('127.0.0.1', 0) and bind_and_activate
    self.server_name, self.server_port = address[0], next(ports)
    socketserver.BaseServer.__init__(self, (self.server_name, self.server_port), handler)
    self.pending = queue.Queue()
    self.signal, self.notify = os.pipe()
    servers[self.server_address] = self


def accept(self):
    os.read(self.signal, 1)
    return self.pending.get(), self.server_address


def close(self):
    if servers.pop(self.server_address, None):
        os.close(self.notify)
        os.close(self.signal)


def wake(self):
    # SelectorEventLoop normally signals this same local pipe using send().
    if self._csock:
        try:
            os.write(self._csock.fileno(), b'\0')
        except OSError:
            pass


if __name__ == '__main__':
    print("Offline transport: local socket pairs. WeChat JS: Node with a fixture DOM.", flush=True)
    os.environ["XR_TEST_DOM"] = "node"
    asyncio.SelectorEventLoop._write_to_self = wake
    socket.create_connection = connect
    ThreadingHTTPServer.__init__ = init
    ThreadingHTTPServer.get_request = accept
    ThreadingHTTPServer.fileno = lambda self: self.signal
    ThreadingHTTPServer.server_close = close
    if "-v" not in sys.argv:
        from loguru import logger
        logger.remove()
        logger.add(lambda message: sys.stderr.write(str(message)), level="ERROR")
    suite = unittest.defaultTestLoader.discover(str(ROOT / 'tests'))
    suite.addTests(unittest.TestLoader().discover(str(ROOT / "skills/link-reader/tests")))
    result = unittest.TextTestRunner(buffer=True, verbosity=2 if '-v' in sys.argv else 1).run(suite)
    print(f"{result.testsRun} run, {len(result.failures)} failures, {len(result.errors)} errors, "
          f"{len(result.skipped)} skipped")
    sys.exit(not result.wasSuccessful() or bool(result.skipped) or result.testsRun == 0)
