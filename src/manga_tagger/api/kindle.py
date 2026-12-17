"""Desktop Kindle endpoints. Device paths come only from the backend."""

from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from manga_tagger.kindle.device import KindleError
from manga_tagger.kindle.service import Kindle
from manga_tagger.shell import load_library


class Destination(BaseModel):
    device: str


class Preview(Destination):
    paths: list[str]


class Send(Destination):
    token: str
    direction: Literal["rtl", "ltr", "auto"] = "auto"
    replace: bool = False


class Remove(Destination):
    ids: list[str]


class QueueAction(Destination):
    path: str | None = None


def register_kindle(app, state):
    def library():
        cfg = state.config
        rows, _ = load_library(
            state.services.list_volumes,
            str(state.index_path),
            cfg.library_roots,
            cfg.excluded_folders,
            cfg.scan_subfolders,
        )
        return {row.path: row for row in rows}

    service = Kindle(
        state.index_path.parent / "kindle", library, lambda: state.config.kindle_profile
    )
    state.kindle = service
    router = APIRouter(prefix="/api/kindle")

    @router.get("")
    def status():
        return service.state()

    @router.get("/covers/{key}")
    def cover(key: str):
        if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
            raise HTTPException(404)
        image = service.folder / "covers" / key
        if not image.is_file():
            raise HTTPException(404)
        return FileResponse(image, media_type="image/jpeg")

    @router.post("/connect")
    def connect(body: Destination):
        return service.state(force=True, select=body.device)

    @router.post("/preview")
    def preview(body: Preview):
        return service.preview(body.device, body.paths)

    @router.post("/send")
    def send(body: Send):
        service.start(body.device, body.token, body.replace, body.direction)

    @router.post("/remove")
    def remove(body: Remove):
        service.remove(body.device, body.ids)

    @router.post("/retry")
    def retry(body: QueueAction):
        service.retry(body.device, body.path)

    @router.post("/cancel")
    def cancel(body: QueueAction):
        if service.queue_device != body.device:
            raise KindleError("Wrong Kindle.")
        service.cancel(body.path)

    @router.post("/eject")
    def eject(body: Destination):
        service.eject(body.device)

    app.include_router(router)
