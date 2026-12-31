"""
LMS Bridge Application.

Orchestrates all qobuz_proxy components with the LMS backend, replacing
the generic Speaker/QobuzProxy classes with an LMS-aware variant that
wires the audio proxy to the LMS player.
"""

import asyncio
import logging
import os
import signal
from dataclasses import dataclass
from functools import partial
from typing import Optional

from qobuz_proxy.auth import QobuzAPIClient
from qobuz_proxy.auth.credentials import load_user_token, save_user_token
from qobuz_proxy.auth.oauth import OAUTH_APP_ID, OAUTH_APP_SECRET
from qobuz_proxy.connect import ConnectTokens, DiscoveryService, WsManager
from qobuz_proxy.playback import (
    MetadataService,
    PlaybackCommandHandler,
    QobuzQueue,
    QueueHandler,
    StateReporter,
    VolumeCommandHandler,
)
from qobuz_proxy.backends.dlna.proxy_server import AudioProxyServer
from qobuz_proxy.backends.dlna.metadata_url_provider import MetadataServiceURLProvider
from qobuz_proxy.playback.play_reporter import PlayReporter
from qobuz_proxy.playback.state_reporter import PlaybackStateReport, wire_playing_state
from qobuz_proxy.config import Config, DeviceConfig, QobuzConfig, ServerConfig, LoggingConfig

if __package__:
    from .lms_backend import LMSBackend
    from .lms_player import LMSPlayer
else:
    from lms_backend import LMSBackend  # type: ignore[import-not-found,no-redef]
    from lms_player import LMSPlayer  # type: ignore[import-not-found,no-redef]

logger = logging.getLogger(__name__)


@dataclass
class LMSBridgeConfig:
    """Configuration for the LMS bridge."""

    # Qobuz credentials
    user_id: str = ""
    auth_token: str = ""
    max_quality: int = 6  # CD quality default (LMS can handle FLAC 16/44)

    # Device identity (how it appears in the Qobuz app)
    device_name: str = "Squeezebox"
    device_uuid: str = ""

    # LMS connection
    lms_host: str = "localhost"
    lms_cli_port: int = 9090
    player_mac: str = ""  # MAC address of the target Squeezebox player

    # HTTP server (discovery + proxy)
    http_port: int = 8690
    proxy_port: int = 7121
    bind_address: str = "0.0.0.0"

    # Misc
    log_level: str = "info"


def _dispatch(handle, msg_type, msg) -> None:
    asyncio.create_task(handle(msg_type, msg))


class LMSBridgeApp:
    """
    Main orchestrator for the Qobuz Connect → LMS bridge.

    Lifecycle:
        1. Authenticate with Qobuz
        2. Start the audio proxy server
        3. Connect the LMS backend to the Squeezebox player
        4. Register the device via mDNS and HTTP discovery
        5. Wait for the Qobuz app to connect → set up WebSocket
        6. Forward all playback commands to LMS
    """

    def __init__(self, config: LMSBridgeConfig) -> None:
        self._cfg = config
        self._shutdown_event = asyncio.Event()

        # Auth
        self._api_client: Optional[QobuzAPIClient] = None

        # Playback components
        self._backend: Optional[LMSBackend] = None
        self._proxy_server: Optional[AudioProxyServer] = None
        self._metadata_service: Optional[MetadataService] = None
        self._queue: Optional[QobuzQueue] = None
        self._player: Optional[LMSPlayer] = None
        self._state_reporter: Optional[StateReporter] = None

        # Connect components
        self._discovery: Optional[DiscoveryService] = None
        self._ws_manager: Optional[WsManager] = None

        # Command handlers
        self._queue_handler: Optional[QueueHandler] = None
        self._playback_handler: Optional[PlaybackCommandHandler] = None
        self._volume_handler: Optional[VolumeCommandHandler] = None

        # WebSocket setup guard
        self._ws_setup_lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    async def run(self) -> None:
        """Start the bridge and run until SIGINT/SIGTERM."""
        loop = asyncio.get_running_loop()

        def _handle_signal() -> None:
            logger.info("Shutdown signal received")
            self._shutdown_event.set()

        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, _handle_signal)

        try:
            await self._start()
            await self._shutdown_event.wait()
        finally:
            await self._stop()

    # ------------------------------------------------------------------
    # Startup / Teardown
    # ------------------------------------------------------------------

    async def _start(self) -> None:
        logger.info(f"Starting LMS bridge for player {self._cfg.player_mac!r}...")

        await self._authenticate()

        assert self._api_client is not None
        # 1. Create LMS backend and connect to the player
        self._backend = LMSBackend(
            lms_host=self._cfg.lms_host,
            lms_cli_port=self._cfg.lms_cli_port,
            player_mac=self._cfg.player_mac,
            name=self._cfg.device_name,
            on_external_playback=self._on_external_playback,
        )
        if not await self._backend.connect():
            raise RuntimeError(
                f"Cannot connect to LMS at {self._cfg.lms_host}:{self._cfg.lms_cli_port}"
            )

        # 2. Start the audio proxy server
        self._metadata_service = MetadataService(
            api_client=self._api_client,
            max_quality=self._cfg.max_quality,
        )
        url_provider = MetadataServiceURLProvider(self._metadata_service)
        self._proxy_server = AudioProxyServer(
            url_provider=url_provider,
            host=self._cfg.bind_address,
            port=self._cfg.proxy_port,
        )
        await self._proxy_server.start()
        self._backend.set_proxy_server(self._proxy_server)
        logger.info(
            f"Audio proxy listening on {self._cfg.bind_address}:{self._cfg.proxy_port}"
        )

        # 3. Create queue + player
        self._queue = QobuzQueue()
        self._player = LMSPlayer(
            queue=self._queue,
            metadata_service=self._metadata_service,
            backend=self._backend,
            play_reporter=PlayReporter(self._api_client),
        )

        # 4. Start discovery (mDNS + HTTP)
        component_config = self._build_component_config()
        self._discovery = DiscoveryService(
            config=component_config,
            app_id=OAUTH_APP_ID,
            on_connect=self._on_app_connected,
            quality_getter=lambda: self._cfg.max_quality,
        )
        await self._discovery.start()
        logger.info(
            f"LMS bridge ready — device '{self._cfg.device_name}' "
            f"visible in Qobuz app (HTTP port {self._cfg.http_port})"
        )

    async def _stop(self) -> None:
        logger.info("Stopping LMS bridge...")

        if self._state_reporter:
            try:
                await self._state_reporter.stop()
            except Exception as e:
                logger.warning(f"Error stopping state reporter: {e}")

        if self._player:
            try:
                await self._player.stop()
            except Exception as e:
                logger.warning(f"Error stopping player: {e}")

        if self._ws_manager:
            try:
                await self._ws_manager.stop()
            except Exception as e:
                logger.warning(f"Error stopping WebSocket: {e}")

        if self._discovery:
            try:
                await self._discovery.stop()
            except Exception as e:
                logger.warning(f"Error stopping discovery: {e}")

        if self._proxy_server:
            try:
                await self._proxy_server.stop()
            except Exception as e:
                logger.warning(f"Error stopping proxy server: {e}")

        if self._backend:
            try:
                await self._backend.disconnect()
            except Exception as e:
                logger.warning(f"Error disconnecting backend: {e}")

        logger.info("LMS bridge stopped")

    # ------------------------------------------------------------------
    # Authentication
    # ------------------------------------------------------------------

    async def _authenticate(self) -> None:
        """Validate credentials against the Qobuz API."""
        user_id = self._cfg.user_id
        auth_token = self._cfg.auth_token

        # Fall back to cached token when not set in config
        if not (user_id and auth_token):
            cached = load_user_token()
            if cached:
                user_id = cached["user_id"]
                auth_token = cached["user_auth_token"]
                logger.info("Using cached Qobuz credentials")
            else:
                raise RuntimeError(
                    "No Qobuz credentials. Set QOBUZ_USER_ID + QOBUZ_AUTH_TOKEN "
                    "or run the authentication flow first."
                )

        self._api_client = QobuzAPIClient(OAUTH_APP_ID, OAUTH_APP_SECRET)
        if not await self._api_client.login_with_token(user_id=user_id, auth_token=auth_token):
            raise RuntimeError("Qobuz authentication failed — invalid credentials")

        # The LMS plugin already persists its credentials in server preferences.
        if not os.environ.get("QOBUZCONNECT_BRIDGE_DIR"):
            save_user_token(user_id=user_id, auth_token=auth_token, email="")
        logger.info(f"Authenticated as Qobuz user {user_id}")

    # ------------------------------------------------------------------
    # App connection
    # ------------------------------------------------------------------

    async def _on_external_playback(self) -> None:
        if self._discovery:
            self._discovery.clear_session()
        if self._ws_manager:
            self._ws_manager.release_external_playback()
        if self._player:
            await self._player.release_external_playback()

    def _on_app_connected(self, tokens: ConnectTokens) -> None:
        """Called by DiscoveryService when the Qobuz app provides JWT tokens."""
        logger.info("Qobuz app connected — setting up WebSocket...")
        asyncio.create_task(self._setup_websocket(tokens))

    async def _setup_websocket(self, tokens: ConnectTokens) -> None:
        assert self._queue is not None
        assert self._player is not None

        async with self._ws_setup_lock:
            try:
                if self._ws_manager is not None:
                    self._ws_manager.set_tokens(tokens, activate=True)
                    await self._ws_manager.start()
                    logger.info("Refreshed WebSocket tokens")
                    return

                component_config = self._build_component_config()
                self._ws_manager = WsManager(config=component_config)
                self._ws_manager.set_tokens(tokens, activate=True)
                assert self._api_client is not None
                self._ws_manager.set_token_refresher(self._api_client.get_ws_token)
                self._ws_manager.set_max_audio_quality(self._cfg.max_quality)

                self._queue_handler = QueueHandler(self._queue)
                self._playback_handler = PlaybackCommandHandler(
                    self._player,
                    on_quality_change=self._on_quality_change,
                )
                self._ws_manager.on_connected(self._playback_handler.note_connected)
                self._ws_manager.on_disconnected(self._playback_handler.note_disconnected)
                self._volume_handler = VolumeCommandHandler(self._player)

                self._player.set_next_track_callbacks(
                    get_callback=self._playback_handler.get_next_track_info,
                    clear_callback=self._playback_handler.clear_next_track_info,
                )

                self._player.set_next_track_request_callback(self._ws_manager.request_next_track)
                self._playback_handler.set_on_next_track_changed(
                    self._player.on_next_track_info_changed
                )

                for handler in (self._queue_handler, self._playback_handler, self._volume_handler):
                    for msg_type in handler.get_message_types():
                        self._ws_manager.register_handler(
                            msg_type, partial(_dispatch, handler.handle_message)
                        )
                self._ws_manager.register_handler(1, self._handle_protocol_error)

                # Upstream expects callbacks returning asyncio.Future.
                ws = self._ws_manager
                self._state_reporter = StateReporter(
                    player=self._player,
                    queue=self._queue,
                    send_callback=lambda report: asyncio.create_task(self._send_state_report(report)),
                )
                self._player.set_state_reporter(self._state_reporter)
                self._player.set_volume_report_callback(
                    lambda volume: asyncio.create_task(ws.send_volume_changed(volume))
                )
                self._player.set_file_quality_report_callback(
                    lambda quality: asyncio.create_task(ws.send_file_audio_quality_changed(quality))
                )

                await self._ws_manager.start()
                await self._state_reporter.start()
                await self._player.start()

                try:
                    vol = await self._player.get_volume()
                    await self._ws_manager.send_volume_changed(vol)
                except Exception as e:
                    logger.warning(f"Failed to send initial volume: {e}")

                logger.info("LMS bridge fully connected — ready to play")

            except Exception as e:
                logger.error(f"WebSocket setup failed: {e}", exc_info=True)

    # ------------------------------------------------------------------
    # Callbacks
    # ------------------------------------------------------------------

    async def _on_quality_change(self, new_quality: int) -> None:
        if new_quality == self._cfg.max_quality:
            return
        logger.info(f"Quality changed: {self._cfg.max_quality} → {new_quality}")
        self._cfg.max_quality = new_quality
        if self._metadata_service:
            self._metadata_service.set_max_quality(new_quality)
        if self._player:
            await self._player.reload_current_track()

    def _handle_protocol_error(self, msg_type: int, msg: object) -> None:
        error = getattr(msg, "error", None)
        has_error = callable(getattr(msg, "HasField", None)) and msg.HasField("error")  # type: ignore[attr-defined]
        if has_error and error:
            logger.error(f"Protocol error: code={error.code}, message={error.message}")
        else:
            logger.error(f"Protocol error (type {msg_type})")

    async def _send_state_report(self, report: PlaybackStateReport) -> None:
        if not self._ws_manager:
            return
        playing_state = wire_playing_state(report.playing_state)
        await self._ws_manager.send_state_update(
            playing_state=int(playing_state),
            buffer_state=int(report.buffer_state),
            position_ms=report.position_value_ms,
            position_timestamp_ms=report.position_timestamp_ms,
            duration_ms=report.duration_ms,
            queue_item_id=report.current_queue_item_id,
            queue_version_major=report.queue_version_major,
            queue_version_minor=report.queue_version_minor,
        )

    # ------------------------------------------------------------------
    # Config helper
    # ------------------------------------------------------------------

    def _build_component_config(self) -> Config:
        """Build a Config object from bridge config for use with core components."""
        import uuid as _uuid

        device_uuid = self._cfg.device_uuid or str(_uuid.uuid4())
        self._cfg.device_uuid = device_uuid

        return Config(
            qobuz=QobuzConfig(max_quality=self._cfg.max_quality),
            device=DeviceConfig(name=self._cfg.device_name, uuid=device_uuid),
            server=ServerConfig(
                http_port=self._cfg.http_port,
                bind_address=self._cfg.bind_address,
            ),
            logging=LoggingConfig(level=self._cfg.log_level),
        )
