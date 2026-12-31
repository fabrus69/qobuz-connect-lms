"""Adapt Qobuz Proxy's play-then-seek sequence to native LMS positioning."""

from qobuz_proxy.playback import QobuzPlayer

if __package__:
    from .lms_backend import LMSBackend
else:
    from lms_backend import LMSBackend  # type: ignore[import-not-found,no-redef]


class LMSPlayer(QobuzPlayer):
    backend: LMSBackend

    async def _start_playback(self, start_position_ms: int = 0) -> bool:
        # Upstream supplies the position here but calls backend.play without it.
        # Keep URL resolution, state updates and listening reports in upstream.
        with self.backend.starting_at(start_position_ms):
            return await super()._start_playback(start_position_ms)
