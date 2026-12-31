import asyncio
from unittest.mock import AsyncMock, Mock
from urllib.parse import quote, unquote

import pytest

from bridge.lms_backend import LMSBackend
from bridge.lms_player import LMSPlayer
from qobuz_proxy.backends.dlna.proxy_server import AudioProxyServer
from qobuz_proxy.backends.types import BackendTrackMetadata, PlaybackState


class Playlist:
    """Stateful subset of the LMS CLI. Track changes are driven by the test."""

    def __init__(self):
        self.items = []
        self.index = 0
        self.commands = []
        self.shuffle = self.repeat = 0
        self.accept = True

    async def command(self, cmd):
        self.commands.append(cmd)
        parts = cmd.split()
        if parts[0] == "playlist":
            op = parts[1]
            if op == "play":
                self.items = [unquote(parts[2])]
                self.index = 0
            elif op == "add":
                if self.accept:
                    self.items.append(unquote(parts[2]))
            elif op == "delete":
                self.items.pop(int(parts[2]))
            elif op == "path":
                slot = int(parts[2])
                if slot >= len(self.items):
                    return None
                return f"aa playlist path {slot} {quote(self.items[slot], safe='')}"
            elif op == "tracks":
                return f"aa playlist tracks {len(self.items)}"
            else:
                return f"aa playlist {op} {getattr(self, op)}"
        elif cmd == "mode ?":
            return "aa mode play"
        elif cmd == "path ?":
            return "aa path " + quote(self.items[self.index], safe="")
        return "aa " + cmd


@pytest.fixture
async def player():
    lms = Playlist()
    backend = LMSBackend("localhost", 9090, "aa", on_external_playback=AsyncMock())
    backend._player_cmd = lms.command
    backend._push_now_playing_delayed = AsyncMock()
    backend.set_proxy_server(AudioProxyServer(url_provider=Mock(), host="127.0.0.1", port=7121))
    await backend.play("https://example.invalid/1", BackendTrackMetadata("1"))
    await asyncio.sleep(0)
    return backend, lms


async def arm(backend, track="2"):
    meta = BackendTrackMetadata(track, title="Caffè & jazz", duration_ms=42000)
    return await backend.set_next_track("https://example.invalid/" + track, meta, 7)


async def test_repeated_track_transitions_once_without_restart(player):
    backend, lms = player
    switched, ended = Mock(), Mock()
    backend.on_next_track_started(switched)
    backend.on_track_ended(ended)
    assert await arm(backend, "1")
    assert len(set(lms.items)) == 2
    await backend._poll_once()
    switched.assert_not_called()
    lms.index += 1
    await backend._poll_once()
    await backend._poll_once()
    await asyncio.sleep(0)
    switched.assert_called_once_with()
    ended.assert_not_called()
    backend._on_external_playback.assert_not_awaited()
    assert backend._duration_ms == 42000
    assert backend._push_now_playing_delayed.await_args.args[1] == lms.items[1]
    assert backend._state == PlaybackState.PLAYING
    assert await arm(backend, "1")
    assert len(set(lms.items)) == 3
    assert sum(c.startswith("playlist play ") for c in lms.commands) == 1
    assert "stop" not in lms.commands


async def test_edit_then_skip(player):
    backend, lms = player
    assert await arm(backend)
    await backend.clear_next_track()
    assert len(lms.items) == 1
    assert await arm(backend, "3")
    await backend.stop(next_track_id="3")
    assert len(lms.items) == 1
    assert lms.commands.count("playlist delete 1") == 2


@pytest.mark.parametrize("setting", ["shuffle", "repeat"])
async def test_respect_local_modes(player, setting):
    backend, lms = player
    setattr(lms, setting, 1)
    assert not await arm(backend)
    assert len(lms.items) == 1


async def test_preserve_other_queue_entries(player):
    backend, lms = player
    assert await arm(backend)
    lms.items[1] = "radio"
    await backend.clear_next_track()
    assert not await arm(backend)
    assert lms.items[1] == "radio"


async def test_external_takeover(player):
    backend, lms = player
    assert await arm(backend)
    backend._playback_started_at = -10
    lms.items = ["radio"]
    await backend._poll_once()
    await backend.stop()
    backend._on_external_playback.assert_awaited_once()
    assert "stop" not in lms.commands
    assert "playlist delete 1" not in lms.commands


async def test_rejected_add(player):
    backend, lms = player
    lms.accept = False
    assert not await arm(backend)
    assert backend._queued is None
    assert len(backend._proxy_server._tracks) == 1


async def test_qobuz_player_consumes_next_item_and_resets_position(player):
    from qobuz_proxy.playback import QobuzQueue

    backend, lms = player
    metadata = Mock()
    metadata.get_track_format.return_value = (6, 44100, 16)
    metadata.get_track_actual_quality.return_value = 6
    reporter = AsyncMock()
    core = LMSPlayer(QobuzQueue(), metadata, backend, play_reporter=reporter)
    core._state = PlaybackState.PLAYING
    core._position_value_ms = 89900
    core._get_track_url = AsyncMock(return_value="https://example.invalid/2")
    core._get_track_metadata = AsyncMock(return_value={"duration_ms": 42000})
    upcoming = [{"trackId": "2", "queueItemId": 73}]
    core.set_next_track_callbacks(lambda: upcoming[0] if upcoming else None, upcoming.clear)
    updated = asyncio.Event()
    core.set_state_update_callback(AsyncMock(side_effect=updated.set))
    await core._prepare_next_track_for_gapless()
    assert len(lms.items) == 2
    lms.index = 1
    await backend._poll_once()
    await asyncio.wait_for(updated.wait(), timeout=1)
    assert core._current_track.queue_item_id == 73
    assert core._position_value_ms == 0
    assert not upcoming
    assert not core._gapless_armed
    reporter.note_playing.assert_awaited_once()
    assert reporter.note_playing.await_args.kwargs["track_id"] == "2"
