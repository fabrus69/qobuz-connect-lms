# Qobuz Connect for piCorePlayer and LMS 1.0.3

Play music from the Qobuz app on a Squeezebox or Squeezelite player managed by
Lyrion Music Server. Select your player in the plugin settings, give it a name
and look for it in the Qobuz Connect menu.

This community release combines [Leo Lobato’s QobuzProxy 1.9.0](https://github.com/leolobato/qobuz-proxy)
with the Python bridge and Perl plugin for LMS by [Fabrizio Balducci](https://github.com/fabrus69).
The archive includes the original MIT license and detailed credits.

- Transfer playback from the phone at the current position.
- Queue the next track in LMS for gapless playback on compatible players.
- Control playback, quality and volume and view track information in LMS.

## What changed in 1.0.3

The settings page now displays the player selector and credit separators
correctly. Versioned ZIP timestamps help LMS refresh cached templates.
This release includes OAuth sign-in and automatic Python setup on piCorePlayer.

## Installation

See the [English instructions](https://github.com/fabrus69/qobuz-connect-lms/blob/v1.0.3/README.md#install-with-lms)
or the [Italian guide](https://github.com/fabrus69/qobuz-connect-lms/blob/v1.0.3/RELEASE.it.md).

- **Private LMS installation** — Download `repo-local.xml`, `QobuzConnect-v1.0.3.zip`
  and its SHA-256 file. Serve the index and ZIP together on the LMS host as
  described in the guide. The local index uses port 8766.
- **Existing LMS installation** — Apply the update in Settings → Plugins.
  Restart LMS and wait for Python setup to finish before signing in.
- **External bridge via SSH** — Download `qobuz-connect-lms-1.0.3.tar.gz` and
  its SHA-256 file. Follow the manual installation instructions in the README.

The LMS host needs Python 3.10+, pip and access to PyPI. Select your player,
allow pop-ups and sign in on Qobuz. LMS may retain the session after removal.

The bridge handles one selected LMS player per instance. Gapless playback
depends on the player and stream format. Turn off shuffle, repeat and crossfade
in LMS for the first test. Sign in again if the saved session expires.
