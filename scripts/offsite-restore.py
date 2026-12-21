#!/usr/bin/env python3
"""Open an off-site SirisOS backup on any computer (12.64), for when the server is gone.

    pip install cryptography
    python3 offsite-restore.py sirisos-20261222-030000-nightly.tar.gz.enc

Download the newest file from your storage first. It asks for the passphrase (SIRISOS_OFFSITE_PASSPHRASE) and writes the
.tar.gz beside it. Put that in a new SirisOS's backups folder, and restore it from Server, Status. This file needs nothing
else from SirisOS on purpose.
"""

import getpass
import struct
import sys
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].endswith(".enc"):
        sys.exit("Usage: offsite-restore.py <backup>.tar.gz.enc")
    source = Path(sys.argv[1])
    target = source.with_suffix("")
    if target.exists():
        sys.exit(f"{target} is already there; move it first.")
    phrase = getpass.getpass("Passphrase: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
    part = target.with_name(target.name + ".part")
    try:
        with source.open("rb") as f, part.open("wb") as out:
            if f.read(8) != b"SIRISBK1":
                sys.exit("That isn't a SirisOS off-site backup.")
            aes = AESGCM(Scrypt(salt=f.read(16), length=32, n=2**15, r=8, p=1).derive(phrase.encode()))
            i = 0
            while True:
                head = f.read(4)
                if len(head) < 4:
                    sys.exit("The backup is cut short.")
                (word,) = struct.unpack(">I", head)
                out.write(aes.decrypt(i.to_bytes(12, "big"), f.read(word & 0x7FFFFFFF), head))
                if word & 0x80000000:
                    break
                i += 1
        part.replace(target)
    except InvalidTag:
        sys.exit("It couldn't be decrypted: the passphrase is different, or the file is damaged.")
    finally:
        part.unlink(missing_ok=True)
    print(f"Wrote {target}")


if __name__ == "__main__":
    main()
