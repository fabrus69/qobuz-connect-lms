# Qobuz Connect for piCorePlayer and LMS

Choose a Squeezebox or Squeezelite player in the Qobuz app and control it
from your phone or desktop. The plugin runs on the Raspberry Pi hosting
[Lyrion Music Server](https://lyrion.org/) (LMS).

[Guida in italiano](RELEASE.it.md) · **[Install with LMS](#install-with-lms)** ·
[Update or remove](#update-or-remove-the-lms-plugin) ·
[Troubleshooting](#troubleshooting)

| Component | Author | Version |
|---|---|---|
| [QobuzProxy engine](https://github.com/leolobato/qobuz-proxy) | [Leo Lobato](https://github.com/leolobato) | 1.9.0 |
| [Python bridge](bridge/) and [Perl plugin for LMS](Plugins/QobuzConnect/) | [Fabrizio Balducci](https://github.com/fabrus69) | 1.0.3 |

The integration adds LMS player selection, native queueing for gapless
playback and transfer from your phone at the current track position.
It requires a Qobuz account with streaming access and one configured LMS player.

This is an independent community project. It is not affiliated with Qobuz,
piCorePlayer or Lyrion Music Server. See [credits](CREDITS.md) and the
[MIT license](LICENSE).

## Install with LMS

You need a configured Squeezebox or Squeezelite player, a Qobuz streaming
account, Python 3.10+ and pip on the LMS host. On piCorePlayer check
`python3 --version` and `python3 -m pip --version`. If needed, install the
extensions with `tce-load -wi python3.tcz python3-pip.tcz`. LMS must be able to
write to its plugin directory and reach PyPI. Use one installation method per server.

### Private release

While this project is private, sign in to GitHub on your computer and download
`QobuzConnect-v1.0.3.zip`, its `.sha256` file and `repo-local.xml` from
[release v1.0.3](https://github.com/fabrus69/qobuz-connect-lms/releases/tag/v1.0.3).
From the download directory on macOS, run the following commands. On Linux use
`sha256sum -c` for the first command. Stop if verification fails. Replace
`picoreplayer.local` with the LMS host name or address if needed.

```sh
shasum -a 256 -c QobuzConnect-v1.0.3.zip.sha256
ssh tc@picoreplayer.local 'mkdir -p /tmp/qobuz-lms-repo'
scp QobuzConnect-v1.0.3.zip repo-local.xml tc@picoreplayer.local:/tmp/qobuz-lms-repo/
ssh tc@picoreplayer.local 'cd /tmp/qobuz-lms-repo && python3 -m http.server 8766 --bind 127.0.0.1'
```

Leave this terminal open. In **Settings → Plugins → Additional repositories**
add the following address. It points to the LMS host itself.

```text
http://127.0.0.1:8766/repo-local.xml
```

After installation remove this temporary address from the list, apply the
change and press Ctrl+C in the terminal. Repeat with the next release for updates.
Keep the repository address in place if you intend to run the server continuously.

### Public repository

Use this address only when both the index and ZIP are publicly downloadable.
A private GitHub repository can return HTTP 404 to LMS even when your browser
is signed in. Never put an access token in the URL.

```text
https://raw.githubusercontent.com/fabrus69/qobuz-connect-lms/main/repo.xml
```

### Activate and sign in

1. Apply the repository change, enable **Qobuz Connect** and restart LMS when prompted.
2. Open **Settings → Plugins → Qobuz Connect**. Allow a few minutes for Python
   setup. The plugin installs QobuzProxy and the bridge before sign-in.
3. Select your player and choose **Sign in with Qobuz**. Allow pop-ups and
   leave LMS open. Enter credentials only on Qobuz. If more than ten minutes
   have passed, reload settings before starting sign-in.
4. On the same LAN, open Qobuz, select the device in the Connect menu and play a track.

LMS saves your email, user ID and session token in its preferences. Protect the
server and backups. Sign in again if the session expires. Never share unredacted logs.

### Update or remove the LMS plugin

Use **Settings → Plugins** to apply updates or deselect Qobuz Connect. Restart
LMS when prompted. Playback stops during restart. A new plugin version may
reinstall dependencies. LMS can retain the account and selected player after
removal. For a fresh login, stop LMS and move `prefs/plugin/qobuzconnect.prefs`
to a private location outside the active preferences directory before restarting.
Other Qobuz plugins have separate files.

## How it works

```text
Qobuz app ── Qobuz Connect ── QobuzProxy 1.9.0
                                      │
LMS Perl plugin ── manages ── Python LMS bridge
                                      │
                         CLI commands and HTTP audio
                                      │
                             Lyrion Music Server
                                      │
                           Squeezebox / Squeezelite
```

The **Python bridge** is a standalone process that:

1. Registers itself as a Qobuz Connect device (mDNS + HTTP on port 8690)
2. Connects to the Qobuz WebSocket servers once the app provides JWT tokens
3. Translates playback commands into LMS CLI calls (TCP port 9090)
4. Proxies the Qobuz audio stream locally (HTTP on port 7121) so LMS receives
   it with the correct headers

The **Perl plugin** integrates with LMS to provide a settings UI and manages the bridge process lifecycle (start, stop, watchdog restart).

---

## LMS integration

The `qobuz_proxy/` package matches upstream 1.9.0 (commit `1f2951c`).
`bridge/lms_player.py` passes the initial position from the upstream player
to the LMS backend. The backend combines the normal play and seek calls
into a single native start. When upgrading upstream, run the LMS handoff
and gapless tests to check that the player still uses this call sequence.

## Transferring playback from the Qobuz app

Install the Perl plugin and the Python bridge together, then restart LMS.
The plugin registers the `qobuzconnect startat` command at server startup.
When the app transfers a track with a positive position, the bridge queues
the stream without starting it. The plugin checks the player and URL before
requesting a single LMS jump with the initial time offset. Older plugins
continue to use play followed by seek.

To test, play a track on the phone for at least 30 seconds, select the
Squeezebox and listen for any audio from the beginning of the track.
Check the bridge log for `LMS native start at`. This confirms command
acceptance. A subsequent `LMS ignored initial position` means that the
bridge detected a clock behind the target and tried a corrective seek.

## Gapless playback

When Qobuz supplies the next item, the bridge adds one stream to the native
LMS playlist. LMS can buffer it while the current track plays. The bridge
updates Qobuz and the displayed metadata when LMS switches to that stream.

For a listening test, turn off shuffle, repeat and crossfade in LMS. Choose
two consecutive tracks from a continuous album with the same audio format.
The second track should appear in the LMS queue before the first ends.
Check that the transition occurs once and that the title and position change.

The bridge skips preloading if LMS shuffle or repeat is active, another item
is already queued, or the stream cannot be verified. Audible continuity
depends on the player, buffering and any format changes between tracks.

## Requirements

| Component | Version |
|-----------|---------|
| LMS / Lyrion Music Server | 8.x or 9.x |
| Python | 3.10+ |
| piCorePlayer | 8.x (or any Linux running LMS) |
| qobuz-proxy Python package | 1.9.0 (bundled, [upstream](https://github.com/leolobato/qobuz-proxy)) |

---

## SSH only · Update an external bridge

Run the updater from the extracted directory on your computer. Replace the
hostname with the address of your Raspberry Pi.

```sh
./install-raspberry.py tc@picoreplayer.local
```

The script uses Python 3.10+, OpenSSH, an existing trusted host key and SSH key
authentication. The remote user needs passwordless sudo. It targets the
standard installation in `/opt/qobuz-bridge` with LMS plugins under
`/mnt/mmcblk0p2/tce/slimserver/Cache/Plugins`, ports 8690 and 7121, an
active bridge and the same installed engine version. It deploys the current
working tree, including uncommitted changes. Use `install.sh` on the device
for first installation or dependency changes.

Playback will stop. The script checks the new bridge, backs up the old files
to `/mnt/mmcblk0p2/tce/qobuz-backup-*/previous.tgz`, and restarts the bridge
or LMS if plugin files changed. Existing preferences and `env.conf` are kept.
On startup failure it attempts to restore the previous files. After startup
it runs `pcp bu` and verifies the bridge files in `mydata.tgz`. A persistence
failure leaves the new version running. Check the backup before rebooting.

## SSH only · Install an external bridge on piCorePlayer

This release includes the Perl plugin, the Python bridge and QobuzProxy.
For a manual installation, run the following steps on the Raspberry Pi hosting LMS.

1. Download the archive and its `.sha256` file to the same directory.
   Run `shasum -a 256 -c qobuz-connect-lms-1.0.3.tar.gz.sha256` on macOS or
   `sha256sum -c qobuz-connect-lms-1.0.3.tar.gz.sha256` on Linux. Stop if the
   checksum does not match. Replace the hostname below
   if your player uses another name. From the download directory, run

   ```sh
   scp qobuz-connect-lms-1.0.3.tar.gz tc@picoreplayer.local:/tmp/
   ssh tc@picoreplayer.local
   ```

2. On piCorePlayer, install Python and pip if needed. Extract the archive and
   install the plugin. The installer uses pip to download dependencies.

   ```sh
   tce-load -wi python3.tcz python3-pip.tcz
   cd /tmp
   tar xzf qobuz-connect-lms-1.0.3.tar.gz
   cd qobuz-connect-lms-1.0.3
   sudo sh install.sh
   ```

   If LMS uses a custom plugin directory, pass `--lms-dir /path/to/Plugins`.
   Confirm that the piCorePlayer backup succeeds before rebooting.

3. Restart LMS from the piCorePlayer LMS page. Open **Settings → Plugins →
   Qobuz Connect** in LMS. Select the Squeezebox player, choose a device name,
   then click **Sign in with Qobuz** and finish in the new tab.
4. Open the Qobuz app on the same local network and select that device from
   the Connect menu. To verify playback, start a track and try pause and resume.

Use a trusted local network. LMS stores the account email, user ID and session
token in its preferences. Protect the LMS settings and backups. Sign in again
if the session expires. Never include tokens or unredacted logs in issues.

To uninstall, stop LMS and run `sudo sh uninstall.sh` from the extracted
directory, then start LMS again. This removes the dedicated bridge and plugin
directories. LMS preferences and older backups may still contain account data.

---

## Manual usage (without LMS plugin)

The bridge can run standalone without the Perl plugin:

```sh
# From the repository root, with dependencies installed
python3 -m bridge \
  --user-id YOUR_USER_ID \
  --auth-token YOUR_AUTH_TOKEN \
  --player-mac aa:bb:cc:dd:ee:ff \
  --device-name "My Squeezebox" \
  --lms-host localhost \
  --max-quality 6
```

All options can also be set via environment variables:

| Env var | Default | Description |
|---------|---------|-------------|
| `QOBUZ_USER_ID` | — | Qobuz user ID (required) |
| `QOBUZ_AUTH_TOKEN` | — | Qobuz auth token (required) |
| `QOBUZ_MAX_QUALITY` | `6` | 5=MP3, 6=CD, 7=Hi-Res 96k, 27=Hi-Res 192k |
| `QOBUZPROXY_DEVICE_NAME` | `Squeezebox` | Device name in Qobuz app |
| `LMS_HOST` | `localhost` | LMS server host |
| `LMS_CLI_PORT` | `9090` | LMS CLI TCP port |
| `LMS_PLAYER_MAC` | — | Target player MAC address (required) |
| `QOBUZPROXY_HTTP_PORT` | `8690` | Qobuz Connect HTTP discovery port |
| `QOBUZPROXY_PROXY_PORT` | `7121` | Local audio proxy port |
| `QOBUZPROXY_LOG_LEVEL` | `info` | debug / info / warning / error |

---

## Finding your Squeezebox MAC address

In the LMS web UI: **Settings → Player** — the MAC address is shown next to
each connected player.

Or from the LMS CLI:
```
echo "players 0 10" | nc localhost 9090
```

---

## Architecture notes

### LMS CLI protocol

The bridge speaks to LMS over its built-in CLI protocol (TCP port 9090,
line-oriented text). Key commands sent by the bridge:

```
# Start playback (URL is the local proxy URL)
aa:bb:cc:dd:ee:ff playlist play http://127.0.0.1:7121/audio/12345.flac

# Pause / resume
aa:bb:cc:dd:ee:ff pause 1
aa:bb:cc:dd:ee:ff pause 0

# Stop
aa:bb:cc:dd:ee:ff stop

# Seek to position (seconds)
aa:bb:cc:dd:ee:ff time 45.0

# Volume (0-100)
aa:bb:cc:dd:ee:ff mixer volume 75
```

### Audio proxy

The Qobuz CDN returns time-limited signed URLs that expire after ~5 minutes
and require specific HTTP headers. The audio proxy (`AudioProxyServer` from
the parent project, port 7121) sits between LMS and the Qobuz CDN, serving
a stable `http://127.0.0.1:7121/audio/<track_id>.flac` URL to LMS while
refreshing the upstream URL transparently.

### Quality

Qobuz quality levels:

| Code | Format |
|------|--------|
| 5 | MP3 320 kbps |
| 6 | FLAC 16-bit / 44.1 kHz (CD) |
| 7 | FLAC 24-bit / 96 kHz |
| 27 | FLAC 24-bit / 192 kHz |

Choose a format supported by your player, DAC and network. LMS transcoding
settings can affect the actual output format.

---

## Troubleshooting

**Device not appearing in Qobuz app**
- Check that port 8690 is reachable from your phone/desktop
- Verify mDNS (Bonjour/Avahi) is working on the Pi: `avahi-browse -a`
- Check bridge log: `tail -f /tmp/qobuzconnect-bridge.log`

**Python setup or sign-in fails**
- Check `Cache/InstalledPlugins/Plugins/QobuzConnect/runtime/setup.log` on
  the LMS host. Verify pip and network access, then restart LMS to retry.
- If setup succeeded, reload the settings page and allow pop-ups. Check
  `server.log` and `qobuzconnect-bridge.log` (often in `/tmp` on piCorePlayer).
- If an old settings page persists, restart LMS when playback is stopped and reload it.

**External bridge installed via SSH**
- Confirm Python 3 and qobuz-proxy are installed: `PYTHONPATH=/opt/qobuz-bridge/lib python3 -c "import qobuz_proxy"`
- Check LMS log for Perl errors
- Try running the bridge manually (see "Manual usage" above)

**No audio / LMS not playing**
- Verify the player MAC is correct
- Confirm LMS CLI is accessible: `echo "version ?" | nc localhost 9090`
- Check that port 7121 is not blocked by a firewall
