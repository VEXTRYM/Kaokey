import json
from pathlib import Path

from kaokey.config.constants import (
    APPLICATION_NAME,
    DATA_FORMAT_VERSION,
    MAX_MAIN_TAGS,
    MAX_TAG_LENGTH,
)
from kaokey.core.models import (
    KaokeyData,
    Kaomoji,
    KaomojiList,
)
from kaokey.core.validators import (
    validate_kaomoji_content,
)
from kaokey.persistence import storage
from kaokey.persistence.storage import validate_library_data, write_library_file

MAX_IMPORT_BYTES = 16 * 1024 * 1024


def export_path(path: str) -> Path:
    target = Path(path)
    if target.suffix.lower() != ".json":
        target = target.with_name(target.name + ".json")
    for protected in (storage.DATA_PATH, storage.DEFAULT_DATA_PATH):
        if target.resolve() == protected.resolve() or (
            target.exists() and protected.exists() and target.samefile(protected)
        ):
            raise ValueError(f"Choose a different file. This is a {APPLICATION_NAME} library.")
    return target


def export_kaomoji_list(
    path: str,
    kaomoji_list: KaomojiList,
) -> Path:
    try:
        file_path = export_path(path)
        if file_path != Path(path) and file_path.exists():
            raise ValueError(f"Export file already exists: {file_path}")
    except OSError as error:
        raise ValueError(f"Could not check export path: {error}") from error

    export_list = make_export_list(kaomoji_list)

    export_data: KaokeyData = {
        "format_version": DATA_FORMAT_VERSION,
        "active_list": export_list["name"],
        "lists": [export_list],
    }

    try:
        write_library_file(export_data, file_path, compact=True, max_bytes=MAX_IMPORT_BYTES)

    except OSError as error:
        raise ValueError("Could not export list: " f"{error}") from error

    return file_path


def import_kaomoji_list(
    path: str,
) -> KaomojiList:
    file_path = Path(path)

    try:
        with file_path.open("rb") as file:
            content = file.read(MAX_IMPORT_BYTES + 1)
        if len(content) > MAX_IMPORT_BYTES:
            raise ValueError("Import file exceeds 16 MiB.")
        raw_data = json.loads(content.decode("utf-8"))
    except RecursionError as error:
        raise ValueError("Import JSON is nested too deeply.") from error

    except json.JSONDecodeError as error:
        raise ValueError("File is not valid JSON.") from error

    except OSError as error:
        raise ValueError("Could not read file: " f"{error}") from error

    # An exported list is a library containing exactly one list.
    library = validate_library_data(raw_data)

    if len(library["lists"]) != 1:
        raise ValueError(
            "Import List can import only one list at a time."
        )

    raw_list = library["lists"][0]

    name = raw_list["name"].strip()
    if not name:
        raise ValueError("List name cannot be empty.")

    main_tags = raw_list["main_tags"]
    if len(main_tags) > MAX_MAIN_TAGS:
        raise ValueError("Imported list contains too many main tags.")
    if len(set(main_tags)) != len(main_tags):
        raise ValueError("Duplicate main tag.")
    for tag in main_tags:
        if len(tag) > MAX_TAG_LENGTH:
            raise ValueError(f'Main tag "{tag}" is too long.')

    kaomoji_items: list[Kaomoji] = []
    existing_names: set[str] = set()
    for index, raw_item in enumerate(raw_list["kaomoji"], 1):
        item_name = raw_item["name"]
        text = raw_item["text"]
        tags = raw_item["tags"]
        error = validate_kaomoji_content(
            text,
            tags,
        )

        if error is not None:
            raise ValueError(f"Kaomoji {index}: " f"{error}")

        normalized_name = item_name.casefold()

        if item_name and normalized_name in existing_names:
            raise ValueError("Duplicate kaomoji name: " f"{item_name}")

        if item_name:
            existing_names.add(normalized_name)

        item: Kaomoji = {
            "name": item_name,
            "text": text,
            "tags": list(tags),
            "favorite": False,
        }

        kaomoji_items.append(item)

    return {
        "name": name,
        "main_tags": main_tags,
        "kaomoji": kaomoji_items,
    }


def make_export_list(
    kaomoji_list: KaomojiList,
) -> KaomojiList:
    export_kaomoji: list[Kaomoji] = []

    for kaomoji in kaomoji_list["kaomoji"]:
        export_item: Kaomoji = {
            "name": kaomoji.get(
                "name",
                "",
            ),
            "text": kaomoji["text"],
            "tags": list(
                kaomoji.get(
                    "tags",
                    [],
                )
            ),
            "favorite": False,
        }

        export_kaomoji.append(export_item)

    return {
        "name": kaomoji_list["name"],
        "main_tags": list(kaomoji_list["main_tags"]),
        "kaomoji": export_kaomoji,
    }
