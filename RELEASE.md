# Qobuz Connect for piCorePlayer and LMS 1.0.0

Play music from the Qobuz app on a Squeezebox or Squeezelite player managed by
Lyrion Music Server. Select your player in the plugin settings, give it a name
and look for it in the Qobuz Connect menu.

This community release combines [Leo Lobato’s QobuzProxy 1.9.0](https://github.com/leolobato/qobuz-proxy)
with the Python bridge and Perl plugin for LMS by [Fabrizio Balducci](https://github.com/fabrus69).
The archive includes the original MIT license and detailed credits.

- Transfer playback from the phone at the current position.
- Queue the next track in LMS for gapless playback on compatible players.
- Control playback, quality and volume and view track information in LMS.

Download **qobuz-connect-lms-1.0.0.tar.gz** and follow the piCorePlayer
installation section in the included README. A matching SHA-256 checksum
is provided. Installation requires SSH, Python 3.10+, pip and internet access
on the LMS host. This package uses a shell installer. It cannot be installed
by adding a repository URL to the LMS plugin manager.

The bridge handles one selected LMS player per instance. Gapless playback
depends on the player and stream format. Turn off shuffle, repeat and crossfade
in LMS for the first test. Sign in again if the saved session expires.
