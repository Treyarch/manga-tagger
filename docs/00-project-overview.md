# Project overview

Manga Tagger is a Linux-first desktop app whose only job is to organize and tag a personal manga library. It edits `ComicInfo.xml` inside each archive, renames files from those tags, and fills metadata from public catalog sites. It does not read the books. Reading happens in the Jellyfin Bookshelf plugin, which opens `.cbz` and `.cbr` files the way other comic readers do and uses `ComicInfo.xml` for the series. The app writes those files on disk and does not call Jellyfin.

This file is the project guideline. It has no YAML frontmatter, as required by [docs/README.md](README.md). It does not by itself authorize implementation. Feature work starts from the planned specifications listed below, and those specifications must follow this document.

## Purpose

The app replaces the day-to-day tagging flow of ComicTagger for a library of a few hundred volumes. ComicTagger is built around a blocking identify dialog and around Comic Vine, and it spends too much time opening archives for what should be a metadata edit. Manga Tagger is manga-first, writes only what changed, and keeps the window responsive.

The library lives as `.cbz` and `.cbr` files in folders the user chooses. Organizing a series means those archives carry consistent tags and names so Bookshelf can group them by ComicInfo `Series`. A sibling `{stem}-poster.jpg` is the primary image Jellyfin uses when several books share a folder. The app is not a reader: a cover or a page is shown only to check the volume being tagged. It does not talk to Jellyfin, Komga, Kavita, or any other server.

## Product bar

A session feels fast when cheap work stays cheap:

- The shelf is on screen as soon as the window opens, from data already indexed.
- Choosing a volume shows its cover and `ComicInfo.xml` without extracting the archive.
- Saving tags copies the page images through and replaces the XML. It does not recompress the book.
- A scrape, a save, or a rescan never freezes the window. The user can cancel a scrape.
- Metadata is written when the user saves. Accepting a match only loads the form. Explicit Replace cover / Insert cover actions write the image immediately, as defined in [08-cover-from-provider.md](08-cover-from-provider.md).

Later specifications turn these into concrete behavior. They must not trade them away for a simpler implementation.

## Locked decisions

| Decision | Choice |
| --- | --- |
| Language | CPython 3.12 and 3.13 |
| Packaging of the core | `src/` layout, dependencies in `pyproject.toml`, installs via [uv](https://docs.astral.sh/uv/) |
| HTTP API | FastAPI, Pydantic models, bound to `127.0.0.1` on an ephemeral port |
| UI | Vite and Svelte 5 |
| Window | [pywebview](https://pywebview.flowrl.com/), loading the local UI. WebKitGTK on Linux |
| Index | SQLite, via the standard-library `sqlite3` module |
| XML | `lxml` |
| Cover poster | [Pillow](https://python-pillow.org/). Writes a sibling JPEG beside the archive. The thumbnail cache is separate |
| RAR read | The `unar` executable on `PATH` |
| Process | One desktop process. It starts the API and the window. The user does not start a server |

The API is FastAPI. Do not add Flask. Do not add Electron, a bundled Chromium, or a Go or Rust component in v1. The archive, index, and provider code must import and run without FastAPI and without pywebview, so unit tests never open a window.

Python support is the bounded range `>=3.12,<3.14`. Both supported minor
versions run the complete Python suite in CI. Python 3.14 is intentionally not
advertised until the FastAPI, Starlette, HTTPX, and AnyIO `TestClient` stack has
been validated there; installation must fail on an unsupported minor rather
than appear supported while its API tests can hang.

`uv.lock` is committed and is the reproducible dependency contract for
development and CI. Normal setup and CI use `uv sync --locked --group dev` so a
dependency update is a reviewed lockfile change, not an implicit resolution.
FastAPI `0.116.1`, Starlette `0.47.2`, HTTPX `0.28.1`, and AnyIO `4.10.0` are
direct exact pins because newer unconstrained combinations have hung while
entering `TestClient`; those four versions move together only after the smoke
test and full matrix pass.

## Version 1

Version 1 does three jobs:

1. **ComicInfo.** Read and edit `ComicInfo.xml` inside an archive, and rename that archive in place from those tags. Preserve XML elements the app does not edit.
2. **Scrape.** Search MangaDex, AniList, MyAnimeList (through Jikan), Comic Vine, and Nautiljon (through a wrapper API). An accepted match loads the form. Save is what writes the archive.
3. **Check a page.** Show the cover and individual pages while tagging, by reading those entries from the archive. This is a check of the file, not a reading mode.

Each archive is one tankōbon. The volume number is stored in ComicInfo `Number` and mirrored into `Volume` whenever `Number` is written. A scrape load fills `Count` with the catalog's released volume or issue count when that count is known.

The user can select one volume or several. Accepting a match loads the form and does not change any archive. Saving one volume writes the fields the user edited or a load set, and keeps every other XML element. An unchanged save does not rewrite the archive. Saving several volumes writes the shared series fields that are dirty: `Series`, `Publisher`, `LanguageISO`, `AgeRating`, `Genre`, `Manga`, `Writer`, `Penciller`, `Inker`, and `CoverArtist`. It also writes each file's `Number` from that file's filename when the name has a volume marker. It does not change `Volume`, `Title`, or any other element. A file whose patch is empty is not rewritten. One file failing during that save does not stop the other selected files, and files already written stay written.

The user can rename selected archives sitting directly in one opened series folder, or all archives directly in that folder when none are selected. The dialog shows each old name and new name before anything is renamed. The template offered is `{Series} v{Number:02}`, which turns `Number` `1` into `Claymore v01.cbz`. `Number` `1.5` stays `1.5`. The extension stays `.cbz` or `.cbr`. The file stays in that folder. When `write_poster_on_save` is true, a successful save or a successful rename writes a sibling `{stem}-poster.jpg`, the cover scaled to 600 pixels wide on a white background. When it is false, save and rename do not extract a poster; rename still moves an existing sibling poster with the archive.

Title text uses the first language the catalog actually has, in this order: French, then English, then the original title.

A match from MangaDex, AniList, MyAnimeList, or Nautiljon sets reading direction to right to left (`Manga` = `YesAndRightToLeft`). A Comic Vine match sets it to left to right (`Manga` = `No`). The form shows that value. Save writes the value still on the form.

Saving metadata for a `.cbr`, or an explicit convert action, produces a `.cbz` beside it. The original `.cbr` is removed only after the `.cbz` is complete and its `ComicInfo.xml` can be read back. `Foo.cbr` becomes `Foo.cbz` in the same directory. If `Foo.cbz` already exists, the convert fails for that file and leaves the `.cbr` untouched. The default is to keep the `.cbr` beside the new `.cbz`. When `keep_cbr_original` is false, the `.cbr` is deleted after a verified write.

## Out of scope

- Reading manga or comics. Bookshelf is the reader. A cover or a page in this app exists only to check tags and page order.
- A Jellyfin client, and clients for Komga, Kavita, or any other server. Bookshelf reads the files from disk.
- Writing RAR, or any workflow that keeps the canonical file as `.cbr` after a successful convert.
- Moving volumes into a series/volume folder layout. Renaming a file in place is in scope.
- Loose page-image folders, PDF, and archives other than `.cbz` and `.cbr`.
- Unattended auto-tagging. A scrape proposes a match. A person accepts it, reviews the form, and saves.
- Accounts, automatic library synchronization, or multi-user access.
  [Kindle transfers](12-kindle-sync.md) supports explicit copying and removal
  over USB. Connecting a device alone never changes the books in either library.

## Performance rules

These rules are mandatory for every feature specification. Tests should assert the mechanism, not a wall-clock budget.

1. **Partial reads.** Listing a CBZ, reading `ComicInfo.xml`, and reading one page use the zip central directory and the requested members only. They do not extract the archive to a directory.
2. **No recompression.** A metadata save writes a new CBZ by copying image members unchanged, including their original compression method. Only `ComicInfo.xml` is new or replaced. Page bytes stay the same.
3. **Atomic replace.** The new CBZ is written to a temporary file in the same directory and renamed into place only after it is complete. A crash or a cancel must not leave the previous file truncated.
4. **Convert once.** CBR extraction happens to create the CBZ. Later edits open the CBZ.
5. **Index first.** The shelf renders from the SQLite index. Opening the app does not rescan the library before the first paint. Rescans and per-file refreshes update the index off the UI thread.
6. **Thumbnail cache.** The cover grid uses cached thumbnails. Building a thumbnail reads the cover entry only.
7. **Background work.** Scrapes, saves, converts, and rescans run as cancellable background work. A scrape uses the current selection. Save writes each selected volume. One failed file does not stop the rest of a batch save or a rescan.
8. **Confirmed writes.** Network results never modify an archive on their own.

The design size is a few hundred volumes. V1 does not add process pools or native extensions. The rules above are the whole performance plan unless a later specification shows one of them cannot be met.

## Application shape

The window has one primary layout: the library, a page preview, and the metadata for the current selection. One selected volume shows that volume. Several selected volumes share one series form, and the preview follows the volume used to start the scrape. Match results appear on that same screen. Tagging is not a separate wizard.

Library roots are scanned for `.cbz` and `.cbr`, in any letter case. By default the scan is recursive; the user can disable automatic subfolder scanning. Explicitly excluded folders and everything below them are ignored. Other files are ignored. A symlink is followed only when its target stays inside that root and is not excluded.

The scrape query is the existing `Series` value when that field is non-empty. Otherwise it is the filename without its extension. The provider specification defines how release tags and numbers are stripped from that filename.

The API listens on `127.0.0.1` only. The port is chosen at startup and is not a configuration setting. The UI loads from that origin.

Background failures are reported per file and leave that file unchanged. Expected cases:

- The archive is unreadable or has no page images. The file is marked failed in the index. The scan continues.
- `unar` is missing. CBZ features still work. Any CBR read or convert fails with an error that names `unar`.
- A provider times out, rate-limits, or returns no match. The form shows the failure. `ComicInfo.xml` is unchanged.
- Comic Vine is selected and `comicvine_api_key` is empty. The provider is unavailable until a key is set.
- Nautiljon is selected and `nautiljon_base_url` or `nautiljon_api_key` is empty. The provider is unavailable until both are set.

## Configuration

Configuration is a TOML file. If the file is missing, the app uses the defaults below and opens on an empty library.

| Platform | Config | Index | Thumbnail cache |
| --- | --- | --- | --- |
| Linux | `$XDG_CONFIG_HOME/manga-tagger/config.toml` | `$XDG_DATA_HOME/manga-tagger/index.db` | `$XDG_CACHE_HOME/manga-tagger/covers/` |
| macOS | `~/Library/Application Support/manga-tagger/config.toml` | `~/Library/Application Support/manga-tagger/index.db` | `~/Library/Caches/manga-tagger/covers/` |
| Windows | `%APPDATA%\manga-tagger\config.toml` | `%APPDATA%\manga-tagger\index.db` | `%LOCALAPPDATA%\manga-tagger\covers\` |

On Linux, unset XDG variables mean `~/.config`, `~/.local/share`, and `~/.cache`.

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `library_roots` | list of absolute paths | `[]` | Folders scanned for `.cbz` and `.cbr` files. An empty list means an empty shelf. |
| `excluded_folders` | list of absolute paths | `[]` | Folders omitted from library scans, including all descendants. Exclusions apply even when the folder is also a library root. |
| `scan_subfolders` | boolean | `true` | When `true`, discover archives in subfolders of each library root. When `false`, scan only archives directly inside each root. |
| `keep_cbr_original` | boolean | `true` | When `true`, keep the `.cbr` next to the new `.cbz`. When `false`, delete the `.cbr` after its `.cbz` has been written and read back. |
| `write_poster_on_save` | boolean | `true` | When `true`, a successful save, rename, or cover update writes `{stem}-poster.jpg` from the cover. When `false`, those jobs do not extract a poster. Rename still moves an existing sibling poster with the archive. |
| `auto_save_metadata_on_switch` | boolean | `false` | When `true`, leaving a dirty metadata form by changing issue or place silently saves that form before navigating. When `false`, the app asks Save / Don't save / Cancel. Only fields already dirty from an edit or an accepted load are written; scrape alone still does not write an archive. |
| `comicvine_api_key` | string | `""` | Comic Vine API key. Empty disables that provider. |
| `nautiljon_base_url` | string | `""` | Absolute origin of the Nautiljon wrapper API. Empty disables that provider. |
| `nautiljon_api_key` | string | `""` | Nautiljon wrapper API key (`X-Api-Key`). Empty disables that provider. |
| `title_languages` | list of strings | `["fr", "en"]` | Title preference order. Each entry is a language the catalog may have. The original title is used when none of them exist. |
| `enabled_providers` | list of strings | `["mangadex", "anilist", "jikan", "comicvine", "nautiljon"]` | Catalog providers available in the header picker and for scrape. Unknown ids are dropped. An empty list leaves no provider selectable. |
| `theme` | string | `system` | `system` uses the active Omarchy palette when its generated `colors.toml` is available, otherwise it follows `prefers-color-scheme`. `light` and `dark` force the built-in theme. Any other value is treated as `system`. Defined in [05-ui-design.md](05-ui-design.md). Chosen in Settings, not the header. |
| `animate_interface` | boolean | `false` | Enable decorative interface transitions unless the system requests reduced motion. Defined in [05-ui-design.md](05-ui-design.md). |

Unknown keys are ignored. The feature specification that introduces a key must document it here or in its own Configuration section before that specification becomes `active`.

## Repository layout

```text
src/manga_tagger/     core: archives, index, providers
src/manga_tagger/api/ FastAPI app
ui/                   Vite + Svelte
tests/                hermetic unit tests and fixture archives
```

## Planned specifications

Write these before the code they describe. Each one is a normal spec: YAML frontmatter, Configuration, Testing, and Acceptance criteria.

| Document | Covers |
| --- | --- |
| `01-archives-and-comicinfo.md` | Partial read, preview, ComicInfo edit, `Number` as the volume, atomic CBZ save, batch save of shared series fields, in-place filename template, CBR convert |
| `02-library-index.md` | SQLite index, recursive scan, thumbnail cache, first paint |
| `03-metadata-providers.md` | MangaDex, AniList, Jikan, Comic Vine, Nautiljon, title language order, reading direction, accept-before-write |
| `04-application-shell.md` | Single process, local FastAPI, pywebview, the one-screen layout, multi-volume selection |
| `05-ui-design.md` | Nautilus-like light and dark theme, header bar, sidebar, list or cover grid, inspector, Lucide icons, local Tailwind components |
| `06-select-issue.md` | Issue/volume picker after a series match, Comic Vine and Nautiljon |
| `07-field-locks.md` | Per-volume field locks in the index that block scrape overwrite and manual edits |
| `08-cover-from-provider.md` | Replace or insert the archive cover page from a full-size catalog cover resolved via ComicInfo `Web` |
| `09-keyboard-shortcuts.md` | Fixed desktop shortcuts for save, rename, scan, view switching, Settings, dialogs, and page preview navigation |

| `10-app-versioning.md` | Release version policy, shared package version, and read-only Settings display |

## Testing

This guideline produces no runnable code and has no tests of its own.

Feature specifications follow these project rules:

- Tests are hermetic. They do not use the network, do not sleep for real time, and do not read the developer’s real config, index, or library.
- Archive tests use small fixture files under `tests/`.
- Tests that need `unar` skip when it is not on `PATH`. Every other test passes without it.
- Performance rules are checked by behavior: which zip members were opened, whether image bytes and compression methods survived a save, and whether a rejected scrape left the file untouched.
- CI installs the committed lockfile and runs the complete Python suite on
  CPython 3.12 and 3.13. A minimal FastAPI `TestClient` request is part of that
  suite so an incompatible ASGI test stack fails before the larger API tests.
- CI installs `ui/package-lock.json`, runs the UI unit suite, and builds the
  production assets.

## Acceptance criteria

- A reader can name the stack, the three v1 jobs, and the out-of-scope list without opening another document.
- The performance rules are specific enough that a feature spec can cite one by number and test it.
- Every configuration key in this document has a type and a default, and a missing config file is defined as those defaults.
- No feature spec marked `proposed` or `active` contradicts the locked decisions, the v1 scope, or the performance rules.
- Implementation of a behavior waits for the planned specification that owns it.

## Open questions

All resolved. Recorded here so they are not re-opened in feature specs.

- **What is the UI?** A Svelte web UI inside a pywebview window. Chosen for a real web frontend and a single desktop window, without shipping Chromium.
- **Which language?** CPython 3.12 and 3.13. The library is a few hundred volumes, so the speed goal is avoiding full extracts and recompression, not a native rewrite. Python 3.14 remains outside the declared range until the API test stack is validated there.
- **What must v1 do?** Edit ComicInfo, scrape the five catalogs, preview pages, apply shared series fields to every volume in the current selection, and rename archives in place from a filename template.
- **How does a batch save work?** One shared form is reviewed, then a multi-volume save writes the dirty shared fields `Series`, `Count`, `Publisher`, `LanguageISO`, `AgeRating`, `Genre`, `Manga`, `Writer`, `Penciller`, `Inker`, and `CoverArtist` to each selected file. Each file also takes `Number` from its own filename when that name has a volume marker (and `Volume` mirrors that `Number`). A single selected volume writes the fields the user edited or a load set (including a scrape-filled `Count`). An unchanged save does not rewrite the archive. This is still a confirmed save, not an unattended auto-tag.
- **How does rename work?** The dialog shows the planned names first. The template offered is `{Series} v{Number:02}`. Each selected archive gets a new filename from its own ComicInfo; with no selection, this applies to all archives directly in the opened folder. `{Number}` is the `Number` element, not `Volume`. `:02` zero-pads an integer to at least two digits. A fractional number such as `1.5` is kept as written and is not padded. The file is not moved to another directory. When `write_poster_on_save` is true, a successful save or rename also writes `{stem}-poster.jpg` at 600 pixels wide. An existing sibling poster still moves with the archive when that setting is false.
- **What is one file?** One tankōbon. ComicInfo `Number` is the volume number (inspector caption `Issue`). `Volume` mirrors `Number` and is not shown in the inspector. ComicInfo `Count` holds the catalog's released volume or issue count when a scrape load provides it (inspector caption `Volumes`).
- **Which catalogs?** MangaDex, AniList, MyAnimeList via Jikan, Comic Vine when an API key is set, and Nautiljon when the wrapper base URL and API key are set.
- **Which title?** French, then English, then the original. The order is `title_languages`, default `["fr", "en"]`, with the original title as the fallback.
- **Which reading direction?** Right to left for MangaDex, AniList, MyAnimeList, and Nautiljon. Left to right for Comic Vine. The form can change it before save.
- **What happens when ComicInfo already exists?** The match loads the form. Disk changes only on save. A single-volume save writes the fields the user edited or a load set, plus `Number` from the filename when that field was not edited and the stored value differs (`Volume` mirrors that `Number`). A multi-volume save writes the dirty shared fields, including `Manga` and `Count`, and each file's `Number` from its filename. An unchanged save does not rewrite the archive.
- **What happens to `.cbr`?** Convert to `.cbz` on save or explicit convert. Keep the `.cbr` after a verified write unless `keep_cbr_original` is false.
- **Which files are scanned?** `.cbz` and `.cbr` only, recursively inside each library root. Symlinks that leave the root are ignored.
- **Where does the search text come from?** Existing `Series`, or the filename without its extension when `Series` is empty.
- **How big is the library?** A few hundred volumes. The performance rules still forbid work that grows with the whole archive when only metadata or one page is needed.
- **What is the app for?** Organize and tag series. It does not read them.
- **Who reads the files?** The Jellyfin Bookshelf plugin. It reads `.cbz` and `.cbr` like other comic readers and uses `ComicInfo.xml`. The app only prepares the files on disk and does not call Jellyfin.
- **Does the app own the library?** No. It updates files on disk. Reading, and any server client, are out of scope.

## Kindle transfers

[Kindle transfers](12-kindle-sync.md) extends the desktop app with explicit local USB exports. KFX is device output only. Page processing for export leaves the source archives intact. The optional external converter runs as a child process. The local library continues to index CBZ and CBR only.
