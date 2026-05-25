"""
LMS (Logitech Media Server) audio backend.

Controls a Squeezebox player via the LMS CLI protocol (TCP port 9090).
Audio is routed through the existing AudioProxyServer so Qobuz CDN URLs
are proxied with proper headers, exactly like the DLNA backend does.
"""

import asyncio
import logging
import time
import urllib.parse
from typing import Optional, TYPE_CHECKING

from qobuz_proxy.backends.base import AudioBackend
from qobuz_proxy.backends.types import (
    BackendInfo,
    BackendTrackMetadata,
    BufferStatus,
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
    ) -> None:
        super().__init__(name=name or f"LMS ({player_mac})")
        self._lms_host = lms_host
        self._lms_cli_port = lms_cli_port
        self._player_mac = player_mac
        self._encoded_mac = _encode_player_id(player_mac)

        self._reader: Optional[asyncio.StreamReader] = None
        self._writer: Optional[asyncio.StreamWriter] = None
        self._cmd_lock: asyncio.Lock = asyncio.Lock()
        self._poll_task: Optional[asyncio.Task] = None

        self._proxy_server: Optional["AudioProxyServer"] = None
        self._current_proxy_url: Optional[str] = None
        self._playback_started_at: float = 0.0
        self._duration_ms: int = 0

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
            await self._player_cmd("stop")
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

    async def play(self, url: str, metadata: BackendTrackMetadata) -> None:
        self._duration_ms = metadata.duration_ms

        content_type = "audio/flac"
        if ".mp3" in url.lower() or "format=5" in url.lower():
            content_type = "audio/mpeg"

        actual_url = url
        if self._proxy_server:
            actual_url = self._proxy_server.register_track(
                track_id=metadata.track_id,
                qobuz_url=url,
                content_type=content_type,
            )
            logger.debug(f"Using proxy URL: {actual_url}")

        self._current_proxy_url = actual_url
        self._playback_started_at = time.monotonic()

        encoded_url = urllib.parse.quote(actual_url, safe="")
        encoded_title = urllib.parse.quote(metadata.title or "", safe="")
        await self._player_cmd(f"playlist play {encoded_url} {encoded_title}")

        self._notify_state_change(PlaybackState.PLAYING)
        logger.info(f"Playing via LMS: {metadata.artist} - {metadata.title}")

        asyncio.ensure_future(self._push_now_playing_delayed(metadata))

    async def pause(self) -> None:
        await self._player_cmd("pause 1")
        self._notify_state_change(PlaybackState.PAUSED)

    async def resume(self) -> None:
        await self._player_cmd("pause 0")
        self._notify_state_change(PlaybackState.PLAYING)

    async def stop(self) -> None:
        await self._player_cmd("stop")
        self._current_proxy_url = None
        self._notify_state_change(PlaybackState.STOPPED)

    # =========================================================================
    # Position
    # =========================================================================

    async def seek(self, position_ms: int) -> None:
        seconds = position_ms / 1000.0
        await self._player_cmd(f"time {seconds:.3f}")

    async def get_position(self) -> int:
        response = await self._player_cmd("time ?")
        # Response: "<mac> time <value>\n"
        value = self._parse_response(response, "time")
        if value is not None:
            try:
                return int(float(value) * 1000)
            except ValueError:
                pass
        return 0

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
        return PlaybackState.STOPPED

    # =========================================================================
    # Gapless (optional)
    # =========================================================================

    @property
    def supports_gapless(self) -> bool:
        # LMS supports gapless via playlist queuing but we don't implement it here
        return False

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
        if len(parts) <= skip:
            return None
        return parts[skip]

    async def _push_now_playing_delayed(self, metadata: "BackendTrackMetadata") -> None:
        """Wait briefly for LMS to register the new stream, then push full metadata."""
        await asyncio.sleep(1.5)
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

    async def _poll_state_loop(self) -> None:
        """Periodically poll LMS for player state and emit track-ended events."""
        while self._is_connected:
            try:
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
                state = await self.get_state()

                if state != self._state:
                    if state == PlaybackState.STOPPED and self._state == PlaybackState.PLAYING:
                        elapsed = time.monotonic() - self._playback_started_at
                        if elapsed > PLAY_GRACE_SECONDS and self._current_proxy_url:
                            logger.debug("LMS player reached end of track")
                            self._notify_track_ended()
                    self._notify_state_change(state)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning(f"LMS state poll error: {e}")
