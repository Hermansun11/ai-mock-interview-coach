import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import app
from coach import desktop_services as services
from tests.support import streamlit_app


class Vault:
    """Test double. Production selects a native backend explicitly."""

    def __init__(self):
        self.items = {}
        self.failure = False
        self.denied = set()
        self.reads = Counter()

    def get_password(self, service, account):
        self.reads[account] += 1
        if self.failure or account in self.denied:
            raise OSError("test backend error")
        return self.items.get((service, account))

    def set_password(self, service, account, value):
        if self.failure:
            raise OSError(value)
        self.items[service, account] = value

    def delete_password(self, service, account):
        del self.items[service, account]


@pytest.fixture
def vault(monkeypatch):
    backend = Vault()
    monkeypatch.setattr(services, "_store", services.CredentialStore(backend))
    return backend


@pytest.fixture
def mac_vault(vault, monkeypatch):
    monkeypatch.setattr(services, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(services, "_store", services.CredentialStore(vault))
    return vault


def test_macos_reads_once_per_provider_across_reruns_and_api_settings(mac_vault):
    mac_vault.items[services.SERVICE, "openai"] = "fixture-openai"

    page = streamlit_app().run()
    assert page.radio(key="page").value == "AI 面试"
    page.radio(key="page").set_value("服务设置").run()
    page.radio(key="ui_language").set_value("en").run()
    page.radio(key="page").set_value("AI 面试").run()

    assert not page.exception
    assert app._settings().api_key == "fixture-openai"
    assert services.current().read("firecrawl") is None
    assert mac_vault.reads == {"openai": 1, "firecrawl": 1}


def test_macos_denied_read_waits_for_explicit_provider_retry(mac_vault):
    mac_vault.denied.update(("openai", "firecrawl"))
    page = streamlit_app().run()
    assert page.radio(key="page").value == "服务设置"
    page.run()
    store = services.current()
    with pytest.raises(services.CredentialUnavailable):
        store.read("openai")
    assert mac_vault.reads == {"openai": 1, "firecrawl": 1}

    mac_vault.denied.remove("openai")
    mac_vault.items[services.SERVICE, "openai"] = "fixture-openai"
    page.button(key="desktop_openai_editor_read").click().run()
    assert not page.exception
    assert store.status("openai") == "configured"
    assert store.status("firecrawl") == "unavailable"
    assert mac_vault.reads == {"openai": 2, "firecrawl": 1}


def test_macos_first_read_is_shared_by_concurrent_callers(mac_vault):
    store = services.current()
    mac_vault.items[services.SERVICE, "openai"] = "fixture-openai"
    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(store.status, ["openai"] * 16))
    assert statuses == ["configured"] * 16
    assert mac_vault.reads == {"openai": 1}


def test_macos_updates_cached_value_after_verified_mutations(mac_vault):
    store = services.current()
    assert store.read("openai") is None
    store.save("openai", "first-key")
    assert store.read("openai") == "first-key"
    store.save("openai", "replacement-key")
    assert store.read("openai") == "replacement-key"
    assert mac_vault.items[services.SERVICE, "openai"] == "replacement-key"
    store.remove("openai")
    assert store.read("openai") is None
    assert (services.SERVICE, "openai") not in mac_vault.items
    assert mac_vault.reads == {"openai": 4}


def test_macos_ambiguous_save_and_remove_withhold_prior_key_until_retry(mac_vault, monkeypatch):
    store = services.current()
    store.save("openai", "first-key")
    store.save("firecrawl", "firecrawl-key")
    native_save = mac_vault.set_password
    native_remove = mac_vault.delete_password

    def save_then_deny_confirmation(service, account, value):
        native_save(service, account, value)
        mac_vault.denied.add(account)

    def delete_then_fail(service, account):
        native_remove(service, account)
        raise PermissionError("Cannot confirm deletion")

    monkeypatch.setattr(mac_vault, "set_password", save_then_deny_confirmation)
    with pytest.raises(services.CredentialUnavailable, match="Could not save"):
        store.save("openai", "replacement-key")
    mac_vault.denied.clear()
    assert app._settings().api_key == ""
    assert store.status("openai") == "unavailable"
    assert store.read("firecrawl") == "firecrawl-key"
    assert mac_vault.reads == {"openai": 2, "firecrawl": 1}
    store.invalidate_read("openai")
    assert store.read("openai") == "replacement-key"

    monkeypatch.setattr(mac_vault, "delete_password", delete_then_fail)
    with pytest.raises(services.CredentialUnavailable, match="Could not remove"):
        store.remove("openai")
    assert app._settings().api_key == ""
    assert store.status("openai") == "unavailable"
    assert mac_vault.reads == {"openai": 4, "firecrawl": 1}
    store.invalidate_read("openai")
    assert store.read("openai") is None


def test_desktop_starts_in_settings_then_restarts_in_interview(vault, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "legacy-key-must-not-be-used")
    monkeypatch.setattr(app, "create_realtime_credential", Mock(side_effect=AssertionError("Unexpected API call")))
    page = streamlit_app().run()
    assert page.radio(key="page").value == "服务设置"
    assert not page.get("file_uploader")
    page.text_input(key="desktop_openai_input").set_value("offline-openai-example")
    next(b for b in page.button if b.label == "保存 OpenAI Key").click().run()
    assert not page.exception
    assert not any(x.key == "desktop_openai_input" for x in page.text_input)
    assert services.current().read("openai") == "offline-openai-example"
    assert services.current().read("firecrawl") is None
    assert "offline-openai-example" not in repr(page.session_state)
    assert not app.create_realtime_credential.called

    fresh_page = streamlit_app().run()
    assert fresh_page.radio(key="page").value == "AI 面试"
    assert fresh_page.get("file_uploader")


def test_write_failure_is_sanitized_and_store_is_independent(vault):
    store = services.current()
    store.save("openai", "first-key")
    store.save("firecrawl", "optional-key")
    with pytest.raises(services.InvalidKey):
        store.save("openai", "contains whitespace")
    vault.failure = True
    with pytest.raises(services.CredentialUnavailable) as error:
        store.save("openai", "sentinel-never-echo")
    assert "sentinel-never-echo" not in str(error.value)
    vault.failure = False
    store.invalidate_read("openai")
    assert store.read("openai") == "first-key"
    store.save("openai", "replacement-key")
    store.remove("openai")
    store.remove("openai")
    assert store.read("openai") is None
    assert store.read("firecrawl") == "optional-key"


def test_desktop_never_falls_back_to_legacy_provider_keys(vault, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "legacy-openai")
    monkeypatch.setenv("FIRECRAWL_API_KEY", "legacy-firecrawl")
    services.current().save("openai", "vault-openai")
    assert app._settings().api_key == "vault-openai"
    services.current().remove("openai")
    assert app._settings().api_key == ""
    with pytest.raises(ValueError, match="Firecrawl"):
        app._firecrawl_api_key()


def test_local_gateway_requires_correct_origin_and_launcher_session():
    from starlette.responses import PlainTextResponse
    from starlette.testclient import TestClient
    from scripts.desktop_server import gateway, proof

    async def app(scope, receive, send):
        await PlainTextResponse("Ready")(scope, receive, send)

    url = "http://127.0.0.1:8503"
    client = TestClient(gateway(app, 8503, "test-token"), base_url=url)
    assert client.get("/").status_code == 403
    assert client.get("/", headers={"Host": "other.invalid"}).status_code == 403
    assert client.post("/_mockmate/session", headers={
        "Origin": "https://other.invalid", "X-MockMate-Launch": "test-token",
    }).status_code == 403
    challenge = "a" * 32
    instance = client.get("/_mockmate/instance", headers={"X-MockMate-Challenge": challenge})
    assert instance.text == proof("test-token", challenge)
    opened = client.post("/_mockmate/session", headers={"Origin": url, "X-MockMate-Launch": "test-token"})
    assert opened.status_code == 204
    assert "HttpOnly" in opened.headers["set-cookie"]
    assert client.get("/").text == "Ready"
    assert client.get("/", headers={"Origin": "https://other.invalid"}).status_code == 403


def test_windows_adapter_replaces_each_slot_without_creating_a_second_copy(monkeypatch):
    class WindowsVault:
        def __init__(self):
            self.slots = {}
            self.reads = 0

        def _compound_name(self, account, service):
            return f"{account}@{service}"

        def _set_password(self, name, account, key):
            self.slots[name] = key

        def get_password(self, service, account):
            self.reads += 1
            return self.slots.get(self._compound_name(account, service))

        def delete_password(self, service, account):
            self.slots.pop(self._compound_name(account, service))

    monkeypatch.setattr(services, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setitem(sys.modules, "keyring.backends.Windows", SimpleNamespace(WinVaultKeyring=WindowsVault))
    store = services.CredentialStore()
    store.save("openai", "initial")
    store.save("firecrawl", "optional")
    store.save("openai", "replacement")
    assert store._backend.persist == "local machine"
    assert set(store._backend.slots.values()) == {"replacement", "optional"}
    reads = store._backend.reads
    assert store.read("openai") == "replacement"
    assert store.status("openai") == "configured"
    assert store._backend.reads == reads + 2
    store.remove("openai")
    assert set(store._backend.slots.values()) == {"optional"}


def test_windows_second_launch_checks_lock_without_reading_locked_byte(monkeypatch):
    from scripts import desktop_app

    file = Mock()
    file.fileno.return_value = 5
    file.read.side_effect = PermissionError
    locking = Mock(side_effect=PermissionError)
    monkeypatch.setattr(desktop_app, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setitem(sys.modules, "msvcrt", SimpleNamespace(locking=locking, LK_NBLCK=2))
    assert desktop_app.lock_instance(file) is False
    file.seek.assert_called_once_with(0)
    file.read.assert_not_called()
    file.write.assert_not_called()
    locking.assert_called_once_with(5, 2, 1)
