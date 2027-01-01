"""Bound the full Discord handshake and watch the live Unix socket."""
import asyncio
import json
import os
import select
import struct
from pathlib import Path
from pypresence import Presence as Client


class Presence(Client):
    timeout = 2.5

    def connect(self):
        # Library discovery does a blocking probe, including on stale sockets.
        root = Path(os.getenv('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')
        for folder in (root, root/'app/com.discordapp.Discord', root/'snap.discord',
                       root/'app/com.discordapp.DiscordCanary', Path('/tmp')):
            for path in sorted(folder.glob('discord-ipc-[0-9]')):
                try:
                    st = path.stat()
                    if not path.is_socket() or st.st_uid != os.getuid():
                        continue
                    self.path, self.inode = path, st.st_ino
                    self.loop.run_until_complete(asyncio.wait_for(self.ready(), self.timeout))
                    return
                except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError, ValueError):
                    self.drop()
        raise ConnectionError('Discord not ready')

    async def ready(self):
        await self.create_reader_writer(str(self.path))
        self.send_data(0, {'v': 1, 'client_id': self.client_id})
        packet = await self.frame()
        user = (packet.get('data') or {}).get('user') or {}
        self.profile = {k:user.get(k) for k in ('username','global_name','id','avatar','discriminator')}
        if packet.get('evt') != 'READY':
            raise ConnectionError('No READY')

    async def frame(self):
        while True:
            op, size = struct.unpack('<II', await self.sock_reader.readexactly(8))
            if size > 8*1024*1024 or op not in (1,3,4):
                raise ConnectionError('Discord disconnected')
            data = json.loads(await self.sock_reader.readexactly(size))
            if op == 3:
                self.send_data(4, data)
            elif op == 1:
                if data.get('evt') == 'ERROR':
                    raise ConnectionError('Discord rejected activity')
                return data

    async def read_output(self):
        return await asyncio.wait_for(self.frame(), self.timeout)

    def disconnected(self):
        try:
            if self.path.stat().st_ino != self.inode or self.sock_reader.at_eof():
                return True
            poll = select.poll()
            poll.register(self.sock_writer.get_extra_info('socket'), select.POLLHUP | select.POLLERR | select.POLLRDHUP)
            return bool(poll.poll(0))
        except (ValueError, OSError, AttributeError):
            return True

    def drop(self):
        if self.sock_writer is not None:
            self.sock_writer.transport.abort()
            self.loop.run_until_complete(asyncio.sleep(0))
            self.sock_writer = None

    def close(self):
        try:
            self.drop()
        finally:
            self.loop.close()
