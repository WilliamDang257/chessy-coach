"""Kiểm tra bản mới qua GitHub Releases (không gọi mạng thật: httpx.MockTransport)."""

import asyncio
import hashlib
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.context import AppContext
from backend.core import updates
from backend.core.config import load_config
from backend.core.errors import AppError
from backend.core.secrets_store import MemoryStore

CFG = load_config().updates
REPO = CFG.repo
PAYLOAD = b"fake installer bytes"


def _release(
    tag: str = "v0.2.0", *, name: str | None = None, url: str | None = None, digest: str | None = None
) -> dict[str, Any]:
    version = tag.removeprefix("v")
    asset_name = name or updates.asset_name(CFG, version)  # asset của hệ điều hành đang chạy test
    asset: dict[str, Any] = {
        "name": asset_name,
        "browser_download_url": url or f"https://github.com/{REPO}/releases/download/{tag}/{asset_name}",
    }
    if digest:
        asset["digest"] = digest
    page = f"https://github.com/{REPO}/releases/tag/{tag}"
    return {"tag_name": tag, "html_url": page, "body": "notes", "assets": [asset]}


def test_parse_version() -> None:
    assert updates.parse_version("v1.2.3") == (1, 2, 3)
    assert updates.parse_version("0.10.0") == (0, 10, 0)
    assert updates.parse_version("v1.2") is None
    assert updates.parse_version("v1.2.3-beta") is None


def test_newer_release_is_available() -> None:
    info = updates.parse_release(_release("v0.10.0"), CFG, "0.9.1")
    assert info.available and info.latest == "0.10.0"
    assert info.asset_name == updates.asset_name(CFG, "0.10.0")
    assert "asset_url" not in info.public()


def test_asset_name_per_platform() -> None:
    assert updates.asset_name(CFG, "1.2.3", "win32") == f"{CFG.asset_prefix}1.2.3.exe"
    assert updates.asset_name(CFG, "1.2.3", "darwin") == f"{CFG.macos_asset_prefix}1.2.3.dmg"


def test_each_platform_picks_its_own_asset() -> None:
    release = _release("v0.3.0", name=updates.asset_name(CFG, "0.3.0", "win32"))
    assert updates.parse_release(release, CFG, "0.2.0", "win32").available
    mac = updates.parse_release(release, CFG, "0.2.0", "darwin")  # bản macOS chưa đăng lên
    assert not mac.available and mac.error == "no_installer"


def test_same_or_older_release_not_available() -> None:
    assert not updates.parse_release(_release("v0.1.0"), CFG, "0.1.0").available
    info = updates.parse_release(_release("v0.1.0"), CFG, "0.2.0")
    assert not info.available and info.error is None


def test_rejects_asset_from_other_repo_or_wrong_name() -> None:
    evil = updates.parse_release(_release(url="https://evil.example/x.exe"), CFG, "0.1.0")
    assert not evil.available and evil.error == "no_installer"
    wrong = updates.parse_release(_release(name="Other.exe"), CFG, "0.1.0")
    assert not wrong.available


def test_bad_tag() -> None:
    assert updates.parse_release({"tag_name": "latest"}, CFG, "0.1.0").error == "bad_version"


def _client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_check_latest_statuses() -> None:
    async def run(status: int, body: dict[str, Any] | None = None) -> updates.UpdateInfo:
        def handler(req: httpx.Request) -> httpx.Response:
            assert req.url.path == f"/repos/{REPO}/releases/latest"
            assert req.headers["User-Agent"] == "UA"
            return httpx.Response(status, json=body or {})

        async with _client(handler) as http:
            return await updates.check_latest(http, CFG, "0.1.0", "UA")

    assert asyncio.run(run(200, _release())).available
    assert asyncio.run(run(404)).error == "no_release"
    assert asyncio.run(run(403)).error == "http_403"


def test_check_latest_network_error_and_disabled() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=req)

    async def run(cfg: Any) -> updates.UpdateInfo:
        async with _client(handler) as http:
            return await updates.check_latest(http, cfg, "0.1.0", "UA")

    assert asyncio.run(run(CFG)).error == "network"
    assert asyncio.run(run(CFG.model_copy(update={"enabled": False}))).error == "disabled"


def _download(info: updates.UpdateInfo, dest: Path) -> Path:
    async def run() -> Path:
        async with _client(lambda req: httpx.Response(200, content=PAYLOAD)) as http:
            return await updates.download_installer(http, info, dest, "UA")

    return asyncio.run(run())


def test_download_verifies_sha256(tmp_path: Path) -> None:
    good = "sha256:" + hashlib.sha256(PAYLOAD).hexdigest()
    path = _download(updates.parse_release(_release(digest=good), CFG, "0.1.0"), tmp_path)
    assert path.read_bytes() == PAYLOAD and path.parent == tmp_path

    bad = updates.parse_release(_release(digest="sha256:" + "0" * 64), CFG, "0.1.0")
    with pytest.raises(AppError) as exc:
        _download(bad, tmp_path / "b")
    assert exc.value.code == "update_checksum_mismatch"
    assert not list((tmp_path / "b").iterdir())


def test_download_reports_progress(tmp_path: Path) -> None:
    info = updates.parse_release(_release(), CFG, "0.1.0")
    progress = updates.DownloadProgress(downloaded=5)

    async def run() -> None:
        async with _client(lambda req: httpx.Response(200, content=PAYLOAD)) as http:
            await updates.download_installer(http, info, tmp_path, "UA", progress)

    asyncio.run(run())
    assert progress.downloaded == progress.total == len(PAYLOAD)


@pytest.mark.parametrize(("version", "ok"), [("0.5.0", True), ("0.6.0", False)])
def test_last_update_reported_once(tmp_path: Path, version: str, ok: bool) -> None:
    (tmp_path / f"{CFG.asset_prefix}{version}.exe").write_bytes(PAYLOAD)
    assert updates.take_last_update(tmp_path, CFG, "0.5.0") == updates.LastUpdate(version, ok)
    assert updates.take_last_update(tmp_path, CFG, "0.5.0") is None
    assert not list(tmp_path.iterdir())


def test_last_update_ignores_older_installer_and_missing_dir(tmp_path: Path) -> None:
    (tmp_path / f"{CFG.asset_prefix}0.4.0.exe").write_bytes(PAYLOAD)
    assert updates.take_last_update(tmp_path, CFG, "0.5.0") is None
    assert updates.take_last_update(tmp_path / "none", CFG, "0.5.0") is None


def test_installer_shows_no_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(updates.subprocess, "Popen", lambda args, **kw: calls.append(args))
    updates.launch_installer(tmp_path / "setup.exe")
    assert "/VERYSILENT" in calls[0] and "/SILENT" not in calls[0]


def test_download_requires_available_update(tmp_path: Path) -> None:
    with pytest.raises(AppError) as exc:
        _download(updates.UpdateInfo(current="0.1.0"), tmp_path)
    assert exc.value.code == "update_not_available"


def test_updates_endpoint_caches_and_refuses_install_from_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    async def fake_check(http: Any, cfg: Any, current: str, ua: str) -> updates.UpdateInfo:
        calls.append(current)
        return updates.parse_release(_release("v99.0.0"), cfg, current)

    monkeypatch.setattr(updates, "check_latest", fake_check)
    override = tmp_path / "c.toml"
    override.write_text('[engine]\npath = "C:/khong-co/stockfish.exe"\n', encoding="utf-8")
    ctx = AppContext(cfg=load_config(override), data_dir=tmp_path, secrets=MemoryStore(), token="t")
    with TestClient(create_app(ctx, run_background=False), headers={"Authorization": "Bearer t"}) as c:
        body = c.get("/api/updates").json()
        assert body["available"] and body["latest"] == "99.0.0" and body["can_install"] is False
        c.get("/api/updates")
        assert len(calls) == 1
        c.get("/api/updates", params={"refresh": "true"})
        assert len(calls) == 2
        status = c.get("/api/updates/status").json()
        assert status == {"downloaded": 0, "total": None, "last_update": None}
        resp = c.post("/api/updates/install")
        assert resp.status_code == 409 and resp.json()["error"]["code"] == "update_unsupported"
    assert not updates.EXIT_FOR_UPDATE.is_set()
