# Qobuz Connect — LMS Plugin

A plugin for [Logitech Media Server](https://lyrion.org/) (LMS / Lyrion Music Server) that makes any Squeezebox player appear as a **Qobuz Connect** device in the official Qobuz app.

Control playback directly from the Qobuz iOS/Android/desktop app, exactly as you would with a Sonos or HEOS speaker.

---

## How it works

```
Qobuz app
    │  Qobuz Connect protocol (mDNS + WebSocket + protobuf)
    ▼
[LMS Plugin / Perl]  ──── manages lifecycle ────►  [Python Bridge]
                                                         │
                                         ┌───────────────┴──────────────────┐
                                         │  qobuz_proxy core               │
                                         │  ┌──────────────┐               │
                                         │  │ LMS Backend  │               │
                                         │  │  (CLI :9090) │               │
                                         │  └──────┬───────┘               │
                                         │         │ LMS CLI commands       │
                                         │  ┌──────▼───────┐               │
                                         │  │ Audio Proxy  │               │
                                         │  │  (:7121)     │               │
                                         │  └──────┬───────┘               │
                                         └─────────┼───────────────────────┘
                                                   │ HTTP stream
                                                   ▼
                                           LMS → Squeezebox player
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
| qobuz-proxy Python package | 1.9.0 (bundled, [upstream](https://github.com/fabrus69/qobuz-proxy/tree/1f2951c)) |

---

## Update an existing piCorePlayer installation from your computer

From the repository root, run the following command. The default SSH target
is `tc@192.168.1.99`. To select another host, pass `tc@hostname` as an argument.

```sh
./install-raspberry.py
```

The script uses Python 3, OpenSSH, an existing trusted host key and SSH key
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

## Installation on piCorePlayer

```sh
# 1. SSH into your piCorePlayer
ssh tc@picoreplayer.local

# 2. Install Python 3 if not already present
tce-load -wi python3.tcz python3-pip.tcz

# 3. Clone or copy the qobuz-connect-lms repository to the player
#    (or use scp from your workstation)
scp -r /path/to/qobuz-connect-lms tc@picoreplayer.local:/home/tc/

# 4. Run the installer as root
cd /home/tc/qobuz-connect-lms
sudo sh install.sh

# 5. Restart LMS
sudo service lms restart
```

### Post-install

1. Open LMS web UI → **Settings → Plugins → Qobuz Connect**
2. Fill in:
   - **Qobuz User ID** and **Auth Token** (from the Qobuz desktop app or API)
   - **Squeezebox Player** — select the target player from the dropdown
   - **Device Name** — how it will appear in the Qobuz app
3. Click **Save** — the bridge starts automatically
4. Open the Qobuz app → Connect → your device should appear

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

Choose based on your network bandwidth and DAC capability. Most Squeezebox
hardware supports up to 24/96; the Touch and later models support 24/192.

---

## Troubleshooting

**Device not appearing in Qobuz app**
- Check that port 8690 is reachable from your phone/desktop
- Verify mDNS (Bonjour/Avahi) is working on the Pi: `avahi-browse -a`
- Check bridge log: `tail -f /tmp/qobuzconnect-bridge.log`

**Bridge not starting**
- Confirm Python 3 and qobuz-proxy are installed: `PYTHONPATH=/opt/qobuz-bridge/lib python3 -c "import qobuz_proxy"`
- Check LMS log for Perl errors
- Try running the bridge manually (see "Manual usage" above)

**No audio / LMS not playing**
- Verify the player MAC is correct
- Confirm LMS CLI is accessible: `echo "version ?" | nc localhost 9090`
- Check that port 7121 is not blocked by a firewall
