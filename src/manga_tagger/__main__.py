"""Load config, bind the API, enqueue a startup scan, then open the window."""

import os
import sys
from pathlib import Path

from manga_tagger.api import create_app, enqueue_startup_scan, serve
from manga_tagger.config import ConfigError, app_paths, load_config
from manga_tagger.resources import ui_directory
from manga_tagger.window import destroy_window, open_window, pick_folder


def main() -> None:
    """Start one desktop process. Invalid TOML exits 1 before the window opens."""
    paths = app_paths(sys.platform, dict(os.environ), Path.home())
    try:
        config = load_config(paths.config)
    except ConfigError as exc:
        sys.stderr.write(f"{exc}\n")
        raise SystemExit(1) from exc
    app = create_app(
        config,
        paths.index,
        paths.thumbnails,
        ui_dir=ui_directory(),
        pick_folder=pick_folder,
        destroy_window=destroy_window,
    )
    port, close = serve(app)
    try:
        enqueue_startup_scan(app)
        open_window(f"http://127.0.0.1:{port}/", lambda: app.state.box.kindle.busy)
    finally:
        app.state.box.kindle.shutdown()
        app.state.box.runner.shutdown()
        close()


if __name__ == "__main__":
    main()
