"""Device inventory, per-book manifest records and verified USB writes."""

import base64
import hashlib
import json
import re
import shutil
from pathlib import Path
from uuid import uuid4

from .convert import safe_name, title_for
from .device import KindleError

FORMATS = {
    ".kfx",
    ".azw",
    ".azw1",
    ".azw3",
    ".azw4",
    ".mobi",
    ".prc",
    ".pdf",
    ".txt",
    ".epub",
}
MANAGED = "Manga Tagger"
_STAGE_NAME = re.compile(r"\.mt-[a-f0-9]{32}\.(?:part|json|kfx)")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def path_key(path):
    return hashlib.sha256(str(path).encode()).hexdigest()


def destination(row):
    folder = safe_name(row.series.strip() or Path(row.path).parent.name)
    return f"{MANAGED}/{folder}/{title_for(row)}.kfx"


def confined(device, relative):
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise KindleError("Invalid Kindle path.")
    root = device.documents
    if not root.is_dir() or root.is_symlink():
        raise KindleError("Kindle disconnected.")
    target = root
    for part in path.parts:
        target = target / part
        if target.is_symlink():
            raise KindleError("Kindle links are not supported.")
    return target


def record_path(path):
    return path.with_suffix(".kfx.json")


def read_record(device, path, cached=None):
    """Treat missing, inconsistent or altered records as unowned."""
    relative = path.relative_to(device.documents)
    if (
        len(relative.parts) != 3
        or relative.parts[0] != MANAGED
        or path.suffix != ".kfx"
    ):
        return None
    record = record_path(path)
    if record.is_symlink() or not record.is_file() or record.stat().st_size > 256000:
        return None
    try:
        data = json.loads(record.read_bytes())
        if not isinstance(data, dict) or data.get("version") != 1:
            return None
        if data.get("file") != str(relative) or data.get("device") != device.id:
            return None
        for key in (
            "id",
            "sha",
            "source",
            "origin",
            "title",
            "series",
            "number",
            "cover",
            "file",
        ):
            if not isinstance(data.get(key), str):
                return None
        stat = path.stat()
        if (
            not re.fullmatch(r"[a-f0-9]{32}", data["id"])
            or data.get("size") != stat.st_size
            or type(data.get("source_size")) is not int
            or not isinstance(data.get("mtime"), str)
            or not all(
                re.fullmatch(r"[a-f0-9]{64}", data[k])
                for k in ("sha", "source", "origin")
            )
        ):
            return None
        # A previous readback can speed up display. Mutations always rehash.
        if (
            not cached
            or cached.get("modified") != str(stat.st_mtime_ns)
            or cached.get("sha") != data["sha"]
        ) and digest(path) != data["sha"]:
            return None
        data["modified"] = str(stat.st_mtime_ns)
        return data
    except (ValueError, UnicodeError):
        return None


def inventory(device, cache, previous=()):
    known = {b["file"]: b for b in previous if b.get("device") == device.id}
    books = []
    cache.mkdir(parents=True, exist_ok=True)
    for path in device.documents.rglob("*"):
        if (
            path.suffix.lower() not in FORMATS
            or _STAGE_NAME.fullmatch(path.name)
            or path.is_symlink()
            or not path.is_file()
        ):
            continue
        rel = str(path.relative_to(device.documents))
        data = read_record(device, path, known.get(rel))
        book = {
            "file": rel,
            "title": path.stem,
            "series": "",
            "number": "",
            "size": path.stat().st_size,
            "managed": False,
            "id": path_key(rel),
            "cover": "",
        }
        if data:
            cover = data.pop("cover")
            key = path_key(data["sha"])
            try:
                image = base64.b64decode(cover, validate=True)
                if image.startswith(b"\xff\xd8") and not (cache / key).exists():
                    (cache / key).write_bytes(image)
            except ValueError:
                pass
            book.update(data, managed=True, cover=key if (cache / key).exists() else "")
        books.append(book)
    return sorted(books, key=lambda b: b["file"].casefold())


def verified(device, book):
    target = confined(device, book["file"])
    record = read_record(device, target)
    if not record or (record["id"], record["sha"]) != (book["id"], book.get("sha")):
        raise KindleError("Book or manifest changed. Refresh the Kindle library.")
    return target


def remove(device, book):
    target = verified(device, book)
    target.unlink()
    record_path(target).unlink()


def copy_new(device, source, target):
    """Use GVfs's native upload on MTP. Never open an existing file for writing."""
    if device.uri.startswith("mtp:"):
        from gi.repository import Gio

        root = Gio.File.new_for_uri(device.uri)
        relative = target.relative_to(Path(root.get_path()))
        Gio.File.new_for_path(str(source)).copy(
            root.resolve_relative_path(str(relative)), Gio.FileCopyFlags.NONE
        )
    else:
        with target.open("xb") as out, source.open("rb") as stream:
            shutil.copyfileobj(stream, out, length=1024 * 1024)


def move_new(device, source, target):
    if target.exists() or target.is_symlink():
        raise KindleError("Destination already exists.")
    if device.uri.startswith("mtp:"):
        from gi.repository import Gio

        root = Gio.File.new_for_uri(device.uri)

        def file(path):
            return root.resolve_relative_path(str(path.relative_to(root.get_path())))

        file(source).move(file(target), Gio.FileCopyFlags.NONE)
    else:
        source.rename(target)


def cleanup(device, journal):
    """Only clean up random staging names recorded locally for this device."""
    if not journal.exists():
        return
    pending = json.loads(journal.read_text())
    target = confined(device, pending["target"])
    # GVfs may resolve a stale staging path to the renamed object. Only
    # unlink names still enumerated by the device, never probe old aliases.
    if target.parent.is_dir():
        staged = set(pending["stages"])
        for stage in target.parent.iterdir():
            if (
                stage != target
                and _STAGE_NAME.fullmatch(stage.name)
                and str(stage.relative_to(device.documents)) in staged
                and not stage.is_symlink()
            ):
                stage.unlink(missing_ok=True)
    # A disconnect after the manifest was published but before the book
    # arrived must not block a retry. Only remove our exact orphan record.
    record = record_path(target)
    if (
        not target.exists()
        and not record.is_symlink()
        and record.is_file()
        and digest(record) == pending["record"]
    ):
        record.unlink()
    journal.unlink()


def install(device, row, output, previous, journal):
    """Publish a verified new pair before retiring a previous pair."""
    target = confined(device, destination(row))
    if previous:
        old = verified(device, previous)
        if old == target:
            target = target.with_stem(f"{target.stem} ({uuid4().hex[:8]})")
    if (
        target.exists()
        or record_path(target).exists()
        or record_path(target).is_symlink()
    ):
        raise KindleError("Filename conflict. Existing files were kept.")
    target.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "version": 1,
        "device": device.id,
        "id": uuid4().hex,
        "file": str(target.relative_to(device.documents)),
        "title": title_for(row),
        "series": row.series,
        "number": row.number,
        "sha": digest(output),
        "size": output.stat().st_size,
        "source": digest(Path(row.path)),
        "origin": path_key(row.path),
        "source_size": row.size,
        "mtime": str(row.mtime_ns),
        "cover": base64.b64encode((output.parent / "cover.jpg").read_bytes()).decode(),
    }
    manifest = output.parent / "manifest.json"
    manifest.write_text(json.dumps(record))
    # Kindle MTP rejects renaming an object to a different file type.
    files = ((manifest, record_path(target)), (output, target))
    stages = [
        dst.with_name(
            f".mt-{uuid4().hex}"
            + (dst.suffix if device.uri.startswith("mtp:") else ".part")
        )
        for _, dst in files
    ]
    pending = {
        "target": record["file"],
        "record": digest(manifest),
        "stages": [str(p.relative_to(device.documents)) for p in stages],
    }
    temp = journal.with_suffix(".tmp")
    temp.write_text(json.dumps(pending))
    temp.replace(journal)
    try:
        # Publish the manifest first. The reader never sees an unrecorded
        # partial KFX, and the original pair remains valid on failure.
        for (src, dst), stage in zip(files, stages, strict=True):
            copy_new(device, src, stage)
            move_new(device, stage, dst)
        verified(device, record)
        if previous:
            remove(device, previous)
    except Exception:
        if device.documents.is_dir():
            cleanup(device, journal)
        raise
    journal.unlink()
    return record
