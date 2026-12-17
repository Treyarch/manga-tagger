"""Resolve app paths and read or write the TOML config file."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

import tomli_w

from manga_tagger.providers.constants import PROVIDER_IDS

_KNOWN_KEYS = (
    "library_roots",
    "excluded_folders",
    "scan_subfolders",
    "keep_cbr_original",
    "write_poster_on_save",
    "auto_save_metadata_on_switch",
    "comicvine_api_key",
    "nautiljon_base_url",
    "nautiljon_api_key",
    "title_languages",
    "enabled_providers",
    "theme",
    "animate_interface",
    "kindle_profile",
)
_PROFILES = ("auto", "basic", "paperwhite", "scribe", "colorsoft")
_THEMES = frozenset({"system", "light", "dark"})
_DEFAULT_LANGUAGES = ["fr", "en"]
_DEFAULT_PROVIDERS = list(PROVIDER_IDS)
_KNOWN_PROVIDERS = frozenset(_DEFAULT_PROVIDERS)


class ConfigError(Exception):
    """The TOML file cannot be parsed, or a PUT value has the wrong JSON type."""


@dataclass
class AppPaths:
    """Config file, index file, and thumbnail directory for this platform."""

    config: Path
    index: Path
    thumbnails: Path


@dataclass
class AppConfig:
    """The known keys plus unknown keys from the last successful load."""

    path: Path
    library_roots: list[str] = field(default_factory=list)
    excluded_folders: list[str] = field(default_factory=list)
    scan_subfolders: bool = True
    keep_cbr_original: bool = True
    write_poster_on_save: bool = True
    auto_save_metadata_on_switch: bool = False
    comicvine_api_key: str = ""
    nautiljon_base_url: str = ""
    nautiljon_api_key: str = ""
    title_languages: list[str] = field(default_factory=lambda: list(_DEFAULT_LANGUAGES))
    enabled_providers: list[str] = field(
        default_factory=lambda: list(_DEFAULT_PROVIDERS)
    )
    kindle_profile: str = "auto"
    animate_interface: bool = False
    theme: str = "system"
    extra: dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        """Return the known keys."""
        return {
            "library_roots": list(self.library_roots),
            "excluded_folders": list(self.excluded_folders),
            "scan_subfolders": self.scan_subfolders,
            "keep_cbr_original": self.keep_cbr_original,
            "write_poster_on_save": self.write_poster_on_save,
            "auto_save_metadata_on_switch": self.auto_save_metadata_on_switch,
            "comicvine_api_key": self.comicvine_api_key,
            "nautiljon_base_url": self.nautiljon_base_url,
            "nautiljon_api_key": self.nautiljon_api_key,
            "title_languages": list(self.title_languages),
            "enabled_providers": list(self.enabled_providers),
            "theme": self.theme,
            "kindle_profile": self.kindle_profile,
            "animate_interface": self.animate_interface,
        }


def app_paths(platform: str, env: Mapping[str, str], home: Path) -> AppPaths:
    """Return the config, index, and thumbnail paths for ``platform``.

    Args:
        platform: ``sys.platform``, such as ``linux``, ``darwin``, or ``win32``.
        env: Environment values. A blank or relative path variable is ignored.
        home: The user's home directory.

    Returns:
        Absolute paths. This function does not read the process environment.
    """
    home = Path(home)
    if platform == "darwin":
        support = home / "Library" / "Application Support" / "manga-tagger"
        return AppPaths(
            config=support / "config.toml",
            index=support / "index.db",
            thumbnails=home / "Library" / "Caches" / "manga-tagger" / "covers",
        )
    if platform == "win32":
        roaming = _env_dir(env, "APPDATA") or (home / "AppData" / "Roaming")
        local = _env_dir(env, "LOCALAPPDATA") or (home / "AppData" / "Local")
        config_dir = roaming / "manga-tagger"
        return AppPaths(
            config=config_dir / "config.toml",
            index=config_dir / "index.db",
            thumbnails=local / "manga-tagger" / "covers",
        )
    config_root = _env_dir(env, "XDG_CONFIG_HOME") or (home / ".config")
    data_root = _env_dir(env, "XDG_DATA_HOME") or (home / ".local" / "share")
    cache_root = _env_dir(env, "XDG_CACHE_HOME") or (home / ".cache")
    return AppPaths(
        config=config_root / "manga-tagger" / "config.toml",
        index=data_root / "manga-tagger" / "index.db",
        thumbnails=cache_root / "manga-tagger" / "covers",
    )


def load_config(path: Path) -> AppConfig:
    """Read UTF-8 TOML. A missing file returns defaults and is not created.

    Args:
        path: Config file path.

    Returns:
        Known keys after the load fallbacks, plus unknown keys.

    Raises:
        ConfigError: The file exists and the TOML could not be parsed.
    """
    if not path.exists():
        return AppConfig(path=path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: the TOML could not be parsed") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: the TOML could not be parsed")
    extra = {key: value for key, value in data.items() if key not in _KNOWN_KEYS}
    roots = data.get("library_roots", [])
    excluded = data.get("excluded_folders", [])
    languages = data.get("title_languages", list(_DEFAULT_LANGUAGES))
    providers = data.get("enabled_providers", list(_DEFAULT_PROVIDERS))
    return AppConfig(
        path=path,
        library_roots=_clean_roots(roots) if isinstance(roots, list) else [],
        excluded_folders=(
            _clean_roots(excluded) if isinstance(excluded, list) else []
        ),
        scan_subfolders=(
            data["scan_subfolders"]
            if isinstance(data.get("scan_subfolders"), bool)
            else True
        ),
        keep_cbr_original=(
            data["keep_cbr_original"]
            if isinstance(data.get("keep_cbr_original"), bool)
            else True
        ),
        write_poster_on_save=(
            data["write_poster_on_save"]
            if isinstance(data.get("write_poster_on_save"), bool)
            else True
        ),
        auto_save_metadata_on_switch=(
            data["auto_save_metadata_on_switch"]
            if isinstance(data.get("auto_save_metadata_on_switch"), bool)
            else False
        ),
        comicvine_api_key=(
            data["comicvine_api_key"]
            if isinstance(data.get("comicvine_api_key"), str)
            else ""
        ),
        nautiljon_base_url=(
            data["nautiljon_base_url"]
            if isinstance(data.get("nautiljon_base_url"), str)
            else ""
        ),
        nautiljon_api_key=(
            data["nautiljon_api_key"]
            if isinstance(data.get("nautiljon_api_key"), str)
            else ""
        ),
        title_languages=_clean_languages(languages, fallback=True),
        enabled_providers=_clean_providers(providers, fallback=True),
        animate_interface=(
            data["animate_interface"]
            if isinstance(data.get("animate_interface"), bool)
            else False
        ),
        kindle_profile=(
            data["kindle_profile"] if data.get("kindle_profile") in _PROFILES else "auto"
        ),
        theme=_load_theme(data.get("theme", "system")),
        extra=extra,
    )


def save_config(path: Path, config: AppConfig) -> None:
    """Create the parent directory and write UTF-8 TOML.

    Unknown keys from the last load are written back. Comments are not kept.

    Args:
        path: Destination. A failed write leaves an existing file unchanged.
        config: Config to store.
    """
    payload: dict[str, object] = config.to_dict()
    payload.update(config.extra)
    text = tomli_w.dumps(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".partial")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def apply_put(config: AppConfig, updates: Mapping[str, object]) -> AppConfig:
    """Return config with a partial PUT applied. Does not touch the file.

    Args:
        config: In-memory config. Omitted keys stay.
        updates: Keys the client sent.

    Returns:
        A new config. ``library_roots``, ``excluded_folders``, and
        ``enabled_providers`` replace those lists wholesale.

    Raises:
        ConfigError: A provided value has the wrong JSON type.
    """
    current = config.to_dict()
    for key, value in updates.items():
        if key not in _KNOWN_KEYS:
            continue
        current[key] = _put_value(key, value)
    return AppConfig(
        path=config.path,
        library_roots=list(current["library_roots"]),  # type: ignore[arg-type]
        excluded_folders=list(current["excluded_folders"]),  # type: ignore[arg-type]
        scan_subfolders=bool(current["scan_subfolders"]),
        keep_cbr_original=bool(current["keep_cbr_original"]),
        write_poster_on_save=bool(current["write_poster_on_save"]),
        auto_save_metadata_on_switch=bool(current["auto_save_metadata_on_switch"]),
        comicvine_api_key=str(current["comicvine_api_key"]),
        nautiljon_base_url=str(current["nautiljon_base_url"]),
        nautiljon_api_key=str(current["nautiljon_api_key"]),
        title_languages=list(current["title_languages"]),  # type: ignore[arg-type]
        enabled_providers=list(current["enabled_providers"]),  # type: ignore[arg-type]
        kindle_profile=str(current["kindle_profile"]),
        theme=str(current["theme"]),
        animate_interface=bool(current["animate_interface"]),
        extra=dict(config.extra),
    )


def _put_value(key: str, value: object) -> object:
    if key in {"library_roots", "excluded_folders"}:
        if not isinstance(value, list):
            raise ConfigError(f"{key} must be a list")
        return _clean_roots(value)
    if key == "scan_subfolders":
        if not isinstance(value, bool):
            raise ConfigError("scan_subfolders must be a boolean")
        return value
    if key == "kindle_profile":
        if value not in _PROFILES:
            raise ConfigError("Unknown Kindle profile")
        return value
    if key == "animate_interface":
        if not isinstance(value, bool):
            raise ConfigError("animate_interface must be a boolean")
        return value
    if key == "keep_cbr_original":
        if not isinstance(value, bool):
            raise ConfigError("keep_cbr_original must be a boolean")
        return value
    if key == "write_poster_on_save":
        if not isinstance(value, bool):
            raise ConfigError("write_poster_on_save must be a boolean")
        return value
    if key == "auto_save_metadata_on_switch":
        if not isinstance(value, bool):
            raise ConfigError("auto_save_metadata_on_switch must be a boolean")
        return value
    if key == "comicvine_api_key":
        if not isinstance(value, str):
            raise ConfigError("comicvine_api_key must be a string")
        return value
    if key == "nautiljon_base_url":
        if not isinstance(value, str):
            raise ConfigError("nautiljon_base_url must be a string")
        return value
    if key == "nautiljon_api_key":
        if not isinstance(value, str):
            raise ConfigError("nautiljon_api_key must be a string")
        return value
    if key == "title_languages":
        if not isinstance(value, list):
            raise ConfigError("title_languages must be a list")
        return _clean_languages(value, fallback=False)
    if key == "enabled_providers":
        if not isinstance(value, list):
            raise ConfigError("enabled_providers must be a list")
        return _clean_providers(value, fallback=False)
    if isinstance(value, str) and value in _THEMES:
        return value
    return "system"


def _clean_roots(values: list[object]) -> list[str]:
    kept: list[str] = []
    seen: set[str] = set()
    for item in values:
        if not isinstance(item, str):
            continue
        path = Path(item)
        if not path.is_absolute():
            continue
        resolved = str(path.resolve())
        if resolved in seen:
            continue
        seen.add(resolved)
        kept.append(resolved)
    return kept


def _clean_languages(values: object, *, fallback: bool) -> list[str]:
    if not isinstance(values, list):
        return list(_DEFAULT_LANGUAGES) if fallback else []
    return [item for item in values if isinstance(item, str)]


def _clean_providers(values: object, *, fallback: bool) -> list[str]:
    if not isinstance(values, list):
        return list(_DEFAULT_PROVIDERS) if fallback else []
    kept: list[str] = []
    seen: set[str] = set()
    for item in values:
        if not isinstance(item, str) or item not in _KNOWN_PROVIDERS:
            continue
        if item in seen:
            continue
        seen.add(item)
        kept.append(item)
    return kept


def _load_theme(value: object) -> str:
    if not isinstance(value, str):
        return "system"
    return value


def _env_dir(env: Mapping[str, str], key: str) -> Path | None:
    raw = env.get(key)
    if raw is None:
        return None
    text = str(raw).strip()
    if text == "":
        return None
    path = Path(text)
    if not path.is_absolute():
        return None
    return path
