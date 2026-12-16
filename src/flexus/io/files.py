"""Writing a file so that a failure leaves the old one as it was.

The data goes to a temporary file beside the target, which then replaces the target in one
step. If anything fails, the target is untouched and the temporary file is removed, and
two writers at once each leave a whole file, never a mix of both. A link at the target is
replaced, not written through. A target that can't be written to, such as a read-only
file, is refused, as writing it in place would be, rather than replaced.
"""

from __future__ import annotations

import errno
import os
import secrets
import shutil
from pathlib import Path


def write_atomically(path, data):
    """Write the bytes ``data`` to the file ``path`` in one step."""
    path = Path(path)
    if path.exists() and not os.access(path, os.W_OK):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(path))
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        with open(temporary, "xb") as fh:  # created like any new file, with its permissions
            fh.write(data)
        if path.is_file():
            shutil.copymode(path, temporary)  # keep the old file's permissions
        os.replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
