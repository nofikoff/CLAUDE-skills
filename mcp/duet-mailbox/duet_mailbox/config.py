"""State directory and config.json of the Duet mailbox (data-model.md §config.json).

Python 3.9, stdlib only: duetctl.py and hook.py run on the system interpreter (ADR-012).
"""
import dataclasses
import json
import os
import stat
import tempfile
from pathlib import Path
from typing import NamedTuple, Optional, Tuple

ENV_HOME = "DUET_MAILBOX_HOME"
DEFAULT_PORT = 8932
DIR_MODE = 0o700
FILE_MODE = 0o600


class ConfigError(Exception):
    """config.json cannot be used; the message never carries a value from the file."""


class Paths(NamedTuple):
    home: Path
    db: Path
    spool: Path
    sock: Path
    config: Path
    logs: Path
    tunnel_config: Path


@dataclasses.dataclass(frozen=True)
class Config:
    token: Optional[str] = None
    host: Optional[str] = None
    port: int = DEFAULT_PORT
    tunnel_name: Optional[str] = None
    credentials_file: Optional[str] = None
    # Absolute paths: launchd starts the mailbox with a PATH that holds none of them.
    uv: Optional[str] = None
    gitleaks: Optional[str] = None
    cloudflared: Optional[str] = None


def state_dir() -> Path:
    explicit = os.environ.get(ENV_HOME)
    return Path(explicit) if explicit else Path.home() / ".claude" / "duet-mailbox"


def claude_sessions_dir() -> Path:
    """Where Claude Code keeps one file per live session; launchd starts the mailbox without CLAUDE_CONFIG_DIR."""
    explicit = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(explicit) if explicit else Path.home() / ".claude") / "sessions"


def paths(home: Optional[Path] = None) -> Paths:
    home = Path(home) if home is not None else state_dir()
    return Paths(home=home, db=home / "mailbox.db", spool=home / "spool", sock=home / "hook.sock",
                 config=home / "config.json", logs=home / "logs", tunnel_config=home / "cloudflared.yml")


def ensure_state_dir(home: Optional[Path] = None) -> Paths:
    layout = paths(home)
    for directory in (layout.home, layout.spool, layout.logs):
        os.makedirs(directory, mode=DIR_MODE, exist_ok=True)
        # makedirs applies the umask and leaves an existing directory as it was.
        os.chmod(directory, DIR_MODE)
    return layout


def _check_mode(path: Path, st: os.stat_result) -> None:
    current = stat.S_IMODE(st.st_mode)
    if current & ~FILE_MODE:
        raise ConfigError(f"{path} has mode {current:04o}, wider than {FILE_MODE:04o}: not read; "
                          f"run chmod 600 on it")


def _parse(path: Path, text: str) -> Config:
    try:
        data = json.loads(text)
    except ValueError:
        raise ConfigError(f"{path} is not valid JSON") from None
    if not isinstance(data, dict):
        raise ConfigError(f"{path} does not hold a JSON object")
    values = {}
    for field in dataclasses.fields(Config):
        if field.name not in data:
            continue
        value = data[field.name]
        if field.name == "port":
            if not isinstance(value, int) or isinstance(value, bool) or not 0 < value < 65536:
                raise ConfigError(f"{path}: port is not a TCP port number")
        elif value is not None and not isinstance(value, str):
            raise ConfigError(f"{path}: {field.name} is neither a string nor null")
        values[field.name] = value
    return Config(**values)


def _read(path: Path) -> Tuple[Config, os.stat_result]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            st = os.fstat(handle.fileno())
            _check_mode(path, st)
            text = handle.read()
    except FileNotFoundError:
        raise ConfigError(f"{path} does not exist") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path} cannot be read: {exc.__class__.__name__}") from None
    return _parse(path, text), st


def load(path: Path) -> Config:
    return _read(path)[0]


def save(settings: Config, path: Path) -> None:
    """Readers see the old file or the new one, never a partial write, and never a moment wider than 0600."""
    path = Path(path)
    fd, temp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))  # mkstemp creates 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(dataclasses.asdict(settings), handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except FileNotFoundError:
            pass
        raise


class TokenReader:
    """Current token of config.json, re-read only when the file changes, so a rotation applies without restart.

    Change is (inode, mtime_ns, mode): `save` replaces the inode, a hand edit moves mtime, and a chmod wider than
    0600 must stop authorising even though it leaves mtime alone. None while the file is missing or refused.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        self._key: Optional[Tuple[int, int, int]] = None
        self._token: Optional[str] = None

    def __call__(self) -> Optional[str]:
        # Why a file is refused is `duetctl status`'s to report: it checks the mode and reads the file itself.
        try:
            st = os.stat(self.path)
        except OSError:
            self._key, self._token = None, None
            return None
        key = (st.st_ino, st.st_mtime_ns, st.st_mode)
        if key != self._key:
            try:
                settings, read_st = _read(self.path)
            except ConfigError:
                self._key, self._token = key, None
                return None
            self._key = (read_st.st_ino, read_st.st_mtime_ns, read_st.st_mode)
            self._token = settings.token
        return self._token


def token_reader(path: Path) -> TokenReader:
    return TokenReader(path)
