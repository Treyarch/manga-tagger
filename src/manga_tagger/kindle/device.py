"""Linux volume discovery. Only Amazon USB devices are eligible."""

import hashlib
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


class KindleError(Exception):
    pass


# Three-character model codes from KindleTool's kindle_tool.h.
MODEL_CODES = {
    "basic": "3L5 3L6 3L4 3L3 A89 3L2 3KM 25T 23A 2AQ 2AP 1XH 22C",
    "paperwhite": "349 346 33X 33W 3HA 3H5 3H3 3H8 3J5 3JS",
    "scribe": "27J 2BL 263 227 2BM 23L 23M 270 3V0 3V1 3X5 3UV 3X4 3X3 41E 41D",
    "colorsoft": "3H9 3H4 3HB 3H6 3H2 34X 3H7 3JT 3J6 456 455 4EP",
}


@dataclass(frozen=True)
class Device:
    id: str
    profile: str
    documents: Path
    uri: str = ""

    def free(self):
        return shutil.disk_usage(self.documents).free

    def eject(self):
        command("gio", "mount", "-u", self.uri)


def command(*args):
    try:
        return subprocess.run(
            args,
            text=True,
            capture_output=True,
            check=True,
            timeout=20,
            env={**os.environ, "LC_ALL": "C"},
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise KindleError(
            f"{args[0]} could not access the Kindle. Check USB and GVfs support."
        ) from exc


def usb_info(node):
    props = dict(
        line.split("=", 1)
        for line in command(
            "udevadm", "info", "--query=property", "--name", node
        ).splitlines()
        if "=" in line
    )
    return props


def volumes(listing):
    for block in re.split(r"(?m)^\s*Volume\(\d+\): ", listing)[1:]:
        name = block.splitlines()[0]
        node = re.search(r"unix-device: '(/dev/[^']+)'", block)
        if not node or (
            "kindle" not in name.lower() and not node[1].startswith("/dev/sd")
        ):
            continue
        props = usb_info(node[1])
        serial = props.get("ID_USB_SERIAL_SHORT") or props.get("ID_SERIAL_SHORT", "")
        model = props.get("ID_USB_MODEL", props.get("ID_MODEL", ""))
        if "kindle" not in (name + " " + model).lower():
            continue
        if (
            not serial
            or props.get("ID_USB_VENDOR_ID", props.get("ID_VENDOR_ID")) != "1949"
        ):
            continue
        key = hashlib.sha256(serial.encode()).hexdigest()[:20]
        profile = next(
            (p for p, codes in MODEL_CODES.items() if serial[3:6] in codes.split()), ""
        )
        root = re.search(r"activation_root=(mtp://\S+)", block)
        mounted = re.search(r"Mount\(\d+\): .*? -> (file://\S+)", block)
        yield (
            key,
            profile,
            node[1],
            root[1] if root else "",
            mounted[1] if mounted else "",
        )


class LinuxDevices:
    def __init__(self):
        self.ejected = set()

    def discover(self):
        if sys.platform != "linux":
            return []
        found = list(volumes(command("gio", "mount", "-li")))
        self.ejected.intersection_update(key for key, *_ in found)
        return [(key, profile) for key, profile, *_ in found if key not in self.ejected]

    def connect(self, key):
        from gi.repository import Gio

        for identity, profile, node, mtp, mounted in volumes(
            command("gio", "mount", "-li")
        ):
            if key != identity or key in self.ejected:
                continue
            if mtp:
                root = Gio.File.new_for_uri(mtp)
                try:
                    root.find_enclosing_mount()
                except Exception:
                    command("gio", "mount", mtp)
                path = root.get_path()
                if not path:
                    raise KindleError("Install gvfs-mtp with GVfs FUSE support.")
                candidates = [
                    p / "documents" for p in Path(path).iterdir() if not p.is_symlink()
                ]
            else:
                if not mounted:
                    command("gio", "mount", "-d", node)
                    return self._mounted(key)
                path = Gio.File.new_for_uri(mounted).get_path()
                candidates = [Path(path) / "documents"]
            folders = [p for p in candidates if p.is_dir() and not p.is_symlink()]
            if len(folders) != 1:
                raise KindleError(
                    "Could not identify a unique Kindle documents folder."
                )
            return Device(key, profile, folders[0], mtp or mounted)
        raise KindleError("Kindle disconnected.")

    def _mounted(self, key):
        if any(
            identifier == key and mounted
            for identifier, *_, mounted in volumes(command("gio", "mount", "-li"))
        ):
            return self.connect(key)
        raise KindleError("Kindle storage did not mount.")
