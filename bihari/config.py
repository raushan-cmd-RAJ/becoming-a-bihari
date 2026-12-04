"""
Configuration loader for Becoming a Bihari.

Reads config.toml from the project root directory.
Falls back to sensible defaults for every key.
"""

import os
import sys
from pathlib import Path
from typing import Any

# Use stdlib tomllib on 3.11+, fall back to tomli
if sys.version_info >= (3, 11):
    import tomllib
else:
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None  # type: ignore


# ── Default configuration ──

DEFAULTS: dict[str, Any] = {
    "general": {
        "brand_track": "vihara",  # "vihara" (dignified stoic focus) | "bihari" (savage roast mirror)
        "poll_interval_ms": 500,
        "meme_cooldown_seconds": 300,
        "social_cooldown_seconds": 60,
        "idle_timeout_seconds": 300,
        "never_repeat": False,
        "repeat_cooloff_days": 30,  # Days before seen memes can re-enter rotation (0 = permanent)
        "max_seen_history_files": 0,  # 0 = preserve curated pack/local assets on disk
    },
    "paths": {
        "meme_dir": "",  # Empty = %LOCALAPPDATA%\Vihara\memes (with fallback to %LOCALAPPDATA%\Bihari\memes)
    },
    "privacy": {
        "blocked_apps": [
            "KeePassXC.exe",
            "1Password.exe",
            "Bitwarden.exe",
        ],
        "blocked_title_keywords": [
            "bank",
            "sign in",
            "login",
            "checkout",
            "password",
            "credit card",
            "payment",
            "connexion",
            "iniciar sesión",
            "inbox",
            "confidential",
            "dm",
            "messages",
            "incognito",
            "private",
            "secret",
            "token",
            "wallet",
            "crypto",
            "medical",
            "therapy",
        ],
        "clear_clipboard": False,
    },
    "inference": {
        "use_laya": True,
        "confidence_threshold": 0.55,
    },
    "display": {
        "duration_ms": 4000,
        "opacity": 0.95,
        "width": 350,
        "height": 300,
        "slide_animation": True,
    },
    "fetcher": {
        "online_fetch": False,
        "min_threshold": 20,
        "target_count": 25,
    },
    "learning": {
        "enabled": True,
        "learning_rate": 0.03,
    },
    "suite": {
        "atlas_url": "https://vihara-drift.vercel.app/atlas",
        "journal_url": "https://vibe-journal-lemon.vercel.app/",
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge override into base, returning a new dict."""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _find_config_file() -> Path | None:
    """Search for config.toml in common locations."""
    candidates = [
        Path.cwd() / "config.toml",
        Path(__file__).resolve().parent.parent / "config.toml",
    ]
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).parent
        candidates.insert(0, exe_dir / "config.toml")
        candidates.insert(0, exe_dir / "_internal" / "config.toml")
        if hasattr(sys, "_MEIPASS"):
            candidates.insert(0, Path(sys._MEIPASS) / "config.toml")
    for path in candidates:
        if path.is_file():
            return path
    return None


def get_user_config_path() -> Path:
    """Return the per-user writable config.toml path in %LOCALAPPDATA%\\Vihara\\config.toml."""
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        return Path(local_app) / "Vihara" / "config.toml"
    return Path.home() / ".vihara" / "config.toml"


def _format_toml_value(val: Any) -> str:
    """Format a Python primitive or list of strings as a valid TOML value."""
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        return repr(val)
    if isinstance(val, str):
        escaped = val.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(val, (list, tuple)):
        items = ", ".join(_format_toml_value(str(x)) for x in val)
        return f"[{items}]"
    return f'"{str(val)}"'


def save_user_config(cfg: dict[str, Any], path: Path | None = None) -> Path:
    """Persist user configuration overrides to %LOCALAPPDATA%\\Vihara\\config.toml."""
    target = path or get_user_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = ["# Vihara user configuration (overrides bundled defaults)", ""]
    for section, values in cfg.items():
        if not isinstance(values, dict):
            continue
        lines.append(f"[{section}]")
        for key, val in values.items():
            lines.append(f"{key} = {_format_toml_value(val)}")
        lines.append("")
    target.write_text("\n".join(lines), encoding="utf-8")
    return target


def load_config(config_path: Path | None = None) -> dict[str, Any]:
    """
    Load configuration from TOML file, merged with defaults and per-user overrides.

    Args:
        config_path: Explicit path to config.toml. If None, loads project/bundled config.toml
                     and merges %LOCALAPPDATA%\\Vihara\\config.toml on top.

    Returns:
        Complete configuration dict with all defaults filled in.
    """
    base_override: dict[str, Any] = {}
    user_override: dict[str, Any] = {}

    if config_path is not None:
        if config_path.is_file() and tomllib is not None:
            with open(config_path, "rb") as f:
                base_override = tomllib.load(f)
    else:
        bundled = _find_config_file()
        if bundled and bundled.is_file() and tomllib is not None:
            with open(bundled, "rb") as f:
                base_override = tomllib.load(f)

        user_cfg_path = get_user_config_path()
        if user_cfg_path.is_file() and tomllib is not None:
            with open(user_cfg_path, "rb") as f:
                user_override = tomllib.load(f)

    config = _deep_merge(DEFAULTS, base_override)
    if user_override:
        config = _deep_merge(config, user_override)

    # Resolve meme directory
    if not config["paths"]["meme_dir"]:
        local_app_data = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
        vihara_memes = Path(local_app_data) / "Vihara" / "memes"
        bihari_memes = Path(local_app_data) / "Bihari" / "memes"
        if not vihara_memes.exists() and bihari_memes.exists():
            config["paths"]["meme_dir"] = str(bihari_memes)
        else:
            config["paths"]["meme_dir"] = str(vihara_memes)

    return config
