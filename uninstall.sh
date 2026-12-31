#!/usr/bin/env sh
# ---------------------------------------------------------------------------
# uninstall.sh — Qobuz Connect plugin uninstaller for piCorePlayer
#
# Usage:
#   sh uninstall.sh [--lms-dir /path/to/lms/Plugins] [--bridge-dir /opt/qobuz-bridge]
#
# Tested on piCorePlayer 8.x (Tiny Core Linux, LMS 8.x / Lyrion Music Server 9.x).
# ---------------------------------------------------------------------------
set -e

# Defaults (can be overridden via CLI args)
LMS_PLUGIN_DIR=""
BRIDGE_DIR="/opt/qobuz-bridge"

# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------
while [ $# -gt 0 ]; do
    case "$1" in
        --lms-dir)    LMS_PLUGIN_DIR="$2"; shift 2 ;;
        --bridge-dir) BRIDGE_DIR="$2";     shift 2 ;;
        *) echo "Unknown option: $1"; exit 1 ;;
    esac
done

# ---------------------------------------------------------------------------
# Detect LMS Plugins directory
# ---------------------------------------------------------------------------
if [ -z "$LMS_PLUGIN_DIR" ]; then
    for candidate in \
        /mnt/mmcblk0p2/tce/slimserver/Cache/Plugins \
        /usr/local/slimserver/Cache/Plugins \
        /usr/local/slimserver/Plugins \
        /opt/slimserver/Plugins \
        /home/tc/.lms/Plugins \
        /mnt/mmcblk0p2/slimserver/Plugins
    do
        if [ -d "$candidate/QobuzConnect" ]; then
            LMS_PLUGIN_DIR="$candidate"
            break
        fi
    done
fi

if [ -z "$LMS_PLUGIN_DIR" ]; then
    echo "ERROR: Could not auto-detect LMS Plugins directory."
    echo "       Pass it explicitly: sh uninstall.sh --lms-dir /path/to/Plugins"
    exit 1
fi

if [ ! -f "$BRIDGE_DIR/lms_backend.py" ] || [ ! -f "$LMS_PLUGIN_DIR/QobuzConnect/Plugin.pm" ]; then
    echo "ERROR: expected Qobuz Connect bridge and plugin files were not found."
    exit 1
fi

echo "=== Qobuz Connect LMS Plugin Uninstaller ==="
echo "LMS Plugins dir : $LMS_PLUGIN_DIR"
echo "Bridge dir      : $BRIDGE_DIR"
echo ""

# ---------------------------------------------------------------------------
# 1. Remove Perl plugin
# ---------------------------------------------------------------------------
DEST_PLUGIN="$LMS_PLUGIN_DIR/QobuzConnect"
if [ -d "$DEST_PLUGIN" ]; then
    echo ">>> Removing Perl plugin from $DEST_PLUGIN..."
    rm -rf "$DEST_PLUGIN"
else
    echo ">>> Perl plugin not found at $DEST_PLUGIN, skipping."
fi

# ---------------------------------------------------------------------------
# 2. Remove bridge
# ---------------------------------------------------------------------------
if [ -d "$BRIDGE_DIR" ]; then
    echo ">>> Removing bridge from $BRIDGE_DIR..."
    rm -rf "$BRIDGE_DIR"
else
    echo ">>> Bridge not found at $BRIDGE_DIR, skipping."
fi

# ---------------------------------------------------------------------------
# 3. piCorePlayer backup
# ---------------------------------------------------------------------------
if command -v pcp >/dev/null 2>&1 || [ -f /usr/local/bin/pcp ]; then
    echo ""
    echo ">>> piCorePlayer detected — backing up changes..."
    pcp bu 2>/dev/null || echo "    (pcp bu failed — run it manually)"
fi

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
echo ""
echo "=== Uninstallation complete ==="
echo ""
echo "Next steps:"
echo "  1. Restart LMS:  use the piCorePlayer LMS page"
