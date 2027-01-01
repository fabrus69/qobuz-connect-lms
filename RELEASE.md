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

## Install with LMS

The LMS host needs Python 3.10+, pip and access to GitHub and PyPI.
In **Settings → Plugins → Additional repositories**, add the following URL
and click **Apply**.

```text
https://raw.githubusercontent.com/fabrus69/qobuz-connect-lms/main/repo.xml
```

1. Enable **Qobuz Connect**, apply the change and restart LMS when prompted.
2. Open the plugin settings and wait for Python setup to finish.
3. Select your player and click **Sign in with Qobuz**. Allow pop-ups and
   leave LMS open while you sign in on Qobuz.

If you used the test repository, replace its loopback URL with the public
address above and keep the plugin enabled. LMS handles future updates.

[English installation guide](https://github.com/fabrus69/qobuz-connect-lms/blob/main/README.md#install-with-lms) ·
[Guida in italiano](https://github.com/fabrus69/qobuz-connect-lms/blob/main/RELEASE.it.md#installazione-con-lms)

For an external bridge via SSH, download `qobuz-connect-lms-1.0.3.tar.gz`
and its SHA-256 file. Follow the manual installation instructions in the README.

The bridge handles one selected LMS player per instance. Gapless playback
depends on the player and stream format. Turn off shuffle, repeat and crossfade
in LMS for the first test. Sign in again if the saved session expires.
