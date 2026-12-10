"""One program at a time on the player: the run-lock diskOS's installer and discfw's flasher take.

Both lock the fixed path /tmp/diskos-installer.lock with flock (a fixed absolute path, not $TMPDIR,
which differs between users and sudo); diskOS on Windows takes a global mutex instead, a host this
installer does not run on. Taking the same lock keeps two of them from driving USB Boot or the
console of one player at once. The lock is advisory and goes with the process.
"""
import fcntl
import os
import stat

PATH = '/tmp/diskos-installer.lock'
BUSY = ('Another installer is using the player (diskOS\'s installer, discfw\'s flasher or a second run '
        'of this one). Close it and start again.')


class Busy(Exception):
    pass


class RunLock:
    def __init__(self, path=None):
        self.path = path or PATH
        self.fd = None

    def __enter__(self):
        flags = os.O_CREAT | os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_CLOEXEC', 0)
        try:
            fd = os.open(self.path, flags, 0o644)
        except OSError as e:
            raise Busy(f'The run-lock {self.path} cannot be opened ({e.strerror}); if it is a link, remove it.') from None
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise Busy(f'The run-lock {self.path} is not a regular file; remove it.')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            raise Busy(BUSY) from None
        self.fd = fd
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)       # closing the descriptor releases the flock
            self.fd = None
        return False
