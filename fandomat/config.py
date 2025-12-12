from __future__ import annotations

import json
import os
import shutil
import contextlib
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterable

import logging

log = logging.getLogger("fandomat")

# Defaults expected by the backend
DEFAULT_WS_URL = "wss://api.yaxshi.link/ws/fandomats"
DEFAULT_FANDOMAT_ID = 4
DEFAULT_DEVICE_TOKEN = "LJE-rsXEIQuhFifL_F7DbEZ5VCofU_0cR9bb1fQ1S88"

CONFIG_SCHEMA: Dict[str, type] = {
    "WS_URL": str,
    "FANDOMAT_ID": int,
    "DEVICE_TOKEN": str,
    "SCANNER_PORT": str,
    "ARDUINO_PORT": str,
    "BAUDRATE_SCANNER": int,
    "BAUDRATE_ARDUINO": int,
}


def _install_root() -> Path:
    """Resolve installation root independent of cwd.

    Priority:
    1. Environment variable YAXSHILINK_ROOT (useful for tests/service wrappers).
    2. Repository/installed app root (parent of this file's package dir).
    3. Fallback to ~/.yaxshilink/app (or %LOCALAPPDATA%/yaxshilink/app on Windows).
    """

    env = os.environ.get("YAXSHILINK_ROOT")
    if env:
        return Path(env).expanduser()

    pkg_root = Path(__file__).resolve().parent.parent
    if (pkg_root / "config.json").exists() or (pkg_root / "logs").exists():
        return pkg_root

    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "yaxshilink" / "app"
    return Path.home() / ".yaxshilink" / "app"


CONFIG_PATH = _install_root() / "config.json"
CONFIG_LOCK = CONFIG_PATH.with_suffix(".lock")


@contextmanager
def _file_lock(path: Path, shared: bool = False):
    """Cross-platform best-effort file lock using fcntl/msvcrt.

    The lock file lives next to config.json to avoid cwd surprises. Failures to lock
    are logged but do not crash the runtime.
    """

    fh = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = path.open("a+")
        try:
            if os.name == "nt":
                import msvcrt

                mode = msvcrt.LK_NBRLCK if shared else msvcrt.LK_NBLCK
                # lock the first byte; file size is irrelevant
                msvcrt.locking(fh.fileno(), mode, 1)
            else:
                import fcntl

                mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
                fcntl.flock(fh, mode)
        except Exception as lock_err:  # pragma: no cover - platform specific
            log.warning(f"Could not obtain config lock {path}: {lock_err}")
        yield
    finally:
        if fh:
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fh, fcntl.LOCK_UN)
            except Exception:
                pass
            fh.close()


def _mask_token(token: str) -> str:
    if not token:
        return ""
    if len(token) <= 8:
        return "*" * len(token)
    return f"{token[:4]}...{token[-4:]}"


def _validate(cfg: dict, required_only: Iterable[str] | None = None) -> dict:
    errors = []
    required_keys = required_only or ("WS_URL", "FANDOMAT_ID", "DEVICE_TOKEN")
    for key in required_keys:
        if key not in cfg:
            errors.append(f"missing {key}")
        elif not isinstance(cfg[key], CONFIG_SCHEMA[key]):
            errors.append(f"{key} must be {CONFIG_SCHEMA[key].__name__}")
    for key, expected_type in CONFIG_SCHEMA.items():
        if key in cfg and cfg[key] is not None and not isinstance(cfg[key], expected_type):
            errors.append(f"{key} must be {expected_type.__name__}")
    if errors:
        raise ValueError("; ".join(errors))
    return cfg


def _atomic_write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    tmp.replace(path)


def load_existing_config(validate: bool = True) -> dict:
    """Load config safely with validation and corruption backup."""

    if not CONFIG_PATH.exists():
        return {}

    with _file_lock(CONFIG_LOCK, shared=True):
        try:
            content = CONFIG_PATH.read_text(encoding="utf-8")
            cfg = json.loads(content)
            if validate:
                _validate(cfg)
            return cfg
        except json.JSONDecodeError as e:
            backup = CONFIG_PATH.with_suffix(".bak")
            log.error(f"Corrupt config.json detected: {e}. Backing up to {backup}")
            try:
                shutil.copy2(CONFIG_PATH, backup)
            except Exception:
                pass
            return {}
        except ValueError as e:
            backup = CONFIG_PATH.with_suffix(".bak")
            log.error(f"Invalid config schema: {e}. Backing up to {backup}")
            with contextlib.suppress(Exception):
                shutil.copy2(CONFIG_PATH, backup)
            return {}
        except Exception as e:  # pragma: no cover - unexpected I/O errors
            log.error(f"Failed to read config: {e}")
            return {}


def update_config(patch: dict) -> dict:
    """Merge and persist config values into config.json using atomic, locked writes."""
    current = load_existing_config(validate=False)
    current.update(patch)
    _validate(current, required_only=("WS_URL", "FANDOMAT_ID", "DEVICE_TOKEN"))
    with _file_lock(CONFIG_LOCK, shared=False):
        _atomic_write_json(CONFIG_PATH, current)
    log.info(f"Updated configuration at {CONFIG_PATH.resolve()}")
    return current


def ensure_server_config_interactive() -> dict:
    """Prompt for WS_URL, FANDOMAT_ID, DEVICE_TOKEN and save to config.json."""
    existing = load_existing_config(validate=False)

    def ask_str(prompt: str, default: str) -> str:
        s = input(f"{prompt} [{default}]: ").strip()
        return s or default

    def ask_int(prompt: str, default: int) -> int:
        while True:
            s = input(f"{prompt} [{default}]: ").strip()
            if not s:
                return default
            try:
                return int(s)
            except ValueError:
                print("Please enter a valid integer.")

    ws_url_default = existing.get("WS_URL", DEFAULT_WS_URL)
    fandomat_default = int(existing.get("FANDOMAT_ID", DEFAULT_FANDOMAT_ID))
    token_default = existing.get("DEVICE_TOKEN", DEFAULT_DEVICE_TOKEN)

    while True:
        ws_url = ask_str("WS_URL (WebSocket URL)", ws_url_default)
        if ws_url.startswith("ws://") or ws_url.startswith("wss://"):
            break
        print("URL must start with ws:// or wss://")

    fandomat_id = ask_int("FANDOMAT_ID (integer)", fandomat_default)

    token_prompt_default = _mask_token(token_default) if token_default else ""
    token_in = input(f"DEVICE_TOKEN [{token_prompt_default}]: ").strip()
    device_token = token_in or token_default

    data = {
        "WS_URL": ws_url,
        "FANDOMAT_ID": fandomat_id,
        "DEVICE_TOKEN": device_token,
    }

    with _file_lock(CONFIG_LOCK, shared=False):
        _atomic_write_json(CONFIG_PATH, data)
    log.info(f"Saved configuration to {CONFIG_PATH.resolve()}")
    return data


def _is_complete(cfg: dict) -> bool:
    return bool(cfg.get("WS_URL") and cfg.get("FANDOMAT_ID") is not None and cfg.get("DEVICE_TOKEN"))


def ensure_server_config(setup: bool = False) -> dict:
    """Ensure configuration exists.

    - If setup=True or config missing/incomplete: prompt interactively and save.
    - Else: return existing config without prompting.
    """
    current = load_existing_config(validate=False)
    if setup or not _is_complete(current):
        return ensure_server_config_interactive()
    return _validate(current)
