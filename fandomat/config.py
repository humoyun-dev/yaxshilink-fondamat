from __future__ import annotations

import json
import logging
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict

log = logging.getLogger("fandomat")

APP_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(os.environ.get("YAXSHILINK_CONFIG_DIR", APP_ROOT)).expanduser()
CONFIG_PATH = CONFIG_DIR / "config.json"
CONFIG_BAK_PATH = CONFIG_DIR / "config.json.bak"
CONFIG_LOCK = CONFIG_DIR / ".config.lock"

DEFAULT_WS_URL = "wss://api.yaxshi.link/ws/fandomats"
DEFAULT_FANDOMAT_ID = 4
DEFAULT_DEVICE_TOKEN = "LJE-rsXEIQuhFifL_F7DbEZ5VCofU_0cR9bb1fQ1S88"

CONFIG_SCHEMA = {
    "WS_URL": str,
    "FANDOMAT_ID": int,
    "DEVICE_TOKEN": str,
    "SCANNER_PORT": str,
    "ARDUINO_PORT": str,
    "BAUDRATE_SCANNER": int,
    "BAUDRATE_ARDUINO": int,
}


def _ensure_config_dir() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


@contextmanager
def _locked(timeout: float = 5.0):
    """Cross-platform advisory lock around config operations."""

    _ensure_config_dir()
    lock_file = CONFIG_LOCK
    start = time.monotonic()
    fh = lock_file.open("a+b")
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except (BlockingIOError, OSError):
                if time.monotonic() - start > timeout:
                    raise TimeoutError("Could not acquire config lock")
                time.sleep(0.05)
        yield
    finally:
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


def _atomic_write(data: str) -> None:
    tmp = CONFIG_PATH.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(CONFIG_PATH)


def _backup_corrupt(reason: str) -> None:
    try:
        if CONFIG_PATH.exists():
            CONFIG_PATH.replace(CONFIG_BAK_PATH)
            log.error(f"config.json was moved to backup due to: {reason}")
    except Exception as exc:  # pragma: no cover - best effort
        log.error(f"Failed to backup corrupt config: {exc}")


def _validate(cfg: Dict[str, Any], *, require_complete: bool = False) -> Dict[str, Any]:
    errors = []
    validated: Dict[str, Any] = {}
    for key, typ in CONFIG_SCHEMA.items():
        if key not in cfg:
            if require_complete:
                errors.append(f"Missing {key}")
            continue
        val = cfg.get(key)
        if val is None:
            if require_complete:
                errors.append(f"Missing {key}")
            continue
        if typ is int and isinstance(val, str):
            try:
                val = int(val)
            except ValueError:
                pass
        if not isinstance(val, typ):
            errors.append(f"{key} expected {typ.__name__}, got {type(val).__name__}")
            continue
        validated[key] = val
    if errors:
        raise ValueError("; ".join(errors))
    return validated


def load_existing_config(require_complete: bool = False) -> dict:
    """Safely load config.json with validation and corruption fallback."""

    _ensure_config_dir()
    if not CONFIG_PATH.exists():
        return {}
    try:
        with _locked():
            raw = CONFIG_PATH.read_text(encoding="utf-8")
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        _backup_corrupt(f"JSON decode error: {exc}")
        return {}
    except TimeoutError:
        log.error("Timeout acquiring config lock for read")
        return {}
    except Exception as exc:
        log.error(f"Failed to read config: {exc}")
        return {}

    try:
        _validate(data, require_complete=require_complete)
    except ValueError as exc:
        log.error(f"Invalid config: {exc}")
        if require_complete:
            _backup_corrupt(f"invalid schema: {exc}")
            return {}
    return data


def update_config(patch: dict, *, require_complete: bool = False) -> dict:
    """Merge and persist config values into config.json using atomic write."""

    cfg = load_existing_config()
    cfg.update(patch)
    try:
        _validate(cfg, require_complete=require_complete)
    except ValueError as exc:
        log.error(f"Refusing to save invalid config: {exc}")
        raise

    payload = json.dumps(cfg, ensure_ascii=False, indent=2)
    try:
        with _locked():
            _atomic_write(payload)
        log.info(f"Updated configuration at {CONFIG_PATH}")
    except TimeoutError as exc:
        log.error(f"Failed to acquire config lock for write: {exc}")
    except Exception as exc:
        log.error(f"Failed to update {CONFIG_PATH}: {exc}")
    return cfg


def _mask_token(token: str) -> str:
    if not token:
        return ""
    if len(token) <= 8:
        return "*" * len(token)
    return f"{token[:4]}...{token[-4:]}"


def ensure_server_config_interactive() -> dict:
    """Prompt for WS_URL, FANDOMAT_ID, DEVICE_TOKEN and save to config.json."""

    existing = load_existing_config()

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

    try:
        update_config(data)
        log.info(f"Saved configuration to {CONFIG_PATH}")
    except Exception as exc:
        log.error(f"Failed to write {CONFIG_PATH}: {exc}")

    return data


def _is_complete(cfg: dict) -> bool:
    try:
        _validate(cfg, require_complete=True)
        return True
    except Exception:
        return False


def ensure_server_config(setup: bool = False) -> dict:
    """Ensure configuration exists.

    - If setup=True or config missing/incomplete: prompt interactively and save.
    - Else: return existing config without prompting.
    """

    current = load_existing_config()
    if setup or not _is_complete(current):
        return ensure_server_config_interactive()
    return current
