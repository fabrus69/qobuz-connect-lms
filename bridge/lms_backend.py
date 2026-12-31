"""
LMS (Logitech Media Server) audio backend.

Controls a Squeezebox player via the LMS CLI protocol (TCP port 9090).
Audio is routed through the existing AudioProxyServer so Qobuz CDN URLs
are proxied with proper headers, exactly like the DLNA backend does.
"""

import asyncio
import logging
import os
import time
import urllib.parse
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import uuid4
from typing import Awaitable, Callable, Iterator, Optional, TYPE_CHECKING

from qobuz_proxy.backends.base import AudioBackend
from qobuz_proxy.backends.types import (
    BackendInfo,
    BackendTrackMetadata,
    PlaybackState,
)

if TYPE_CHECKING:
    from qobuz_proxy.backends.dlna.proxy_server import AudioProxyServer

logger = logging.getLogger(__name__)

# Polling interval for state monitoring
POLL_INTERVAL_SECONDS = 2.0

# Grace period after play() before accepting STOPPED as real track end
PLAY_GRACE_SECONDS = 5.0


def _encode_player_id(mac: str) -> str:
    """URL-encode a MAC address for LMS CLI commands."""
    return urllib.parse.quote(mac, safe="")


@dataclass(frozen=True)
class _QueuedTrack:
    index: int
    url: str
    key: str
    metadata: BackendTrackMetadata


class LMSBackend(AudioBackend):
    """
    Audio backend for Logitech Media Server / Squeezebox players.

    Connects to the LMS CLI (port 9090) and controls playback on a specific
    player identified by its MAC address.  Audio is served via the same
    AudioProxyServer used by the DLNA backend.
    """

    def __init__(
        self,
        lms_host: str,
        lms_cli_port: int,
        player_mac: str,
        name: Optional[str] = None,
        on_external_playback: Optional[Callable[[], Awaitable[None]]] = None,
    ) -> None:
        super().__init__(name=name or f"LMS ({player_mac})")
        self._on_external_playback = on_external_playback
        self._lms_host = lms_host
        self._lms_cli_port = lms_cli_port
        self._player_mac = player_mac
        self._encoded_mac = _encode_player_id(player_mac)

        self._reader: Optional[asyncio.StreamReader] = None
        self._writer: Optional[asyncio.StreamWriter] = None
        self._cmd_lock: asyncio.Lock = asyncio.Lock()
        self._poll_task: Optional[asyncio.Task] = None

        # Serialize multi-command playlist operations with transition detection.
        self._playlist_lock = asyncio.Lock()
        self._queued: Optional[_QueuedTrack] = None
        self._current_key: Optional[str] = None
        self._proxy_server: Optional["AudioProxyServer"] = None
        self._current_proxy_url: Optional[str] = None
        self._playback_started_at: float = 0.0
        self._duration_ms: int = 0
        self._last_position_ms = 0
        self._position_floor_ms = 0
        self._starting: Optional[tuple[asyncio.Task, int]] = None
        self._applied_start: Optional[tuple[asyncio.Task, int]] = None
        self._native_start_ms = 0

    # =========================================================================
    # Proxy server wiring (same interface as DLNABackend)
    # =========================================================================

    def set_proxy_server(self, proxy: "AudioProxyServer") -> None:
        self._proxy_server = proxy
        logger.info("Audio proxy server configured for LMS backend")

    # =========================================================================
    # Lifecycle
    # =========================================================================

    async def connect(self) -> bool:
        try:
            self._reader, self._writer = await asyncio.open_connection(
                self._lms_host, self._lms_cli_port
            )
            self._is_connected = True
            self._poll_task = asyncio.create_task(self._poll_state_loop())
            logger.info(
                f"Connected to LMS CLI at {self._lms_host}:{self._lms_cli_port} "
                f"(player: {self._player_mac})"
            )
            return True
        except Exception as e:
            logger.error(f"Failed to connect to LMS CLI: {e}")
            return False

    async def disconnect(self) -> None:
        self._is_connected = False

        if self._poll_task:
            self._poll_task.cancel()
            try:
                await self._poll_task
            except asyncio.CancelledError:
                pass

        try:
            await self.stop()
        except Exception:
            pass

        if self._writer:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:
                pass

        logger.info(f"Disconnected from LMS: {self._player_mac}")

    # =========================================================================
    # Playback control
    # =========================================================================

    def _stream_url(self, url: str, metadata: BackendTrackMetadata, key: str) -> str:
        if not self._proxy_server:
            return url
        mp3 = ".mp3" in url.lower() or "format=5" in url.lower()
        return self._proxy_server.register_track(
            track_id=metadata.track_id,
            qobuz_url=url,
            content_type="audio/mpeg" if mp3 else "audio/flac",
            proxy_key=key,
        )

    def _release_key(self, key: Optional[str]) -> None:
        if key and self._proxy_server:
            self._proxy_server.unregister_track(key)

    @contextmanager
    def starting_at(self, position_ms: int) -> Iterator[None]:
        """Scope the initial offset to the task performing this track start."""
        task = asyncio.current_task()
        self._applied_start = None
        self._starting = (task, position_ms) if task and position_ms > 0 else None
        try:
            yield
        finally:
            self._starting = None
            if self._applied_start:
                # A cancelled/failed start may omit the immediate upstream seek.
                asyncio.get_running_loop().call_soon(self._expire_start, self._applied_start)

    def _expire_start(self, start: tuple[asyncio.Task, int]) -> None:
        if self._applied_start is start:
            self._applied_start = None

    async def play(self, url: str, metadata: BackendTrackMetadata) -> None:
        start = self._starting
        if start and start[0] is asyncio.current_task():
            await self.play_at(url, metadata, start[1])
            # All three upstream start paths immediately seek in the same task.
            # Only consume this one call, never a later manual seek.
            self._applied_start = start
        else:
            await self._play_from_zero(url, metadata)

    async def _play_then_seek(
        self, url: str, metadata: BackendTrackMetadata, position_ms: int
    ) -> None:
        await self._play_from_zero(url, metadata)
        await self.seek(position_ms)

    async def play_at(self, url: str, metadata: BackendTrackMetadata, position_ms: int) -> None:
        if not self._proxy_server or os.getenv("QOBUZCONNECT_START_AT") != "1":
            await self._play_then_seek(url, metadata, position_ms)
            return

        async with self._playlist_lock:
            key = metadata.track_id
            stream = self._stream_url(url, metadata, key)
            encoded = urllib.parse.quote(stream, safe="")
            title = urllib.parse.quote(metadata.title or "", safe="")
            if not await self._player_cmd("playlist clear"):
                raise ConnectionError("LMS did not acknowledge playlist clear")
            self._forget_queued()
            self._current_proxy_url = None
            if not await self._player_cmd(f"playlist add {encoded} {title}"):
                raise ConnectionError("LMS did not acknowledge playlist add")
            if await self._playlist_value("path", "0") != stream:
                raise RuntimeError("LMS playlist changed during handoff")

            reply = await self._player_cmd(f"qobuzconnect startat {position_ms} {encoded}")
            outcome = self._parse_response(
                reply, "qobuzconnect", "startat", str(position_ms), stream
            )
            if outcome == "started":
                self._activate(stream, metadata, key)
                self._last_position_ms = position_ms
                self._position_floor_ms = position_ms
                self._native_start_ms = position_ms
                logger.info("LMS native start at %d ms", position_ms)
                return
            # A timeout may mean that the jump succeeded but its reply was
            # lost. Never restart from zero or take over a different playlist.
            if outcome != "unsupported":
                raise RuntimeError("LMS did not confirm the requested handoff")

        logger.warning("LMS rejected native positioning, using play and seek")
        await self._play_then_seek(url, metadata, position_ms)

    async def _play_from_zero(self, url: str, metadata: BackendTrackMetadata) -> None:
        async with self._playlist_lock:
            key = metadata.track_id
            actual_url = self._stream_url(url, metadata, key)
            encoded_url = urllib.parse.quote(actual_url, safe="")
            encoded_title = urllib.parse.quote(metadata.title or "", safe="")
            if not await self._player_cmd(f"playlist play {encoded_url} {encoded_title}"):
                raise ConnectionError("LMS did not acknowledge playback")
            self._forget_queued()
            self._activate(actual_url, metadata, key)

    def _activate(self, actual_url: str, metadata: BackendTrackMetadata, key: str) -> None:
        if key != self._current_key:
            self._release_key(self._current_key)
        self._current_key = key
        self._native_start_ms = 0
        self._duration_ms = metadata.duration_ms
        self._current_proxy_url = actual_url
        self._last_position_ms = 0
        self._position_floor_ms = 0
        self._playback_started_at = time.monotonic()

        self._notify_state_change(PlaybackState.PLAYING)
        logger.info(f"Playing via LMS: {metadata.artist} - {metadata.title}")

        asyncio.create_task(self._push_now_playing_delayed(metadata, actual_url))

    async def pause(self) -> None:
        if not self._current_proxy_url:
            return
        await self._player_cmd("pause 1")
        self._notify_state_change(PlaybackState.PAUSED)

    async def resume(self) -> bool:
        if not self._current_proxy_url or not await self._player_cmd("pause 0"):
            return False
        if self._parse_response(await self._player_cmd("mode ?"), "mode") != "play":
            return False
        self._notify_state_change(PlaybackState.PLAYING)
        return True

    async def stop(self, *, next_track_id: Optional[str] = None) -> None:
        async with self._playlist_lock:
            if self._current_proxy_url:
                await self._clear_queued()
                self._current_proxy_url = None
                await self._player_cmd("stop")
            self._notify_state_change(PlaybackState.STOPPED)

    # =========================================================================
    # Position
    # =========================================================================

    async def seek(self, position_ms: int) -> None:
        if self._applied_start == (asyncio.current_task(), position_ms):
            self._applied_start = None
            return
        if not self._current_proxy_url:
            return
        self._native_start_ms = 0
        self._last_position_ms = position_ms
        seconds = position_ms / 1000.0
        self._position_floor_ms = 0
        age = time.monotonic() - self._playback_started_at
        if self._playback_started_at and age < 8.0:
            # Initial seek shortly after play — LMS may still be buffering;
            # wait for playback to start, then pause/seek/resume for accuracy.
            self._position_floor_ms = position_ms
            await self._seek_after_buffer(seconds, self._current_proxy_url)
        else:
            await self._player_cmd(f"time {seconds:.3f}")

    async def _seek_after_buffer(self, seconds: float, url: str) -> None:
        """Wait for LMS to start playing, then pause/seek/resume to exact position."""
        # Poll until LMS reports mode=play (up to 10 seconds)
        for _ in range(20):
            state = await self.get_state()
            if self._current_proxy_url != url:
                return
            if state == PlaybackState.PLAYING:
                break
            await asyncio.sleep(0.5)
        else:
            logger.warning("Seek: timed out waiting for LMS playback — seeking anyway")
            await self._player_cmd(f"time {seconds:.3f}")
            return

        # Pause, seek to exact position, resume
        await self._player_cmd("pause 1")
        for _ in range(10):
            state = await self.get_state()
            if self._current_proxy_url != url:
                return
            if state == PlaybackState.PAUSED:
                break
            await asyncio.sleep(0.2)

        await self._player_cmd(f"time {seconds:.3f}")
        await asyncio.sleep(0.1)
        if self._current_proxy_url != url:
            return
        await self._player_cmd("pause 0")
        self._notify_state_change(PlaybackState.PLAYING)
        logger.debug(f"Initial seek complete: playing from {seconds:.1f}s")

    async def get_position(self) -> int:
        response = await self._player_cmd("time ?")
        # Response: "<mac> time <value>\n"
        value = self._parse_response(response, "time")
        if value is not None:
            try:
                position = int(float(value) * 1000)
                # Some HTTP streams accept a jump before the bitrate is known
                # but then start at zero. Check the real clock before masking it.
                target = self._native_start_ms
                if target and position > 0 and self._current_proxy_url:
                    if position >= target - 1000:
                        self._native_start_ms = 0
                        self._position_floor_ms = 0
                    elif time.monotonic() - self._playback_started_at >= 2:
                        async with self._playlist_lock:
                            if self._native_start_ms == target and self._current_proxy_url:
                                path = self._parse_response(
                                    await self._player_cmd("path ?"), "path"
                                )
                                if (
                                    path == self._current_proxy_url
                                    and self._native_start_ms == target
                                ):
                                    self._native_start_ms = 0
                                    logger.warning("LMS ignored initial position, correcting once")
                                    await self._player_cmd(f"time {target / 1000:.3f}")
                if position < self._position_floor_ms:
                    return self._position_floor_ms
                self._position_floor_ms = 0
                if position > 0:
                    self._last_position_ms = position
                return position
            except ValueError:
                pass
        return self._position_floor_ms

    # =========================================================================
    # Volume
    # =========================================================================

    async def set_volume(self, level: int) -> None:
        level = max(0, min(100, level))
        await self._player_cmd(f"mixer volume {level}")
        self._volume = level

    async def get_volume(self) -> int:
        response = await self._player_cmd("mixer volume ?")
        value = self._parse_response(response, "mixer", "volume")
        if value is not None:
            try:
                vol = int(float(value))
                self._volume = vol
                return vol
            except ValueError:
                pass
        return self._volume

    # =========================================================================
    # State
    # =========================================================================

    async def get_state(self) -> PlaybackState:
        response = await self._player_cmd("mode ?")
        mode = self._parse_response(response, "mode")
        if mode == "play":
            return PlaybackState.PLAYING
        if mode == "pause":
            return PlaybackState.PAUSED
        if mode == "stop":
            return PlaybackState.STOPPED
        return self._state

    # =========================================================================
    # Gapless (optional)
    # =========================================================================

    @property
    def supports_gapless(self) -> bool:
        return self._proxy_server is not None

    async def _playlist_value(self, *args: str) -> Optional[str]:
        reply = await self._player_cmd("playlist " + " ".join(args) + " ?")
        return self._parse_response(reply, "playlist", *args)

    def _forget_queued(self) -> None:
        if self._queued:
            self._release_key(self._queued.key)
            self._queued = None

    async def set_next_track(
        self, url: str, metadata: BackendTrackMetadata, queue_item_id: int = 0
    ) -> bool:
        async with self._playlist_lock:
            current = self._current_proxy_url
            if not self.supports_gapless or not current or self._state != PlaybackState.PLAYING:
                return False
            if self._queued:
                await self._clear_queued()
            # Preserve local queue edits and playback settings. Only append
            # when our current stream is the last item in a linear playlist.
            index = await self._playlist_value("index")
            if not index or not index.isdecimal():
                return False
            slot = int(index) + 1
            if (
                await self._playlist_value("shuffle") != "0"
                or await self._playlist_value("repeat") != "0"
                or await self._playlist_value("tracks") != str(slot)
                or await self._playlist_value("path", index) != current
            ):
                return False
            # Distinct paths even for repeat-one and repeated queue item IDs.
            key = f"{metadata.track_id}_{queue_item_id}_{uuid4().hex}"
            stream = self._stream_url(url, metadata, key)
            encoded = urllib.parse.quote(stream, safe="")
            title = urllib.parse.quote(metadata.title or "", safe="")
            await self._player_cmd(f"playlist add {encoded} {title}")
            # A CLI echo alone does not confirm that LMS accepted the URL.
            for attempt in range(3):
                if await self._playlist_value("path", str(slot)) == stream:
                    break
                if attempt < 2:
                    await asyncio.sleep(0.1)
            else:
                self._release_key(key)
                return False
            self._queued = _QueuedTrack(slot, stream, key, metadata)
            return True

    async def clear_next_track(self) -> None:
        async with self._playlist_lock:
            await self._clear_queued()

    async def _clear_queued(self) -> None:
        queued = self._queued
        if not queued:
            return
        # Never delete by a remembered index alone: another controller may
        # have replaced the playlist or the next track may already be live.
        index = str(queued.index - 1)
        if (
            await self._playlist_value("index") == index
            and await self._playlist_value("path", index) == self._current_proxy_url
            and await self._playlist_value("path", str(queued.index)) == queued.url
        ):
            await self._player_cmd(f"playlist delete {queued.index}")
        self._forget_queued()

    # =========================================================================
    # Info
    # =========================================================================

    def get_info(self) -> BackendInfo:
        return BackendInfo(
            backend_type="lms",
            name=self.name,
            device_id=self._player_mac,
        )

    # =========================================================================
    # Internal helpers
    # =========================================================================

    async def _send_raw(self, cmd: str) -> Optional[str]:
        """Send a raw CLI command and return the echoed response line."""
        if not self._writer or not self._reader:
            return None
        async with self._cmd_lock:
            try:
                self._writer.write(f"{cmd}\n".encode())
                await self._writer.drain()
                line = await asyncio.wait_for(self._reader.readline(), timeout=5.0)
                return line.decode(errors="replace").strip()
            except asyncio.TimeoutError:
                logger.warning(f"LMS CLI timeout on command: {cmd!r}")
                return None
            except Exception as e:
                logger.error(f"LMS CLI error: {e}")
                return None

    async def _player_cmd(self, cmd: str) -> Optional[str]:
        """Send a player-scoped command: '<mac> <cmd>'."""
        return await self._send_raw(f"{self._player_mac} {cmd}")

    def _parse_response(self, response: Optional[str], *keywords: str) -> Optional[str]:
        """
        Extract the trailing value from an LMS CLI echo response.

        LMS echoes the command back with the result appended.
        E.g. "aa:bb:cc:dd:ee:ff time 12.345" → "12.345"
             "aa:bb:cc:dd:ee:ff mixer volume 75" → "75"
        """
        if not response:
            return None
        # URL-decode the whole line; LMS URL-encodes player ID and some params
        decoded = urllib.parse.unquote(response)
        parts = decoded.split()
        # Skip player MAC and command keywords
        skip = 1 + len(keywords)  # 1 for MAC
        if len(parts) <= skip or parts[1:skip] != list(keywords):
            return None
        return " ".join(parts[skip:])

    async def _push_now_playing_delayed(self, metadata: BackendTrackMetadata, url: str) -> None:
        """Wait briefly for LMS to register the new stream, then push full metadata."""
        await asyncio.sleep(1.5)
        if url == self._current_proxy_url:
            await self._push_now_playing(metadata)

    async def _push_now_playing(self, metadata: "BackendTrackMetadata") -> None:
        """Send track metadata to LMS via the qobuzconnect nowplaying CLI command."""

        def q(s: str) -> str:
            return urllib.parse.quote(s or "", safe="")

        cmd = (
            f"qobuzconnect nowplaying"
            f" {q(metadata.title)}"
            f" {q(metadata.artist)}"
            f" {q(metadata.album)}"
            f" {q(metadata.artwork_url)}"
        )
        await self._player_cmd(cmd)
        logger.debug(f"Pushed metadata to LMS: {metadata.artist} - {metadata.title}")

    async def _poll_once(self) -> None:
        async with self._playlist_lock:
            await self._poll_playlist()

    async def _poll_playlist(self) -> None:
        url = self._current_proxy_url
        if not url:
            return
        state = await self.get_state()
        if state == PlaybackState.PLAYING and (
            self._queued or time.monotonic() - self._playback_started_at >= PLAY_GRACE_SECONDS
        ):
            path = self._parse_response(await self._player_cmd("path ?"), "path")
            if self._queued and path == self._queued.url:
                queued = self._queued
                self._queued = None
                self._activate(queued.url, queued.metadata, queued.key)
                self._notify_next_track_started()
                return
            if (
                path
                and path != "?"
                and path != url
                and time.monotonic() - self._playback_started_at >= PLAY_GRACE_SECONDS
            ):
                self._forget_queued()
                self._current_proxy_url = None
                self._notify_state_change(PlaybackState.STOPPED)
                if self._on_external_playback:
                    await self._on_external_playback()
                return
        if url != self._current_proxy_url or state == self._state:
            return
        if state == PlaybackState.STOPPED:
            if time.monotonic() - self._playback_started_at < PLAY_GRACE_SECONDS:
                return
            await self._clear_queued()
            self._current_proxy_url = None
            natural_end = self._state == PlaybackState.PLAYING and (
                not self._duration_ms or self._last_position_ms >= self._duration_ms - 3000
            )
            if natural_end:
                self._notify_track_ended()
            else:
                self._notify_playback_interrupted(self._last_position_ms)
        self._notify_state_change(state)

    async def _poll_state_loop(self) -> None:
        while self._is_connected:
            try:
                await asyncio.sleep(0.5 if self._queued else POLL_INTERVAL_SECONDS)
                await self._poll_once()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning(f"LMS state poll error: {e}")
