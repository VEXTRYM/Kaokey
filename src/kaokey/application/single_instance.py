import os
from hashlib import sha256
from pathlib import Path

from PySide6.QtCore import (
    QLockFile,
    QObject,
    Signal,
)
from PySide6.QtNetwork import (
    QLocalServer,
    QLocalSocket,
)

from kaokey.config.constants import APPLICATION_NAME, USER_DATA_DIR

LOCAL_CONNECTION_TIMEOUT_MS = 250


class SingleInstanceCoordinator(QObject):
    activation_requested = Signal()

    def __init__(
        self,
        server_name: str,
        parent: QObject | None = None,
        *,
        profile: Path | None = None,
    ) -> None:
        super().__init__(parent)

        if profile is None:
            profile = USER_DATA_DIR
        self.profile = profile.resolve()
        profile_id = sha256(os.fsencode(os.path.normcase(self.profile))).hexdigest()[:24]
        self.server_name = f"{server_name}.{profile_id}"
        self.lock = QLockFile(str(self.profile / ".kaokey.lock"))
        # Keep long-running tray instances locked. Qt still detects dead owners.
        self.lock.setStaleLockTime(0)

        self.server = QLocalServer(self)

        self.server.newConnection.connect(self.handle_new_connection)

    def claim_primary_instance(
        self,
    ) -> bool:
        """Return True only for the process that should keep running."""
        self.profile.mkdir(parents=True, exist_ok=True)
        if not self.lock.tryLock(0):
            if self.lock.error() != QLockFile.LockError.LockFailedError:
                raise OSError(f"Could not lock the {APPLICATION_NAME} profile at {self.profile}.")
            # The owner may still be setting up its activation server.
            for _ in range(20):
                if self.notify_existing_instance():
                    return False
                if self.lock.tryLock(50):
                    break
            else:
                raise OSError(f"The {APPLICATION_NAME} profile is already in use.")

        QLocalServer.removeServer(self.server_name)
        if self.server.listen(self.server_name):
            return True

        self.lock.unlock()
        raise OSError(f"Could not start {APPLICATION_NAME}: {self.server.errorString()}")

    def close(self) -> None:
        if self.lock.isLocked():
            self.server.close()
            self.lock.unlock()

    def notify_existing_instance(
        self,
    ) -> bool:
        socket = QLocalSocket(self)

        socket.connectToServer(self.server_name)

        connected = socket.waitForConnected(LOCAL_CONNECTION_TIMEOUT_MS)

        if not connected:
            socket.abort()
            socket.deleteLater()
            return False

        # The connection itself is the activation request. No protocol is
        # necessary yet, which keeps this mechanism small and robust.
        socket.disconnectFromServer()
        socket.deleteLater()

        return True

    def handle_new_connection(
        self,
    ) -> None:
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()

            if socket is None:
                continue

            socket.disconnectFromServer()
            socket.deleteLater()

            self.activation_requested.emit()
