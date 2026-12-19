"""Parse website share links and register the handler on Windows."""

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from kaokey.config.constants import APPLICATION_NAME

SHARE_SCHEME = "kaokey:"
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


def valid_share_token(token: str) -> bool:
    return re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is not None


def validate_share_origin(origin: str) -> str:
    site = urlsplit(origin)
    valid_scheme = site.scheme == "https" or (
        site.scheme == "http" and site.hostname in LOOPBACK_HOSTS
    )
    if (
        not valid_scheme or not site.hostname
        or site.username is not None or site.password is not None
        or site.path or site.query or site.fragment
        or not re.fullmatch(r"https?://[A-Za-z0-9.\[\]:-]+", origin)
        or site.port == 0
    ):
        raise ValueError(f"Invalid {APPLICATION_NAME} website address.")
    return origin


def community_origin() -> str:
    return validate_share_origin(os.getenv("KAOKEY_COMMUNITY_URL", "http://localhost:5173").rstrip("/"))


@dataclass(frozen=True)
class ShareLink:
    origin: str
    token: str

    @classmethod
    def parse(cls, uri: str) -> "ShareLink":
        try:
            parsed = urlsplit(uri)
            params = parse_qs(parsed.query, strict_parsing=True, max_num_fields=2)
            (origin,) = params["origin"]
            (token,) = params["token"]
            if (
                parsed.scheme != "kaokey" or parsed.netloc != "share"
                or parsed.path not in ("", "/") or parsed.fragment
                or not valid_share_token(token)
            ):
                raise ValueError
            validate_share_origin(origin)
        except (ValueError, KeyError) as error:
            raise ValueError(f"Invalid {APPLICATION_NAME} link.") from error
        return cls(origin, token)


def register_windows_handler() -> None:
    if sys.platform != "win32":
        return

    import winreg

    executable = Path(sys.executable)
    if getattr(sys, "frozen", False):
        command = f'"{executable}" "%1"'
    else:
        windowed = executable.with_name("pythonw.exe")
        if windowed.is_file():
            executable = windowed
        command = f'"{executable}" -m kaokey.main "%1"'

    protocol_path = r"Software\Classes\kaokey"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, protocol_path) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f"URL:{APPLICATION_NAME}")
        winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, protocol_path + r"\shell\open\command") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, command)
