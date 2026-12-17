"""One device session and one serial transfer queue per desktop process."""

import json
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from uuid import uuid4

from . import storage
from .convert import convert, direction_for
from .device import KindleError, LinuxDevices


class Cancelled(Exception):
    pass


class NoSpace(Exception):
    pass


def stamp(row):
    return row.size, str(row.mtime_ns)


def matches(rows, books):
    """Match exact local paths, or verify identical archives after a move."""
    origins = {storage.path_key(path): path for path in rows}
    by_size = {}
    for path, row in rows.items():
        by_size.setdefault(row.size, []).append(path)
    hashes = {}
    result = []
    for book in books:
        item = dict(book, local="", updated=False)
        if book["managed"]:
            path = origins.get(book["origin"])
            direct = bool(path)
            if not path:
                candidates = []
                for other in by_size.get(book.get("source_size"), []):
                    if other not in hashes:
                        try:
                            hashes[other] = storage.digest(Path(other))
                        except OSError:
                            hashes[other] = None
                    if hashes[other] == book["source"]:
                        candidates.append(other)
                if len(candidates) == 1:
                    path = candidates[0]
            if path:
                item.update(
                    local=path,
                    updated=direct
                    and stamp(rows[path])
                    != (book.get("source_size"), book.get("mtime")),
                )
        result.append(item)
    return result


class Kindle:
    def __init__(self, folder, library, profile, devices=None, converter=convert):
        self.folder = folder
        self.library = library
        self.profile = profile
        self.devices = devices or LinuxDevices()
        self.convert = converter
        self.device = None
        self.available = []
        self.selected = ""
        self.error = ""
        self.free = 0
        self.books = []
        self.queue = []
        self.plan = None
        self.queue_device = ""
        self.lock = threading.RLock()
        self.cancelled = threading.Event()
        self.worker = None
        self.last_check = None
        self.active = None
        self.mutations = set()
        self.mutation_dir = None
        self.closing = False
        self.index_signature = None
        self._changed = False
        self.snapshot = folder / "last.json"
        try:
            cached = json.loads(self.snapshot.read_text())
            if isinstance(cached, list) and all(
                isinstance(b, dict) and "file" in b and "managed" in b for b in cached
            ):
                self.books = cached
        except (OSError, ValueError):
            pass

    @property
    def busy(self):
        return bool(self.worker and self.worker.is_alive())

    def protect(self, paths, directory=None):
        """Reserve ordinary archive mutations against the active conversion."""

        def decorate(fn):
            def run(cancel, progress):
                with self.lock:
                    self.mutations = {Path(p).resolve() for p in paths or []}
                    self.mutation_dir = (
                        Path(directory).resolve() if directory and not paths else None
                    )
                    if self.active and self._mutating(self.active):
                        self.mutations.clear()
                        self.mutation_dir = None
                        raise KindleError("This book is being sent to Kindle.")
                try:
                    return fn(cancel, progress)
                finally:
                    with self.lock:
                        self.mutations.clear()
                        self.mutation_dir = None

            return run

        return decorate

    def _mutating(self, source):
        return source in self.mutations or source.parent == self.mutation_dir

    def _journal(self):
        return self.folder / (self.device.id + ".pending")

    def _cache(self, books):
        self.books = books
        self.folder.mkdir(parents=True, exist_ok=True)
        temp = self.snapshot.with_suffix(".tmp")
        temp.write_text(json.dumps(books))
        temp.replace(self.snapshot)

    def _refresh(self):
        self.free = self.device.free()
        books = storage.inventory(self.device, self.folder / "covers", self.books)
        self._cache(matches(self.library(), books))

    def _require(self, key):
        if (
            not self.device
            or self.device.id != key
            or not self.device.documents.is_dir()
        ):
            raise KindleError("Reconnect the selected Kindle.")
        return self.device

    def state(self, force=False, select=None):
        with self.lock:
            if select is not None:
                if self.busy:
                    raise KindleError("Wait for the current transfer.")
                self.selected = select
                force = True
            if not self.busy and (
                force
                or self.last_check is None
                or time.monotonic() - self.last_check >= 3
            ):
                self.last_check = time.monotonic()
                try:
                    self.available = self.devices.discover()
                    ids = [key for key, _ in self.available]
                    if self.selected not in ids:
                        self.selected = ids[0] if len(ids) == 1 else ""
                    if not self.selected:
                        self.device = None
                    elif (
                        force
                        or self._changed
                        or not self.device
                        or self.device.id != self.selected
                    ):
                        self.device = self.devices.connect(self.selected)
                        storage.cleanup(self.device, self._journal())
                        self._refresh()
                        self._changed = False
                    elif self.books:
                        rows = self.library()
                        signature = [(p, stamp(r)) for p, r in rows.items()]
                        if signature != self.index_signature:
                            self.books = matches(rows, self.books)
                            self.index_signature = signature
                    self.error = ""
                except Exception as exc:
                    self.device = None
                    self.error = str(exc)
            return dict(
                devices=[dict(id=k, profile=p) for k, p in self.available],
                device=self.device.id if self.device else "",
                free=self.free,
                profile=self._profile(),
                books=self.books,
                error=self.error,
                busy=self.busy,
                queue=[dict(item) for item in self.queue],
                queueDevice=self.queue_device,
            )

    def _profile(self):
        override = self.profile()
        if override != "auto":
            return override
        return self.device.profile if self.device else ""

    def preview(self, key, paths):
        with self.lock:
            self._require(key)
            if self.busy or self.closing:
                raise KindleError("A transfer is in progress.")
            if not self._profile():
                raise KindleError("Choose a Kindle profile in Settings.")
            rows = self.library()
            if not paths or any(p not in rows for p in paths):
                raise KindleError("Select indexed volumes in your library.")
            self.books = matches(rows, self.books)
            selected = [rows[p] for p in dict.fromkeys(paths)]
            cbz = {
                Path(row.path).with_suffix("")
                for row in selected
                if row.path.lower().endswith(".cbz")
            }
            entries = []
            for row in selected:
                path = Path(row.path)
                target = storage.destination(row)
                linked = [b for b in self.books if b["local"] == row.path]
                old = linked[0] if len(linked) == 1 else None
                reason = ""
                if path.suffix.lower() == ".cbr" and path.with_suffix("") in cbz:
                    reason = "CBZ preferred"
                elif row.status == "failed":
                    reason = "Unreadable archive"
                elif len(linked) > 1 or any(
                    b["file"].casefold() == target.casefold() and b != old
                    for b in self.books
                ):
                    reason = "Filename or identity conflict"
                entries.append(
                    dict(
                        path=row.path,
                        title=path.name,
                        target=target,
                        skip=reason,
                        direction=direction_for(row),
                        previous=old,
                        stamp=stamp(row),
                    )
                )
            counts = Counter(e["target"].casefold() for e in entries if not e["skip"])
            for e in entries:
                if not e["skip"] and counts[e["target"].casefold()] > 1:
                    e["skip"] = "Filename conflict"
            self.plan = dict(
                token=uuid4().hex, device=key, profile=self._profile(), entries=entries
            )
            return self.plan

    def start(self, key, token, replace, direction):
        with self.lock:
            self._require(key)
            if (
                not self.plan
                or self.plan["token"] != token
                or self.plan["device"] != key
            ):
                raise KindleError("Review this transfer again.")
            if self.busy or self.closing:
                raise KindleError("Transfer queue unavailable.")
            self.queue_device = key
            self.queue = []
            for entry in self.plan["entries"]:
                reason = entry["skip"]
                if not reason and entry["previous"] and not replace:
                    reason = "Already on Kindle"
                self.queue.append(
                    dict(
                        **entry,
                        profile=self.plan["profile"],
                        reading=direction
                        if direction != "auto"
                        else entry["direction"],
                        state="Skipped" if reason else "Queued",
                        detail=reason,
                        progress=0,
                    )
                )
            self.plan = None
            self._launch()

    def _launch(self):
        self.cancelled.clear()
        self.worker = threading.Thread(target=self._run, name="Kindle transfers")
        self.worker.start()

    def retry(self, key, path=None):
        with self.lock:
            self._require(key)
            if key != self.queue_device or self.busy or self.closing:
                raise KindleError(
                    "Reconnect the original Kindle and wait for the queue."
                )
            for item in self.queue:
                if (not path or item["path"] == path) and item["state"] in (
                    "Cancelled",
                    "Failed",
                    "Paused",
                    "Interrupted",
                ):
                    item.update(state="Queued", detail="", progress=0, cancel=False)
            self._launch()

    def _run(self):
        for item in self.queue:
            if item["state"] != "Queued":
                continue
            try:
                self._transfer(item)
                item.update(state="Sent", progress=100)
            except Cancelled:
                item.update(state="Cancelled")
            except NoSpace:
                self._stop_batch(item, "Paused", "Free space on Kindle, then retry.")
                break
            except Exception as exc:
                if not self.device or not self.device.documents.is_dir():
                    self._stop_batch(item, "Interrupted", "Kindle disconnected.")
                    self.device = None
                    break
                item.update(state="Failed", detail=str(exc))
            finally:
                with self.lock:
                    self.active = None
        self.last_check = None

    def _stop_batch(self, current, state, detail):
        for item in self.queue:
            if item is current or item["state"] == "Queued":
                item.update(state=state, detail=detail)

    def _transfer(self, item):
        def progress(current, total):
            if self.cancelled.is_set() or item.get("cancel"):
                raise Cancelled()
            item["progress"] = int(80 * current / total)

        progress(0, 1)
        device = self._require(self.queue_device)
        if device.free() < 262144:
            raise NoSpace()
        path = Path(item["path"])
        with self.lock:
            if self._mutating(path.resolve()):
                raise KindleError("Book is being edited. Retry when saved.")
            self.active = path.resolve()
        row = self.library().get(str(path))

        def check():
            stat = path.stat()
            if (
                not row
                or stamp(row) != item["stamp"]
                or (stat.st_size, str(stat.st_mtime_ns)) != stamp(row)
            ):
                raise KindleError("Source changed. Review and send again.")

        check()
        item.update(state="Converting")
        with tempfile.TemporaryDirectory(prefix="manga-tagger-") as tmp:
            output = self.convert(
                row, Path(tmp), item["profile"], item["reading"], progress
            )
            progress(1, 1)
            check()
            if not self.library().get(str(path)):
                raise KindleError("Source is no longer in the library.")
            if device.free() < output.stat().st_size + 262144:
                raise NoSpace()
            item.update(state="Transferring", progress=85)
            if (self.queue_device, device.profile) not in self.devices.discover():
                raise KindleError("Kindle disconnected.")
            storage.install(device, row, output, item["previous"], self._journal())
            item["progress"] = 98
            self.free = device.free()
            # Refresh the inventory once the batch finishes, without touching editor state.
            self.selected = device.id
            self._changed = True

    def cancel(self, path=None):
        if not path:
            self.cancelled.set()
        for item in self.queue:
            if item["path"] == path:
                item["cancel"] = True

    def remove(self, key, ids):
        with self.lock:
            device = self._require(key)
            if self.busy:
                raise KindleError("Wait for device writes to finish.")
            selected = [book for book in self.books if book["id"] in ids]
            if (
                not ids
                or len(selected) != len(ids)
                or not all(b["managed"] for b in selected)
            ):
                raise KindleError("Select managed books only.")
            try:
                for book in selected:
                    storage.remove(device, book)
            finally:
                self._refresh()

    def eject(self, key):
        with self.lock:
            device = self._require(key)
            if self.busy:
                raise KindleError("Wait for transfers to finish.")
            device.eject()
            self.devices.ejected.add(key)
            self.device = None
            self.selected = ""
            self.last_check = None

    def shutdown(self):
        with self.lock:
            self.closing = True
            self.cancel()
        if self.worker:
            self.worker.join()
