# Credits and provenance

## QobuzProxy 1.9.0

[Leo Lobato (@leolobato)](https://github.com/leolobato) created
[QobuzProxy](https://github.com/leolobato/qobuz-proxy), the engine used here
for discovery, the Qobuz Connect protocol, authentication, queue management,
playback coordination and HTTP audio delivery.

The bundled `qobuz_proxy/` tree and the protocol definitions in `protos/`
come from the 1.9.0 snapshot imported through
[fabrus69/qobuz-proxy](https://github.com/fabrus69/qobuz-proxy/tree/1f2951cb2602a920cde7731f47cfd2169f4e3325).
The engine source is unchanged. The distribution includes upstream tests
and extends the Python packaging to include the LMS bridge.

Copyright (c) 2026 leolobato. The original [MIT license](LICENSE) is included.

## piCorePlayer and Lyrion Music Server

[Fabrizio Balducci](https://github.com/fabrus69) developed the LMS integration.

- `Plugins/QobuzConnect/` provides the Perl plugin, settings page, process
  supervision, track metadata and the native playback start command.
- `bridge/` connects the engine to an LMS player, manages the next track
  in the LMS queue and preserves the initial playback position.
- The installation scripts and LMS-specific tests accompany this integration.

## Upstream acknowledgments

QobuzProxy credits [Tobias Guyer](https://github.com/tobiasguyer) for the
protocol work in [StreamCore32](https://github.com/tobiasguyer/StreamCore32).
For device types and icons, upstream also acknowledges
[qonductor by @nickblt](https://github.com/nickblt/qonductor) and
[qobuz-connect by @ciaens](https://github.com/ciaens/qobuz-connect).
