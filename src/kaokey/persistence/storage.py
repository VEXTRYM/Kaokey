import json
import os
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import cast

from kaokey.config.constants import (
    APPLICATION_NAME,
    DATA_FORMAT_VERSION,
    DATA_PATH,
    DEFAULT_DATA_PATH,
    DEFAULT_LIST_NAME,
)
from kaokey.core.models import (
    KaokeyData,
    Kaomoji,
    KaomojiList,
)


def create_default_data(
    main_tags: list[str] | None = None,
    kaomoji: list[Kaomoji] | None = None,
) -> KaokeyData:
    if main_tags is None:
        main_tags = []

    if kaomoji is None:
        kaomoji = []

    default_list: KaomojiList = {
        "name": DEFAULT_LIST_NAME,
        "main_tags": main_tags,
        "kaomoji": kaomoji,
    }

    return {
        "format_version": (DATA_FORMAT_VERSION),
        "active_list": (DEFAULT_LIST_NAME),
        "lists": [default_list],
    }


def ensure_user_data_file(
    data_path: Path | None = None,
    default_data_path: Path | None = None,
) -> None:
    """Create the writable user library without overwriting user data."""
    data_path = data_path or DATA_PATH
    default_data_path = default_data_path or DEFAULT_DATA_PATH
    if data_path.exists():
        return

    data_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    # In source mode this is the project's existing data/kaomoji.json.
    # In a packaged build it is the bundled read-only default library.
    # Copying it on first run gives a fresh installation its initial content.
    if default_data_path.exists():
        with default_data_path.open(encoding="utf-8") as seed:
            write_library_file(validate_library_data(json.load(seed)), data_path)
        return

    write_library_file(
        create_default_data(),
        data_path,
    )


def validate_library_data(
    raw_data: object,
) -> KaokeyData:
    """Accept only the versioned, multi-list Kaokey JSON structure."""
    if (
        not isinstance(raw_data, dict)
        or type(raw_data.get("format_version")) is not int
        or raw_data["format_version"] != DATA_FORMAT_VERSION
        or not isinstance(raw_data.get("active_list"), str)
        or not isinstance(raw_data.get("lists"), list)
    ):
        raise ValueError(f"Invalid {APPLICATION_NAME} library format.")

    for list_index, raw_list in enumerate(raw_data["lists"], 1):
        if (
            not isinstance(raw_list, dict)
            or not isinstance(raw_list.get("name"), str)
            or not isinstance(raw_list.get("main_tags"), list)
            or not isinstance(raw_list.get("kaomoji"), list)
            or not all(isinstance(tag, str) for tag in raw_list["main_tags"])
        ):
            raise ValueError(f"Invalid {APPLICATION_NAME} library format.")

        _check_unicode([raw_list["name"], *raw_list["main_tags"]], f"List {list_index}")
        for index, item in enumerate(raw_list["kaomoji"], 1):
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("name"), str)
                or not isinstance(item.get("text"), str)
                or not isinstance(item.get("tags"), list)
                or not all(isinstance(tag, str) for tag in item["tags"])
            ):
                raise ValueError(f"Invalid {APPLICATION_NAME} library format.")

            _check_unicode(
                [item["name"], item["text"], *item["tags"]],
                f"List {list_index}, kaomoji {index}",
            )

    _check_unicode([raw_data["active_list"]], "Active list")
    return cast(KaokeyData, raw_data)


def _check_unicode(values: list[str], location: str) -> None:
    try:
        for value in values:
            value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError(f"{location} contains invalid Unicode.") from error


def load_data(*, read_only: bool = False) -> KaokeyData:
    if not read_only:
        ensure_user_data_file()
    path = DATA_PATH if DATA_PATH.exists() else DEFAULT_DATA_PATH

    try:
        with path.open(encoding="utf-8") as file:
            raw_data = json.load(file)
    except RecursionError as error:
        raise ValueError("Library JSON is nested too deeply.") from error

    data = validate_library_data(raw_data)

    changed = False

    # A valid library should always
    # contain at least one list.

    if not data["lists"]:
        default_list: KaomojiList = {
            "name": DEFAULT_LIST_NAME,
            "main_tags": [],
            "kaomoji": [],
        }

        data["lists"].append(default_list)

        data["active_list"] = DEFAULT_LIST_NAME

        changed = True

    # Make sure active_list actually
    # points to an existing list.

    list_names = {kaomoji_list["name"] for kaomoji_list in data["lists"]}

    if data["active_list"] not in list_names:
        data["active_list"] = data["lists"][0]["name"]

        changed = True

    if changed and not read_only:
        save_data(data)

    return data


def restore_default_library() -> Path:
    """Retain the unreadable original before atomically installing a fresh seed."""
    with DEFAULT_DATA_PATH.open(encoding="utf-8") as file:
        seed = validate_library_data(json.load(file))
    backup_path: Path | None = None
    try:
        with DATA_PATH.open("rb") as source, NamedTemporaryFile(
            dir=DATA_PATH.parent, prefix="kaomoji-backup-", suffix=".json", delete=False,
        ) as backup:
            backup_path = Path(backup.name)
            shutil.copyfileobj(source, backup)
            backup.flush()
            os.fsync(backup.fileno())
    except OSError:
        if backup_path is not None:
            backup_path.unlink(missing_ok=True)
        raise
    write_library_file(seed, DATA_PATH)
    return backup_path


def save_data(
    data: KaokeyData,
) -> None:
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    write_library_file(data, DATA_PATH)


def write_library_file(
    data: KaokeyData, path: Path, *, compact: bool = False, max_bytes: int | None = None,
) -> None:
    """Publish a complete library file after writing it beside its destination."""
    temporary_path: Path | None = None
    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            json.dump(
                data,
                file,
                ensure_ascii=False,
                indent=None if compact else 4,
                separators=(",", ":") if compact else None,
            )

            file.flush()
            if max_bytes is not None and os.fstat(file.fileno()).st_size > max_bytes:
                raise ValueError("This list exceeds the import size limit. Split it into smaller lists.")
            os.fsync(file.fileno())

        os.replace(
            temporary_path,
            path,
        )

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
