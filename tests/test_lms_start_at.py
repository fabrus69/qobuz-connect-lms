from unittest.mock import AsyncMock, Mock
from urllib.parse import quote

import pytest

from bridge.lms_backend import LMSBackend
from bridge.lms_player import LMSPlayer
from qobuz_proxy.backends.types import BackendTrackMetadata
from qobuz_proxy.playback import QobuzQueue
from qobuz_proxy.playback.queue import QueueTrack

STREAM = "http://127.0.0.1:7121/audio/42.flac"
ENCODED = quote(STREAM, safe="")
META = BackendTrackMetadata("42", title="Song", duration_ms=180000)
START = f"qobuzconnect startat 52569 {ENCODED}"


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setenv("QOBUZCONNECT_START_AT", "1")
    device = LMSBackend("localhost", 9090, "aa")
    proxy = Mock()
    proxy.register_track.return_value = STREAM
    device.set_proxy_server(proxy)
    device._push_now_playing_delayed = AsyncMock()
    device._player_cmd = AsyncMock()
    return device


def replies(result):
    return [
        "aa playlist clear",
        "aa playlist add",
        f"aa playlist path 0 {ENCODED}",
        f"aa {START} {result}" if result else None,
    ]


async def test_phone_handoff_starts_once_at_position(backend):
    backend._player_cmd.side_effect = replies("started")
    metadata = Mock()
    metadata.get_track_format.return_value = (6, 44100, 16)
    player = LMSPlayer(QobuzQueue(), metadata, backend)
    player._get_track_url = AsyncMock(return_value="https://example.invalid/42")
    player._get_track_metadata = AsyncMock(return_value={"title": "Song"})
    player._current_track = QueueTrack(
        queue_item_id=1,
        track_id="42",
        streaming_url="https://example.invalid/42",
        metadata={"title": "Song"},
        duration_ms=180000,
    )
    assert await player.play(52569)
    assert [c.args[0] for c in backend._player_cmd.await_args_list] == [
        "playlist clear",
        f"playlist add {ENCODED} Song",
        "playlist path 0 ?",
        START,
    ]
    assert player._position_value_ms == backend._last_position_ms == 52569

    # A later manual seek to exactly the same timestamp must still work.
    backend._playback_started_at -= 10
    backend._player_cmd.side_effect = ["aa time 52.569"]
    await backend.seek(52569)
    backend._player_cmd.assert_awaited_with("time 52.569")


@pytest.mark.parametrize("reply", ["changed", None])
async def test_no_blind_replay_after_unconfirmed_jump(backend, reply):
    backend._player_cmd.side_effect = replies(reply)
    with pytest.raises(RuntimeError):
        await backend.play_at("source", META, 52569)
    assert backend._player_cmd.await_count == 4


@pytest.mark.parametrize("legacy", [True, False])
async def test_legacy_or_rejected_jump(backend, monkeypatch, legacy):
    if legacy:
        monkeypatch.delenv("QOBUZCONNECT_START_AT")
    backend._player_cmd.side_effect = ([] if legacy else replies("unsupported")) + [
        "aa playlist play"
    ]
    backend.seek = AsyncMock()
    await backend.play_at("source", META, 52569)
    backend.seek.assert_awaited_once_with(52569)
    assert backend._player_cmd.await_args.args[0].startswith("playlist play ")


async def test_ignored_jump_corrected_only_once(backend):
    backend._player_cmd.side_effect = replies("started") + [
        "aa time 2",
        f"aa path {ENCODED}",
        "aa time 52.569",
        "aa time 3",
        "aa time 53",
    ]
    await backend.play_at("source", META, 52569)
    backend._playback_started_at -= 3
    assert await backend.get_position() == 52569
    assert await backend.get_position() == 52569
    assert await backend.get_position() == 53000
    assert sum(c.args[0] == "time 52.569" for c in backend._player_cmd.await_args_list) == 1
