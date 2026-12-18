from collections.abc import Callable, Iterator
from contextlib import contextmanager

from kaokey.config.constants import MAX_MAIN_TAGS
from kaokey.core.library import (
    MergeReport,
    add_imported_list,
    create_kaomoji_list,
    delete_kaomoji_list,
    find_list,
    get_active_list,
    get_list_names,
    merge_kaomoji_lists,
    rename_kaomoji_list,
    set_active_list,
)
from kaokey.core.models import (
    KaokeyData,
    Kaomoji,
    KaomojiInput,
    KaomojiList,
)
from kaokey.persistence.storage import load_data, save_data

SaveCallback = Callable[[KaokeyData], None]


class LibrarySaveError(OSError):
    """A change was rolled back because its library could not be saved."""


class AppState:
    def __init__(
        self,
        data: KaokeyData,
        save_callback: SaveCallback = save_data,
    ) -> None:
        self.data = data
        self._save_callback = save_callback
        self.next_favorite_order = 1

        if any(item.get("favorite") and type(item.get("favorite_order")) is not int
               for item in self.kaomoji):
            with self._change():
                self._initialize_favorites()
        else:
            self._initialize_favorites()

    @classmethod
    def load(cls) -> "AppState":
        return cls(load_data())

    # =============================
    # Active list access
    # =============================

    @property
    def current_list(self) -> KaomojiList:
        return get_active_list(self.data)

    @property
    def main_tags(self) -> list[str]:
        return self.current_list["main_tags"]

    @property
    def kaomoji(self) -> list[Kaomoji]:
        return self.current_list["kaomoji"]

    @property
    def active_list_name(self) -> str:
        return self.data["active_list"]

    @property
    def list_names(self) -> list[str]:
        return get_list_names(self.data)

    def find_list(
        self,
        name: str,
    ) -> KaomojiList | None:
        return find_list(
            self.data,
            name,
        )

    # =============================
    # Persistence
    # =============================

    def save(self) -> None:
        try:
            self._save_callback(self.data)
        except (OSError, ValueError, RecursionError) as error:
            raise LibrarySaveError(f"Could not save the library. {error}") from error

    @contextmanager
    def _change(self) -> Iterator[None]:
        # The editor and both browsers retain references to lists and items.
        # Undo in place, including favorite migration on a newly selected list.
        active = self.active_list_name
        order = self.next_favorite_order
        lists = self.data["lists"]
        previous = lists.copy()
        contents = [
            (entry, entry["name"], entry["main_tags"].copy(), entry["kaomoji"].copy())
            for entry in previous
        ]
        # Item tags are replaced as a whole, never edited in place.
        items = [(item, item.copy()) for entry in previous for item in entry["kaomoji"]]
        try:
            yield
            self.save()
        except Exception:
            self.data["lists"] = lists
            lists[:] = previous
            self.data["active_list"] = active
            self.next_favorite_order = order
            for entry, name, tags, faces in contents:
                entry["name"] = name
                entry["main_tags"][:] = tags
                entry["kaomoji"][:] = faces
            for item, original in items:
                item.pop("favorite", None)
                item.pop("favorite_order", None)
                item.update(original)
            raise

    # =============================
    # Favorites
    # =============================

    def _initialize_favorites(
        self,
    ) -> bool:
        highest_order = 0
        changed = False

        for kaomoji in self.kaomoji:
            if not kaomoji.get(
                "favorite",
                False,
            ):
                continue

            favorite_order = kaomoji.get("favorite_order")

            if isinstance(
                favorite_order,
                int,
            ) and not isinstance(
                favorite_order,
                bool,
            ):
                highest_order = max(
                    highest_order,
                    favorite_order,
                )

        for kaomoji in self.kaomoji:
            if not kaomoji.get(
                "favorite",
                False,
            ):
                continue

            favorite_order = kaomoji.get("favorite_order")

            if not isinstance(
                favorite_order,
                int,
            ) or isinstance(
                favorite_order,
                bool,
            ):
                highest_order += 1

                kaomoji["favorite_order"] = highest_order

                changed = True

        self.next_favorite_order = highest_order + 1

        return changed

    def toggle_favorite(
        self,
        kaomoji: Kaomoji,
    ) -> bool:
        is_favorite = kaomoji.get(
            "favorite",
            False,
        )

        with self._change():
            if is_favorite:
                kaomoji["favorite"] = False

                kaomoji.pop(
                    "favorite_order",
                    None,
                )

                new_state = False

            else:
                kaomoji["favorite"] = True

                kaomoji["favorite_order"] = self.next_favorite_order

                self.next_favorite_order += 1
                new_state = True

        return new_state

    # =============================
    # Kaomoji CRUD
    # =============================

    def existing_kaomoji_names(
        self,
        exclude: Kaomoji | None = None,
    ) -> set[str]:
        return {
            kaomoji["name"].casefold()
            for kaomoji in self.kaomoji
            if (kaomoji["name"] and kaomoji is not exclude)
        }

    def add_kaomoji(
        self,
        input_data: KaomojiInput,
    ) -> Kaomoji:
        new_kaomoji: Kaomoji = {
            "name": input_data["name"],
            "text": input_data["text"],
            "tags": list(input_data["tags"]),
            "favorite": False,
        }

        with self._change():
            self.kaomoji.append(new_kaomoji)

        return new_kaomoji

    def update_kaomoji(
        self,
        kaomoji: Kaomoji,
        input_data: KaomojiInput,
    ) -> None:
        with self._change():
            kaomoji["name"] = input_data["name"]

            kaomoji["text"] = input_data["text"]

            kaomoji["tags"] = list(input_data["tags"])

            # favorite and favorite_order are
            # deliberately preserved.

    def delete_kaomoji(
        self,
        kaomoji: Kaomoji,
    ) -> None:
        for index, item in enumerate(self.kaomoji):
            if item is kaomoji:
                with self._change():
                    del self.kaomoji[index]
                return

        raise ValueError("Kaomoji is not in the active list.")

    # =============================
    # Main tags
    # =============================

    def add_main_tag(
        self,
        tag: str,
    ) -> bool:
        if not tag:
            return False

        if tag in self.main_tags:
            return False

        if len(self.main_tags) >= MAX_MAIN_TAGS:
            raise ValueError("Maximum number of main " f"tags is {MAX_MAIN_TAGS}.")

        with self._change():
            self.main_tags.append(tag)

        return True

    def remove_main_tag(
        self,
        tag: str,
    ) -> bool:
        if tag not in self.main_tags:
            return False

        with self._change():
            self.main_tags.remove(tag)

        return True

    def move_main_tag(
        self,
        tag: str,
        new_index: int,
    ) -> bool:
        if tag not in self.main_tags:
            return False

        current_index = self.main_tags.index(tag)

        new_index = max(
            0,
            min(
                new_index,
                len(self.main_tags) - 1,
            ),
        )

        if current_index == new_index:
            return False

        with self._change():
            self.main_tags.pop(current_index)
            self.main_tags.insert(new_index, tag)

        return True

    # =============================
    # Lists
    # =============================

    def switch_list(
        self,
        name: str,
    ) -> bool:
        if name == self.active_list_name:
            return False

        with self._change():
            set_active_list(
                self.data,
                name,
            )

            self._initialize_favorites()

        return True

    def create_list(
        self,
        name: str,
    ) -> KaomojiList:
        with self._change():
            new_list = create_kaomoji_list(
                self.data,
                name,
            )

            self.data["active_list"] = new_list["name"]

            self._initialize_favorites()

        return new_list

    def rename_list(
        self,
        old_name: str,
        new_name: str,
    ) -> KaomojiList:
        with self._change():
            renamed_list = rename_kaomoji_list(
                self.data,
                old_name,
                new_name,
            )

        return renamed_list

    def delete_list(
        self,
        name: str,
    ) -> bool:
        was_active = name == self.active_list_name

        with self._change():
            delete_kaomoji_list(
                self.data,
                name,
            )

            if was_active:
                self._initialize_favorites()

        return was_active

    # =============================
    # Import / merge
    # =============================

    def import_as_new_list(
        self,
        imported_list: KaomojiList,
    ) -> KaomojiList:
        with self._change():
            new_list = add_imported_list(
                self.data,
                imported_list,
            )

            self.data["active_list"] = new_list["name"]

            self._initialize_favorites()

        return new_list

    def merge_into_current_list(
        self,
        imported_list: KaomojiList,
    ) -> MergeReport:
        with self._change():
            report = merge_kaomoji_lists(
                self.current_list,
                imported_list,
            )

        return report

    def reset_all_lists(
        self,
        default_list: KaomojiList,
    ) -> KaomojiList:
        replacement_data: KaokeyData = {
            "format_version": self.data["format_version"],
            "active_list": "",
            "lists": [],
        }

        new_list = add_imported_list(
            replacement_data,
            default_list,
        )

        replacement_data["active_list"] = new_list["name"]

        with self._change():
            self.data["lists"] = replacement_data["lists"]
            self.data["active_list"] = replacement_data["active_list"]

            self._initialize_favorites()

        return new_list
