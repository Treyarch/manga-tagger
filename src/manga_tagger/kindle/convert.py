"""Build a normalized, temporary CBZ for an external fixed-layout KFX encoder."""

import io
import os
import re
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageOps

from manga_tagger.archives.cbr import extract_cbr
from manga_tagger.archives.comicinfo import resolve_cover_index
from manga_tagger.archives.read import list_pages, read_comic_info

from .device import KindleError

RESOLUTION = {
    "basic": (1072, 1448),
    "paperwhite": (1264, 1680),
    "scribe": (1860, 2480),
    "colorsoft": (1264, 1680),
}


def encoder():
    if program := os.getenv("MANGA_TAGGER_KFX"):
        return [program]
    home = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
    folder = home / "manga-tagger/kckfxgen"
    if (folder / "main.py").is_file() and (folder / ".venv/bin/python").is_file():
        return [str(folder / ".venv/bin/python"), str(folder / "main.py")]
    if program := shutil.which("kckfxgen"):
        return [program]
    raise KindleError("Install the external kckfxgen converter. See README.")


def safe_name(text):
    cleaned = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", text)
    return cleaned.encode()[:170].decode(errors="ignore").strip(" .") or "Untitled"


def title_for(row):
    number = row.number.strip()
    if row.series.strip() and number:
        if number.isdecimal():
            number = number.zfill(2)
        return safe_name(f"{row.series.strip()} v{number}")
    return safe_name(Path(row.path).stem)


def direction_for(row):
    return "ltr" if row.manga in ("No", "YesAndLeftToRight") else "rtl"


@contextmanager
def archive_reader(source):
    if source.suffix.lower() == ".cbz":
        with ZipFile(source) as archive:
            yield archive.read
    else:
        folder = extract_cbr(source)
        try:
            yield lambda member: (folder / member.replace("\\", "/")).read_bytes()
        finally:
            shutil.rmtree(folder, ignore_errors=True)


def normalized_pages(image, profile, direction):
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "P"):
        rgba = image.convert("RGBA")
        image = Image.new("RGB", image.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
    image = image.convert("RGB" if profile == "colorsoft" else "L")
    w, h = image.size
    pages = [image]
    if w >= h * 1.25:
        pages = [image.crop((0, 0, w // 2, h)), image.crop((w // 2, 0, w, h))]
        if direction == "rtl":
            pages.reverse()
    for page in pages:
        page.thumbnail(RESOLUTION[profile], Image.Resampling.LANCZOS)
        yield page


def prepare(row, work, profile, direction, progress):
    source = Path(row.path)
    names = list_pages(source)
    cover = resolve_cover_index(read_comic_info(source).pages(), len(names))
    names.insert(0, names.pop(cover))
    counter = 0
    with archive_reader(source) as read, ZipFile(work / "pages.cbz", "w") as archive:
        for index, name in enumerate(names):
            progress(index, len(names))
            with Image.open(io.BytesIO(read(name))) as image:
                for page in normalized_pages(image, profile, direction):
                    with archive.open(f"{counter:06}.jpg", "w") as out:
                        page.save(out, format="JPEG", quality=92)
                    if not counter:
                        page.thumbnail((240, 360))
                        page.save(work / "cover.jpg", quality=85)
                    counter += 1
    progress(len(names), len(names))


def convert(row, work, profile, direction, progress):
    command = encoder()
    prepare(row, work, profile, direction, progress)
    args = [
        *command,
        str(work / "pages.cbz"),
        "-o",
        str(work),
        "--page-progression",
        direction,
        "--title=" + title_for(row),
    ]
    if row.writer:
        args.append("--author=" + row.writer)
    if row.publisher:
        args.append("--publisher=" + row.publisher)
    with (work / "conversion.log").open("w") as log:
        with subprocess.Popen(args, stdout=log, stderr=log, cwd=work) as process:
            try:
                while process.poll() is None:
                    try:
                        process.wait(timeout=0.25)
                    except subprocess.TimeoutExpired:
                        progress(1, 1)
            except BaseException:
                process.kill()
                raise
    outputs = list(work.glob("*.kfx"))
    if process.returncode or len(outputs) != 1:
        raise KindleError(
            "KFX conversion failed. Check the installed kckfxgen revision."
        )
    with outputs[0].open("rb") as stream:
        if stream.read(4) != b"CONT":
            raise KindleError("Invalid KFX output.")
    return outputs[0]
