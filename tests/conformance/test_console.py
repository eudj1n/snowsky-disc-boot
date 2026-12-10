"""console.py against a stand-in player: a pseudo-terminal whose other end runs each line it gets
in a shell and answers with its output and a "# " prompt, as the player's console does."""
import importlib.util
import os
from pathlib import Path
import select
import shutil
import subprocess
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('console_tool', ROOT/'console.py')
console = importlib.util.module_from_spec(spec)
spec.loader.exec_module(console)


class StandIn:
    """The player's end of the port: lines in, a shell's answers out."""

    def __init__(self, path):
        self.master, slave = os.openpty()
        self.port = os.ttyname(slave)
        self.slave = slave
        self.env = dict(os.environ, PATH=f'{path}:{os.environ["PATH"]}')
        self.stopped = False
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        buffer = b''
        while not self.stopped:
            try:
                chunk = os.read(self.master, 65536)
            except OSError:
                return
            buffer += chunk
            while b'\n' in buffer:
                line, buffer = buffer.split(b'\n', 1)
                line = line.rsplit(b'\x15', 1)[-1]       # Ctrl-U erases the line, as the tty's line discipline does
                if not line.strip():
                    os.write(self.master, b'# ')
                    continue
                buffer = self.execute(line, buffer)

    def execute(self, line, pending):
        """One line in a shell whose input is the port (as on the player: what the line reads, such as
        head -c, comes from what follows it) and whose output goes out as it comes. A line that reads no
        input (the protocol's only reader is head -c) leaves what follows it for the next lines, as the
        player's tty keeps it for its shell; a pipe would swallow it."""
        reads = b'head -c' in line
        process = subprocess.Popen(['sh', '-c', line.decode()], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, env=self.env)
        def out():
            for chunk in iter(lambda: process.stdout.read1(65536), b''):
                os.write(self.master, chunk.replace(b'\n', b'\r\n'))
        writer = threading.Thread(target=out)
        writer.start()
        def feed(data):
            try:
                process.stdin.write(data)
                process.stdin.flush()
            except (BrokenPipeError, ValueError):
                pass
        if pending and reads:
            feed(pending)
            pending = b''
        while process.poll() is None:
            ready, _, _ = select.select([self.master], [], [], 0.02)
            if ready:
                try:
                    data = os.read(self.master, 65536)
                except OSError:
                    break
                if reads:
                    feed(data)
                else:
                    pending += data
        try:
            process.stdin.close()
        except BrokenPipeError:
            pass
        writer.join()
        process.stdout.close()
        process.wait()
        os.write(self.master, b'# ')
        return pending

    def close(self):
        self.stopped = True
        os.close(self.slave)
        os.close(self.master)


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        tools = self.root/'bin'
        tools.mkdir()
        if not shutil.which('sha256sum'):
            (tools/'sha256sum').write_text('#!/bin/sh\nexec shasum -a 256 "$@"\n')
            (tools/'sha256sum').chmod(0o755)
        # The player's stty, as BusyBox's answers on the console's tty; the stand-in's input is a pipe.
        (tools/'stty').write_text('#!/bin/sh\n[ "$1" = -g ] && echo 500:5:bf:8a3b\nexit 0\n')
        (tools/'stty').chmod(0o755)
        self.tools = tools
        self.player = StandIn(tools)
        self.addCleanup(self.player.close)
        self.console = console.Console(self.player.port)
        self.addCleanup(self.console.close)

    def test_a_command_answers_with_its_output_and_status(self):
        self.assertEqual(self.console.run('echo hello; echo world'), ('hello\nworld', 0))
        self.assertEqual(self.console.run('false')[1], 1)
        self.assertEqual(self.console.run('printf "a b"'), ('a b', 0))

    def test_what_a_session_left_typed_is_erased_not_run(self):
        os.write(self.player.master, b'')
        self.console.write(']rm -rf /tmp/never')                # half a line from an earlier shell, no newline
        self.assertEqual(self.console.run('echo clean'), ('clean', 0))

    def test_it_never_reads_identity_or_secrets(self):
        for command in ('cat /usr/data/fiio/sn.txt', 'cat /sys/class/net/wlan0/address', 'cat /tmp/token', 'cat /dev/mtd6ro', 'dd if=/dev/mtd6 bs=64 count=1'):
            with self.subTest(command), self.assertRaisesRegex(console.ConsoleError, 'refused'):
                self.console.run(command)
        for name, command in console.FACTS.items():
            with self.subTest(name):
                self.assertIsNone(console.PRIVATE.search(command), 'the summary reads nothing private')

    def test_a_file_reaches_tmp_checked_by_its_digest(self):
        local = self.root/'tool'
        # Every byte value, newlines, Ctrl-U, Ctrl-C and Ctrl-D among them: raw, nothing is taken as a key.
        local.write_bytes(bytes(range(256)) * 4 + os.urandom(300000))
        remote = f'/tmp/disc-console-test-{os.getpid()}'
        self.addCleanup(lambda: Path(remote).unlink(missing_ok=True))
        sent = self.console.send(local, remote)
        self.assertEqual(Path(remote).read_bytes(), local.read_bytes())
        self.assertEqual(sent['bytes'], 301024)
        self.assertFalse(Path(remote + '.part').exists())
        self.assertEqual(self.console.run('echo after'), ('after', 0), 'the console answers as before')
        with self.assertRaisesRegex(console.ConsoleError, 'under /tmp/ only'):
            self.console.send(local, '/usr/data/tool')
        with self.assertRaisesRegex(console.ConsoleError, 'under /tmp/ only'):
            self.console.send(local, "/tmp/a'; rm -rf /")

    def test_a_tty_that_cannot_be_set_raw_takes_base64_lines(self):
        (self.tools/'stty').write_text('#!/bin/sh\nexit 1\n')
        local = self.root/'tool'
        local.write_bytes(os.urandom(20000))
        remote = f'/tmp/disc-console-b64-{os.getpid()}'
        self.addCleanup(lambda: Path(remote).unlink(missing_ok=True))
        self.assertEqual(self.console.send(local, remote)['bytes'], 20000)
        self.assertEqual(Path(remote).read_bytes(), local.read_bytes())
        self.assertFalse(Path(remote + '.b64').exists())
        self.assertFalse(Path(remote + '.part').exists())


if __name__ == '__main__':
    unittest.main()
