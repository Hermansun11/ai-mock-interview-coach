"""Credential storage for the local desktop edition."""

import sys
from threading import RLock


SERVICE = "com.mockmate.desktop"
ACCOUNT_BY_SETTING = {"OPENAI_API_KEY": "openai", "FIRECRAWL_API_KEY": "firecrawl"}
_UNAVAILABLE = object()


class InvalidKey(ValueError):
    pass


class CredentialUnavailable(RuntimeError):
    pass


class CredentialStore:
    def __init__(self, backend=None, *, service: str = SERVICE):
        self._backend = backend
        self._service = service
        self._lock = RLock()
        # Keychain may prompt on each password read. Keep the result only in
        # the desktop process, including missing and denied entries.
        self._read_cache = {} if sys.platform == "darwin" else None

    def _vault(self):
        if self._backend is None:
            if sys.platform == "darwin":
                from keyring.backends.macOS import Keyring
                self._backend = Keyring()
            elif sys.platform == "win32":
                from keyring.backends.Windows import WinVaultKeyring

                class LocalWindowsVault(WinVaultKeyring):
                    def set_password(self, service, username, password):
                        # A single target per provider replaces the old value in place.
                        # The library's multi-account method keeps a secondary copy.
                        self._set_password(self._compound_name(username, service), username, password)

                self._backend = LocalWindowsVault()
                self._backend.persist = "local machine"
            else:
                raise CredentialUnavailable("System credential storage is unavailable.")
        return self._backend

    def read(self, account: str) -> str | None:
        with self._lock:
            if self._read_cache is not None and account in self._read_cache:
                key = self._read_cache[account]
            else:
                try:
                    key = self._vault().get_password(self._service, account) or None
                except Exception:
                    key = _UNAVAILABLE
                self._remember_read(account, key)
            if key is _UNAVAILABLE:
                raise CredentialUnavailable("Could not read the system credential store.")
            return key

    def invalidate_read(self, account: str) -> None:
        """Let the next read of this provider consult the system store again."""
        with self._lock:
            if self._read_cache is not None:
                self._read_cache.pop(account, None)

    def _remember_read(self, account: str, value) -> None:
        if self._read_cache is not None:
            self._read_cache[account] = value

    def save(self, account: str, key: str) -> None:
        key = key.strip()
        if not (1 <= len(key) <= 1024) or any(ch.isspace() or not ch.isascii() or not ch.isprintable() for ch in key):
            raise InvalidKey("Enter an API key without spaces or line breaks.")
        try:
            with self._lock:
                # A failed write can leave the actual value changed or unknown.
                self._remember_read(account, _UNAVAILABLE)
                backend = self._vault()
                backend.set_password(self._service, account, key)
                if backend.get_password(self._service, account) != key:
                    raise CredentialUnavailable("The credential write could not be confirmed.")
                self._remember_read(account, key)
        except Exception:
            raise CredentialUnavailable("Could not save to the system credential store.") from None

    def remove(self, account: str) -> None:
        try:
            with self._lock:
                self._remember_read(account, _UNAVAILABLE)
                backend = self._vault()
                if backend.get_password(self._service, account):
                    backend.delete_password(self._service, account)
                self._remember_read(account, None)
        except Exception:
            raise CredentialUnavailable("Could not remove the system credential.") from None

    def status(self, account: str) -> str:
        try:
            return "configured" if self.read(account) else "missing"
        except CredentialUnavailable:
            return "unavailable"


_store: CredentialStore | None = None


def activate(store: CredentialStore | None = None) -> None:
    global _store
    _store = store if store is not None else CredentialStore()


def current() -> CredentialStore | None:
    return _store
