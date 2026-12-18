from collections.abc import Callable
from functools import wraps
from typing import Concatenate, ParamSpec, Protocol, TypeVar

from PySide6.QtWidgets import QMessageBox, QWidget

from kaokey.application.app_state import LibrarySaveError


class _DialogHost(Protocol):
    dialog_parent: QWidget


_Host = TypeVar("_Host", bound=_DialogHost)
_Args = ParamSpec("_Args")


def report_save_error(
    action: Callable[Concatenate[_Host, _Args], None],
) -> Callable[Concatenate[_Host, _Args], None]:
    """Keep failed saves out of Qt's unhandled slot exception path."""
    @wraps(action)
    def guarded(host: _Host, /, *args: _Args.args, **kwargs: _Args.kwargs) -> None:
        try:
            action(host, *args, **kwargs)
        except LibrarySaveError as error:
            QMessageBox.warning(host.dialog_parent, "Change not saved", str(error))

    return guarded
