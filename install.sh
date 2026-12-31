#!/usr/bin/env sh
# ---------------------------------------------------------------------------
# install.sh — Qobuz Connect plugin installer for piCorePlayer
#
# Usage:
#   sh install.sh [--lms-dir /path/to/lms/Plugins] [--bridge-dir /opt/qobuz-bridge]
#
# Tested on piCorePlayer 8.x (Tiny Core Linux, LMS 8.x / Lyrion Music Server 9.x).
# Run as root or with sudo.
#
# What this script does:
#   1. Checks that Python 3 and pip are available
#   2. Installs the qobuz-proxy Python package (and its dependencies)
#   3. Copies the bridge code to BRIDGE_DIR
#   4. Copies the Perl plugin to the LMS Plugins directory
#   5. Saves the bridge with piCorePlayer backup. LMS launches the bridge.
#   6. Prints post-install instructions
# ---------------------------------------------------------------------------
set -e

REPO_ROOT="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_SRC="$REPO_ROOT/Plugins/QobuzConnect"
BRIDGE_SRC="$REPO_ROOT/bridge"

# Defaults (can be overridden via CLI args)
LMS_PLUGIN_DIR=""
BRIDGE_DIR="/opt/qobuz-bridge"

# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------
while [ $# -gt 0 ]; do
    case "$1" in
        --lms-dir)   LMS_PLUGIN_DIR="$2"; shift 2 ;;
        --bridge-dir) BRIDGE_DIR="$2";   shift 2 ;;
        *) echo "Unknown option: $1"; exit 1 ;;
    esac
done

# ---------------------------------------------------------------------------
# Detect LMS Plugins directory
# ---------------------------------------------------------------------------
if [ -z "$LMS_PLUGIN_DIR" ]; then
    # Prefer the persistent cache, including on first install with no Plugins directory.
    if [ -d /mnt/mmcblk0p2/tce/slimserver/Cache ]; then
        LMS_PLUGIN_DIR=/mnt/mmcblk0p2/tce/slimserver/Cache/Plugins
    fi
fi
if [ -z "$LMS_PLUGIN_DIR" ]; then
    # Common piCorePlayer locations
    for candidate in \
        /usr/local/slimserver/Cache/Plugins \
        /usr/local/slimserver/Plugins \
        /opt/slimserver/Plugins \
        /home/tc/.lms/Plugins \
        /mnt/mmcblk0p2/slimserver/Plugins
    do
        if [ -d "$candidate" ]; then
            LMS_PLUGIN_DIR="$candidate"
            break
        fi
    done
fi

if [ -z "$LMS_PLUGIN_DIR" ]; then
    echo "ERROR: Could not auto-detect LMS Plugins directory."
    echo "       Pass it explicitly: sh install.sh --lms-dir /path/to/Plugins"
    exit 1
fi

echo "=== Qobuz Connect LMS Plugin Installer ==="
echo "LMS Plugins dir : $LMS_PLUGIN_DIR"
echo "Bridge dir      : $BRIDGE_DIR"
echo ""

# ---------------------------------------------------------------------------
# 1. Check Python 3
# ---------------------------------------------------------------------------
if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: python3 not found. On piCorePlayer install it via:"
    echo "  tce-load -wi python3.tcz"
    exit 1
fi

if ! python3 -m pip --version >/dev/null 2>&1; then
    echo "ERROR: pip3 not found. On piCorePlayer install it via:"
    echo "  tce-load -wi python3-pip.tcz"
    exit 1
fi

python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || {
    echo "ERROR: Python 3.10 or later is required."
    exit 1
}
PIP="python3 -m pip"

# ---------------------------------------------------------------------------
# 2. Install the qobuz-proxy Python package into BRIDGE_DIR/lib
#    (--target avoids user/root site-packages issues on piCorePlayer)
# ---------------------------------------------------------------------------
echo ">>> Installing qobuz-proxy Python package..."
mkdir -p "$BRIDGE_DIR/lib"
$PIP install --quiet --upgrade --target "$BRIDGE_DIR/lib" "$REPO_ROOT"

# ---------------------------------------------------------------------------
# 3. Copy bridge code to BRIDGE_DIR
# ---------------------------------------------------------------------------
echo ">>> Copying bridge to $BRIDGE_DIR..."
mkdir -p "$BRIDGE_DIR"
cp "$BRIDGE_SRC"/*.py "$BRIDGE_DIR/"
chmod +x "$BRIDGE_DIR/__main__.py"

# Write a small launcher script so the plugin can call "python3 -m bridge"
# from the correct working directory without needing a venv.
cat > "$BRIDGE_DIR/run_bridge.sh" << 'EOF'
#!/usr/bin/env sh
# Wrapper invoked by the Perl plugin; sets PYTHONPATH then launches bridge.
BRIDGE_DIR="$(dirname "$0")"
export PYTHONPATH="$BRIDGE_DIR/lib${PYTHONPATH:+:$PYTHONPATH}"
exec python3 "$BRIDGE_DIR/__main__.py" "$@"
EOF
chmod +x "$BRIDGE_DIR/run_bridge.sh"

# ---------------------------------------------------------------------------
# 4. Copy Perl plugin to LMS
# ---------------------------------------------------------------------------
DEST_PLUGIN="$LMS_PLUGIN_DIR/QobuzConnect"
echo ">>> Installing Perl plugin to $DEST_PLUGIN..."
mkdir -p "$DEST_PLUGIN"
cp "$REPO_ROOT/LICENSE" "$REPO_ROOT/CREDITS.md" "$DEST_PLUGIN/"
cp "$PLUGIN_SRC/Plugin.pm"   "$DEST_PLUGIN/"
cp "$PLUGIN_SRC/Settings.pm" "$DEST_PLUGIN/"
cp "$PLUGIN_SRC/install.xml"        "$DEST_PLUGIN/"
cp "$PLUGIN_SRC/strings.txt"        "$DEST_PLUGIN/"
cp -r "$PLUGIN_SRC/HTML"            "$DEST_PLUGIN/"

# Export bridge dir so the Perl plugin can find the Python script
PLUGIN_ENV="$DEST_PLUGIN/env.conf"
cat > "$PLUGIN_ENV" << EOF
QOBUZCONNECT_BRIDGE_DIR=$BRIDGE_DIR
QOBUZCONNECT_PYTHON=python3
PYTHONPATH=$BRIDGE_DIR/lib
EOF
echo ">>> Plugin env written to $PLUGIN_ENV"

# ---------------------------------------------------------------------------
# 5. piCorePlayer startup persistence
# ---------------------------------------------------------------------------
# piCorePlayer stores the root filesystem in a squashfs image; changes must
# be backed up to the SD card or they are lost on reboot.
if command -v pcp >/dev/null 2>&1 || [ -f /usr/local/bin/pcp ]; then
    echo ""
    echo ">>> piCorePlayer detected — backing up changes..."
    pcp bu 2>/dev/null || echo "    (pcp bu failed — run it manually)"
fi

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
echo ""
echo "=== Installation complete ==="
echo ""
echo "Next steps:"
echo "  1. Restart LMS:  use the piCorePlayer LMS page"
echo "  2. Open LMS web UI → Settings → Plugins → Qobuz Connect"
echo "  3. Enter your Qobuz credentials, select the target player, and save"
echo "  4. The bridge will start automatically and your Squeezebox will appear"
echo "     as a Qobuz Connect device in the Qobuz app"
echo ""
echo "Bridge log: qobuzconnect-bridge.log in the LMS log directory"
