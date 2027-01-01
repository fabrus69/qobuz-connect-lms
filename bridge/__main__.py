"""
LMS Bridge entry point.

Usage:
    python3 -m bridge [options]

All options can also be set via environment variables (see --help).
"""

import argparse
import asyncio
import json
import logging
import os
import sys

if __package__:
    from .lms_app import LMSBridgeApp, LMSBridgeConfig
else:
    from lms_app import LMSBridgeApp, LMSBridgeConfig  # type: ignore[import-not-found,no-redef]


def _parse_args() -> LMSBridgeConfig:
    parser = argparse.ArgumentParser(
        description="Qobuz Connect → LMS bridge",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    # Qobuz credentials
    parser.add_argument(
        "--user-id",
        default=os.environ.get("QOBUZ_USER_ID", ""),
        help="Qobuz user ID [env: QOBUZ_USER_ID]",
    )
    parser.add_argument(
        "--auth-token",
        default=os.environ.get("QOBUZ_AUTH_TOKEN", ""),
        help="Qobuz auth token [env: QOBUZ_AUTH_TOKEN]",
    )
    parser.add_argument(
        "--max-quality",
        type=int,
        default=int(os.environ.get("QOBUZ_MAX_QUALITY", "6")),
        choices=[5, 6, 7, 27],
        help="Max streaming quality: 5=MP3, 6=CD, 7=Hi-Res 96k, 27=Hi-Res 192k "
             "[env: QOBUZ_MAX_QUALITY]",
    )

    # Device identity
    parser.add_argument(
        "--device-name",
        default=os.environ.get("QOBUZPROXY_DEVICE_NAME", "Squeezebox"),
        help="Device name shown in Qobuz app [env: QOBUZPROXY_DEVICE_NAME]",
    )
    parser.add_argument(
        "--device-uuid",
        default=os.environ.get("QOBUZPROXY_DEVICE_UUID", ""),
        help="Device UUID (auto-generated if empty) [env: QOBUZPROXY_DEVICE_UUID]",
    )

    # LMS connection
    parser.add_argument(
        "--lms-host",
        default=os.environ.get("LMS_HOST", "localhost"),
        help="LMS server hostname or IP [env: LMS_HOST]",
    )
    parser.add_argument(
        "--lms-cli-port",
        type=int,
        default=int(os.environ.get("LMS_CLI_PORT", "9090")),
        help="LMS CLI TCP port [env: LMS_CLI_PORT]",
    )
    parser.add_argument(
        "--player-mac",
        default=os.environ.get("LMS_PLAYER_MAC", ""),
        required=not os.environ.get("LMS_PLAYER_MAC"),
        help="Squeezebox player MAC address (e.g. aa:bb:cc:dd:ee:ff) [env: LMS_PLAYER_MAC]",
    )

    # HTTP / proxy ports
    parser.add_argument(
        "--http-port",
        type=int,
        default=int(os.environ.get("QOBUZPROXY_HTTP_PORT", "8690")),
        help="HTTP discovery port [env: QOBUZPROXY_HTTP_PORT]",
    )
    parser.add_argument(
        "--proxy-port",
        type=int,
        default=int(os.environ.get("QOBUZPROXY_PROXY_PORT", "7121")),
        help="Audio proxy port [env: QOBUZPROXY_PROXY_PORT]",
    )
    parser.add_argument(
        "--bind",
        default=os.environ.get("QOBUZPROXY_BIND", "0.0.0.0"),
        dest="bind_address",
        help="Bind address for HTTP and proxy servers [env: QOBUZPROXY_BIND]",
    )

    # Logging
    parser.add_argument(
        "--log-level",
        default=os.environ.get("QOBUZPROXY_LOG_LEVEL", "info"),
        choices=["debug", "info", "warning", "error"],
        help="Log level [env: QOBUZPROXY_LOG_LEVEL]",
    )

    args = parser.parse_args()

    return LMSBridgeConfig(
        user_id=args.user_id,
        auth_token=args.auth_token,
        max_quality=args.max_quality,
        device_name=args.device_name,
        device_uuid=args.device_uuid,
        lms_host=args.lms_host,
        lms_cli_port=args.lms_cli_port,
        player_mac=args.player_mac,
        http_port=args.http_port,
        proxy_port=args.proxy_port,
        bind_address=args.bind_address,
        log_level=args.log_level,
    )


def _configure_logging(level: str) -> None:
    numeric = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def main() -> None:
    if sys.argv[1:] == ["--lms-oauth"]:
        from qobuz_proxy.auth.oauth import exchange_code

        # The LMS parent owns the pipes. Never log the callback or the response.
        code = sys.stdin.readline(2050).strip()
        if not code or len(code) > 2048:
            raise SystemExit(1)
        try:
            credentials = asyncio.run(exchange_code(code))
        except Exception:
            raise SystemExit(1) from None
        print(json.dumps(credentials))
        return

    cfg = _parse_args()
    _configure_logging(cfg.log_level)

    logger = logging.getLogger("bridge")
    logger.info(
        f"LMS bridge starting — device: {cfg.device_name!r}, "
        f"player: {cfg.player_mac}, LMS: {cfg.lms_host}:{cfg.lms_cli_port}"
    )

    app = LMSBridgeApp(cfg)
    asyncio.run(app.run())


if __name__ == "__main__":
    main()
