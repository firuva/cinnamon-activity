import json
import os
import socket
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import presence
from discord_link import Presence


def receive(f):
    op, size = struct.unpack('<II', f.read(8))
    return json.loads(f.read(size))


def send(conn, data):
    body = json.dumps(data).encode()
    conn.sendall(struct.pack('<II', 1, len(body))+body)


class Recovery(unittest.TestCase):
    def test_frozen_then_restarted(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, XDG_RUNTIME_DIR=root), \
                socket.socket(socket.AF_UNIX) as server, patch.object(Presence,'timeout',0.25):
            server.bind(root+'/discord-ipc-0')
            server.listen()
            server.settimeout(5)
            stop = threading.Event()
            class Tray:
                restart_requested = False
                def __init__(self, enabled, event, cfg):
                    self.event = event
                    cfg.data.update(stats=False, afk=False, media=False, hidden='')
                    cfg.private = False
                def start(self):
                    self.event.is_set = stop.is_set
                def stop(self):
                    pass
            with patch.object(presence,'TrayController',Tray), patch.object(presence,'active_app',return_value=presence.ActiveApp('Firefox','firefox')):
                t = threading.Thread(target=presence.run,daemon=True)
                t.start()
                try:
                    with server.accept()[0] as stalled:
                        stalled.settimeout(3)
                        with stalled.makefile('rb') as f:
                            receive(f)
                            self.assertEqual(f.read(1), b'')
                    for i in range(2):
                        with server.accept()[0] as conn, conn.makefile('rb') as f:
                            conn.settimeout(3)
                            receive(f)
                            send(conn,{'evt':'READY'})
                            cmd = receive(f)
                            self.assertIn('Firefox',cmd['args']['activity']['details'])
                            send(conn,{'evt':None,'nonce':cmd['nonce']})
                finally:
                    stop.set()
                    t.join(4)
                self.assertFalse(t.is_alive())
