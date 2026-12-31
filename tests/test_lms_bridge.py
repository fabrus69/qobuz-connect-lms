from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from bridge.lms_app import LMSBridgeApp, LMSBridgeConfig
from bridge.lms_backend import LMSBackend
from qobuz_proxy.backends.types import PlaybackState
from qobuz_proxy.connect import ConnectTokens, DiscoveryService, WsManager
from qobuz_proxy.backends.dlna.proxy_server import AudioProxyServer


@pytest.fixture
def backend():
    device = LMSBackend("localhost", 9090, "aa:bb", on_external_playback=AsyncMock())
    device._current_proxy_url = "http://localhost/audio/1"
    device._state = PlaybackState.PLAYING
    device._duration_ms = 90000
    device._playback_started_at = -10
    device._player_cmd = AsyncMock()
    return device


@pytest.mark.parametrize("reply,expected", [("play", True), ("pause", False), ("?", False)])
async def test_resume(backend, reply, expected):
    backend._state = PlaybackState.PAUSED
    backend._player_cmd.side_effect = ["aa pause 0", f"aa mode {reply}"]
    assert await backend.resume() is expected
    assert backend._state == (PlaybackState.PLAYING if expected else PlaybackState.PAUSED)


async def test_stop_hint(backend):
    await backend.stop(next_track_id="2")
    await backend.disconnect()
    backend._player_cmd.assert_awaited_once_with("stop")


@pytest.mark.parametrize("position,ended", [(89000, True), (12000, False)])
async def test_stop_detection(backend, position, ended):
    end = Mock()
    interrupted = Mock()
    backend.on_track_ended(end)
    backend.on_playback_interrupted(interrupted)
    backend._last_position_ms = position
    backend._player_cmd.return_value = "aa mode stop"
    await backend._poll_once()
    await backend._poll_once()
    assert end.call_count == int(ended)
    assert interrupted.call_count == int(not ended)
    if not ended:
        interrupted.assert_called_once_with(position)


async def test_timeout_is_not_stop(backend):
    backend._player_cmd.return_value = None
    await backend._poll_once()
    assert backend._state == PlaybackState.PLAYING


async def test_external_source(backend):
    backend._player_cmd.side_effect = ["aa mode play", "aa path http%3A%2F%2Fradio"]
    await backend._poll_once()
    await backend.disconnect()
    backend._on_external_playback.assert_awaited_once()
    assert backend._player_cmd.await_count == 2


async def test_bridge_session(monkeypatch):
    app = LMSBridgeApp(LMSBridgeConfig(player_mac="aa:bb"))
    app._api_client = Mock()
    monkeypatch.setattr(app, "_authenticate", AsyncMock())
    for cls in (AudioProxyServer, DiscoveryService, WsManager):
        monkeypatch.setattr(cls, "start", AsyncMock())
        monkeypatch.setattr(cls, "stop", AsyncMock())
    monkeypatch.setattr(LMSBackend, "connect", AsyncMock(return_value=True))
    monkeypatch.setattr(LMSBackend, "_player_cmd", AsyncMock(return_value=None))
    try:
        await app._start()
        tokens = ConnectTokens(session_id=str(uuid4()))
        await app._setup_websocket(tokens)
        assert app._player._play_reporter is not None
        assert app._player._is_running
        assert app._ws_manager._token_refresher == app._api_client.get_ws_token
        await app._on_external_playback()
        assert app._ws_manager._external_playback
        await app._setup_websocket(tokens)
        assert not app._ws_manager._external_playback
    finally:
        await app._stop()


async def test_initial_seek_during_buffering(backend):
    import time

    backend._playback_started_at = time.monotonic()
    backend._player_cmd.side_effect = [
        "aa mode play",
        "aa pause 1",
        "aa mode pause",
        "aa time 40",
        "aa pause 0",
        "aa time 0",
        "aa time 41",
        "aa time 15",
    ]
    await backend.seek(40000)
    assert await backend.get_position() == 40000
    assert await backend.get_position() == 41000
    assert await backend.get_position() == 15000


async def test_plugin_uses_lms_credentials_without_duplicate_cache(monkeypatch):
    monkeypatch.setenv("QOBUZCONNECT_BRIDGE_DIR", "/opt/qobuz-bridge")
    save = Mock()
    monkeypatch.setattr("bridge.lms_app.save_user_token", save)
    monkeypatch.setattr("bridge.lms_app.QobuzAPIClient", Mock(return_value=AsyncMock()))
    app = LMSBridgeApp(LMSBridgeConfig(user_id="1", auth_token="test"))
    await app._authenticate()
    save.assert_not_called()
