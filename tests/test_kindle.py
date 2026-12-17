"""Synthetic archives and directory-backed Kindles only."""

import threading
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from manga_tagger.api import create_app
from manga_tagger.config import (
    AppConfig,
    ConfigError,
    apply_put,
    load_config,
    save_config,
)
from manga_tagger.index import list_volumes, scan
from manga_tagger.jobs import JobRunner
from manga_tagger.kindle import device, storage
from manga_tagger.kindle.convert import direction_for, normalized_pages, prepare
from manga_tagger.kindle.device import Device, KindleError
from manga_tagger.kindle.service import Kindle


def archive(path, number="1"):
    path.parent.mkdir(exist_ok=True)
    stream = BytesIO()
    Image.new("RGB", (48, 72), "red").save(stream, "PNG")
    with ZipFile(path, "w") as z:
        z.writestr("page.png", stream.getvalue())
        z.writestr(
            "ComicInfo.xml",
            f"<ComicInfo><Series>Blue</Series><Number>{number}</Number></ComicInfo>",
        )
    return path


def fake(row, folder, profile, direction, progress):
    progress(1, 1)
    output = folder / "test.kfx"
    output.write_bytes(b"CONT" + row.name.encode())
    (folder / "cover.jpg").write_bytes(b"\xff\xd8fake")
    return output


class Devices:
    def __init__(self, tmp):
        self.documents = tmp / "documents"
        self.documents.mkdir()
        self.connected = True
        self.ejected = set()
        self.device = Device("reader", "basic", self.documents)

    def discover(self):
        return [("reader", "basic")] if self.connected and not self.ejected else []

    def connect(self, key):
        assert key == "reader"
        return self.device


@pytest.fixture
def service(tmp_path):
    source = archive(tmp_path / "local" / "Blue 1.cbz")
    db = tmp_path / "test.db"
    scan(db, tmp_path / "thumbs", [source.parent])
    rows = {r.path: r for r in list_volumes(db)}
    app = Kindle(
        tmp_path / "state", lambda: rows, lambda: "auto", Devices(tmp_path), fake
    )
    assert app.state()["device"] == "reader"
    yield app
    app.shutdown()


def send(app, replace=False):
    plan = app.preview("reader", list(app.library()))
    app.start("reader", plan["token"], replace, "auto")
    app.worker.join(5)
    assert not app.busy
    return app.state(force=True)


def test_full_session_and_offline_inventory(service):
    source = Path(next(iter(service.library())))
    before = source.read_bytes()
    state = send(service)
    assert state["queue"][0]["state"] == "Sent"
    (book,) = state["books"]
    assert book["file"] == "Manga Tagger/Blue/Blue v01.kfx"
    assert book["local"] == str(source) and not book["updated"]
    assert (service.folder / "covers" / book["cover"]).is_file()
    assert send(service)["queue"][0]["state"] == "Skipped"
    service.devices.connected = False
    offline = service.state(force=True)
    assert not offline["device"] and offline["books"] == [book]
    with pytest.raises(KindleError):
        service.remove("reader", [book["id"]])
    service.devices.connected = True
    assert service.state(force=True)["books"] == [book]
    service.remove("reader", [book["id"]])
    assert service.books == []
    assert source.read_bytes() == before


@pytest.mark.parametrize("damage", ["missing", "json", "file", "foreign"])
def test_protect_non_managed(service, damage):
    (book,) = send(service)["books"]
    target = service.device.documents / book["file"]
    record = storage.record_path(target)
    if damage == "missing":
        record.unlink()
    elif damage == "json":
        record.write_text("{")
    elif damage == "file":
        target.write_bytes(b"x" * target.stat().st_size)
    else:
        record.write_text(record.read_text().replace("reader", "wrong"))
    with pytest.raises(KindleError):
        service.remove("reader", [book["id"]])
    assert target.exists() and not service.books[0]["managed"]
    assert send(service, True)["queue"][0]["state"] == "Skipped"


def test_replacement_retains_original_on_error(service, monkeypatch):
    (book,) = send(service)["books"]
    original = service.device.documents / book["file"]
    before = original.read_bytes()

    def fail(*args):
        raise OSError("USB error")

    monkeypatch.setattr(storage, "copy_new", fail)
    assert send(service, True)["queue"][0]["state"] == "Failed"
    assert (
        original.read_bytes() == before
        and storage.verified(service.device, book) == original
    )


def test_update_and_rename(service):
    (first,) = send(service)["books"]
    rows = service.library()
    path, row = rows.popitem()
    renamed = Path(path).with_name("New name.cbz")
    Path(path).rename(renamed)
    rows[str(renamed)] = replace(row, path=str(renamed))
    assert service.state(force=True)["books"][0]["local"] == str(renamed)
    updated = send(service, True)
    assert updated["queue"][0]["state"] == "Sent"
    (book,) = updated["books"]
    assert book["id"] != first["id"]
    assert not (service.device.documents / first["file"]).exists()
    rows[str(renamed)] = replace(rows[str(renamed)], mtime_ns=row.mtime_ns + 10)
    assert service.state(force=True)["books"][0]["updated"]


def test_changed_source_requires_review(service):
    Path(next(iter(service.library()))).write_bytes(b"new")
    status = send(service)
    assert "changed" in status["queue"][0]["detail"]
    assert status["books"] == []


def test_duplicate_and_conflict_preview(service):
    rows = service.library()
    row = next(iter(rows.values()))
    sibling = str(Path(row.path).with_suffix(".cbr"))
    rows[sibling] = replace(row, path=sibling)
    preview = service.preview("reader", list(rows))
    assert [i["skip"] for i in preview["entries"]] == ["", "CBZ preferred"]
    rows["second"] = replace(row, path="second")
    assert (
        service.preview("reader", list(rows))["entries"][0]["skip"]
        == "Filename conflict"
    )
    with pytest.raises(KindleError):
        service.preview("reader", ["/other/book.cbz"])


def test_low_space_retry(service, monkeypatch):
    monkeypatch.setattr(Device, "free", lambda self: 1)
    assert send(service)["queue"][0]["state"] == "Paused"
    monkeypatch.undo()
    service.retry("reader")
    service.worker.join(5)
    assert service.queue[0]["state"] == "Sent"


def test_cancel_and_source_reservation(service):
    started = threading.Event()
    release = threading.Event()

    def wait(*args):
        started.set()
        assert release.wait(5)
        return fake(*args)

    service.convert = wait
    plan = service.preview("reader", list(service.library()))
    service.start("reader", plan["token"], False, "auto")
    assert started.wait(5)
    try:
        protected = service.protect(list(service.library()))(lambda *_: True)
        with pytest.raises(KindleError):
            protected(None, None)
        assert service.protect(["other"])(lambda *_: True)(None, None)
        with pytest.raises(KindleError):
            service.eject("reader")
        service.cancel()
    finally:
        release.set()
    service.worker.join(5)
    assert service.queue[0]["state"] == "Cancelled"
    assert not service.books


def test_link_escape(service, tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    (service.device.documents / "Manga Tagger").symlink_to(target)
    assert send(service)["queue"][0]["state"] == "Failed"
    assert not list(target.iterdir())
    with pytest.raises(KindleError):
        storage.confined(service.device, "../other")


def test_profiles_and_spread_order(service, tmp_path):
    image = Image.new("RGB", (201, 110), "white")
    image.paste("black", (0, 0, 100, 110))
    rtl = list(normalized_pages(image, "basic", "rtl"))
    assert [p.getpixel((0, 0)) for p in rtl] == [255, 0]
    assert sum(p.width for p in rtl) == 201
    ltr = list(normalized_pages(image, "colorsoft", "ltr"))
    assert ltr[0].getpixel((0, 0)) == (0, 0, 0)
    (page,) = normalized_pages(Image.new("L", (2144, 2896)), "basic", "rtl")
    assert page.size == (1072, 1448)
    row = next(iter(service.library().values()))
    assert direction_for(row) == "rtl"
    assert direction_for(replace(row, manga="No")) == "ltr"
    prepare(row, tmp_path, "basic", "rtl", lambda *_: None)
    with ZipFile(tmp_path / "pages.cbz") as z:
        assert z.namelist() == ["000000.jpg"]
        assert Image.open(BytesIO(z.read("000000.jpg"))).mode == "L"


@pytest.mark.parametrize("mtp", [True, False])
def test_linux_volume_discovery(monkeypatch, mtp):
    listing = "Volume(0): Kindle\n  unix-device: '/dev/test'\n"
    listing += (
        "  activation_root=mtp://sample/\n"
        if mtp
        else "  Mount(0): Kindle -> file:///media/Kindle\n"
    )
    props = {"ID_SERIAL_SHORT": "ABC3L5fake", "ID_VENDOR_ID": "1949"}
    monkeypatch.setattr(device, "usb_info", lambda node: props)
    (found,) = device.volumes(listing)
    assert found[1] == "basic" and bool(found[3]) == mtp
    assert "fake" not in found[0]
    props["ID_VENDOR_ID"] = "other"
    assert not list(device.volumes(listing))


def test_config_profile(tmp_path):
    config = load_config(tmp_path / "config.toml")
    assert config.kindle_profile == "auto"
    with pytest.raises(ConfigError):
        apply_put(config, {"kindle_profile": "bogus"})
    save_config(config.path, apply_put(config, {"kindle_profile": "basic"}))
    assert load_config(config.path).kindle_profile == "basic"


def test_http_session(tmp_path):
    src = archive(tmp_path / "library" / "book.cbz")
    db = tmp_path / "index.db"
    scan(db, tmp_path / "covers", [src.parent])
    config = AppConfig(path=tmp_path / "config.toml", library_roots=[str(src.parent)])
    app = create_app(config, db, tmp_path / "covers", runner=JobRunner(inline=True))
    service = app.state.box.kindle
    service.devices = Devices(tmp_path)
    service.convert = fake
    with TestClient(app) as client:
        assert client.get("/api/kindle").json()["device"] == "reader"

        def post(op, **kwargs):
            return client.post(
                "/api/kindle/" + op, json=dict(device="reader", **kwargs)
            )

        assert post("preview", paths=["/outside.cbz"]).status_code == 409
        plan = post("preview", paths=[str(src)]).json()
        assert post("send", token="wrong").status_code == 409
        assert post("send", token=plan["token"]).is_success
        service.worker.join(5)
        (book,) = client.get("/api/kindle").json()["books"]
        assert client.get("/api/kindle/covers/" + book["cover"]).is_success
        assert post("remove", ids=["unknown"]).status_code == 409
        assert post("remove", ids=[book["id"]]).is_success
        assert src.is_file()


def test_reconnect_after_interrupted_upload(service, monkeypatch):
    docs = service.device.documents
    detached = docs.with_name("unplugged")
    original = storage.copy_new

    def interrupt(device, source, target):
        original(device, source, target)
        if source.suffix == ".kfx":
            docs.rename(detached)
            raise OSError("Unplugged")

    monkeypatch.setattr(storage, "copy_new", interrupt)
    plan = service.preview("reader", list(service.library()))
    service.start("reader", plan["token"], False, "auto")
    service.worker.join(5)
    assert service.queue[0]["state"] == "Interrupted"
    assert list(detached.rglob("*.part"))
    detached.rename(docs)
    unrelated = docs / ".mt-unrelated.part"
    unrelated.write_bytes(b"keep")
    service.state(force=True)
    assert list(docs.rglob("*.part")) == [unrelated]
    assert not list(docs.rglob("*.kfx.json"))
    assert service.queue[0]["state"] == "Interrupted"
    monkeypatch.undo()
    service.retry("reader")
    service.worker.join(5)
    assert service.queue[0]["state"] == "Sent"


def test_reject_ambiguous_destinations(service):
    service.devices.discover = lambda: [("reader", "basic"), ("other", "basic")]
    service.selected = ""
    assert not service.state(force=True)["device"]
    service.state(select="reader")
    with pytest.raises(KindleError):
        service.preview("other", list(service.library()))
    service.devices.device = replace(service.device, profile="")
    service.state(force=True)
    with pytest.raises(KindleError, match="profile"):
        service.preview("reader", list(service.library()))
    service.profile = lambda: "colorsoft"
    assert service.preview("reader", list(service.library()))["profile"] == "colorsoft"


def test_queue_continues_after_failure_and_retries_only_missing(service):
    rows = service.library()
    path, row = next(iter(rows.items()))
    other = str(Path(path).with_name("Second.cbz"))
    Path(other).write_bytes(Path(path).read_bytes())
    rows[other] = replace(
        row, path=other, mtime_ns=Path(other).stat().st_mtime_ns, number="2"
    )
    calls = []

    def convert(current, *args):
        calls.append(current.path)
        if len(calls) == 1:
            raise KindleError("Bad book")
        return fake(current, *args)

    service.convert = convert
    state = send(service)
    assert [item["state"] for item in state["queue"]] == ["Failed", "Sent"]
    service.retry("reader")
    service.worker.join(5)
    assert calls == [path, other, path]
    assert len(service.state()["books"]) == 2


def test_eject_failure_keeps_device_available(service, monkeypatch):
    def fail(_self):
        raise KindleError("Eject failed")

    monkeypatch.setattr(Device, "eject", fail)
    with pytest.raises(KindleError):
        service.eject("reader")
    assert service.state()["device"] == "reader"
    monkeypatch.setattr(Device, "eject", lambda self: None)
    service.eject("reader")
    assert not service.state()["device"]


def test_low_space_after_conversion(service, monkeypatch):
    calls = iter([10**9, 1, 1])
    monkeypatch.setattr(Device, "free", lambda self: next(calls))
    assert send(service)["queue"][0]["state"] == "Paused"
    assert not service.books


def mtp_device(service, monkeypatch):
    """Model a Kindle that accepts renames only within the same extension."""
    service.devices.device = replace(service.device, uri="mtp://test/")
    service.state(force=True)
    copy = storage.copy_new
    move = storage.move_new

    def upload(reader, source, target):
        copy(replace(reader, uri=""), source, target)

    def rename(reader, source, target):
        if source.suffix != target.suffix:
            raise OSError("libmtp error: could not set object string")
        move(replace(reader, uri=""), source, target)

    monkeypatch.setattr(storage, "copy_new", upload)
    monkeypatch.setattr(storage, "move_new", rename)


def test_kindle_rejects_extension_changes_on_mtp(service, monkeypatch):
    mtp_device(service, monkeypatch)
    for replacing in (False, True):
        status = send(service, replace=replacing)
        (item,) = status["queue"]
        assert item["state"] == "Sent", item["detail"]
        (book,) = status["books"]
        assert book["managed"]
        assert not list(service.device.documents.rglob(".mt-*"))
    service.remove("reader", [book["id"]])
    assert service.books == []


@pytest.mark.parametrize("suffix", [".json", ".kfx"])
def test_mtp_staging_recovery(service, monkeypatch, suffix):
    mtp_device(service, monkeypatch)
    docs = service.device.documents
    detached = docs.with_name("detached")
    copy = storage.copy_new

    def disconnect(device, source, target):
        copy(device, source, target)
        if source.suffix == suffix:
            docs.rename(detached)
            raise OSError("Disconnected")

    monkeypatch.setattr(storage, "copy_new", disconnect)
    plan = service.preview("reader", list(service.library()))
    service.start("reader", plan["token"], False, "auto")
    service.worker.join(5)
    assert service.queue[0]["state"] == "Interrupted"
    detached.rename(docs)
    (staged,) = docs.rglob(".mt-*")
    assert staged.suffix == suffix
    assert not storage.inventory(service.devices.device, service.folder / "covers")
    unrelated = staged.with_name(".mt-" + "0" * 32 + suffix)
    unrelated.write_bytes(b"keep")
    service.state(force=True)
    assert unrelated.read_bytes() == b"keep"
    assert not staged.exists()
    assert not list(docs.rglob("*.kfx.json"))


def test_mtp_stale_stage_paths_are_never_unlinked(service, monkeypatch):
    """GVfs can still resolve an old name to the published file after a move."""
    mtp_device(service, monkeypatch)
    original = Path.unlink
    stale = []

    def unlink(path, *args, **kwargs):
        if path.name.startswith(".mt-") and not path.exists():
            stale.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    state = send(service)
    assert state["queue"][0]["state"] == "Sent"
    assert not stale
    assert not service._journal().exists()


def test_manual_refresh_forgets_external_deletion_even_offline(tmp_path):
    app = create_app(
        AppConfig(path=tmp_path / "config.toml"),
        tmp_path / "index.db",
        tmp_path / "covers",
        runner=JobRunner(inline=True),
    )
    service = app.state.box.kindle
    service.devices = Devices(tmp_path)
    book = service.devices.documents / "Display Test.kfx"
    book.write_bytes(b"synthetic test book")
    with TestClient(app) as client:
        before = client.get("/api/kindle").json()
        assert [b["file"] for b in before["books"]] == [book.name]
        book.unlink()
        refreshed = client.post("/api/kindle/connect", json={"device": "reader"}).json()
        assert refreshed["device"] == "reader"
        assert not refreshed["error"]
        assert refreshed["books"] == []
        assert client.get("/api/kindle").json()["books"] == []
    service.devices.connected = False
    offline = Kindle(service.folder, lambda: {}, lambda: "auto", service.devices)
    assert offline.state()["books"] == []
