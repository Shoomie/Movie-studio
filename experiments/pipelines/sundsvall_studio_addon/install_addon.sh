#!/usr/bin/env bash
set -euo pipefail

# Install the Sundsvall Studio — PixRenderer Bridge add-on into Blender 5.3.
# Usage:
#   ./install_addon.sh           # copy (default, safe)
#   ./install_addon.sh --symlink # symlink for live development

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="${SCRIPT_DIR}/sundsvall_pixrenderer_bridge.py"
DEST_DIR="${HOME}/.config/blender/5.3/scripts/addons"
DEST="${DEST_DIR}/sundsvall_pixrenderer_bridge.py"

MODE="copy"
if [[ "${1:-}" == "--symlink" ]]; then
  MODE="symlink"
elif [[ "${1:-}" == "--copy" || -z "${1:-}" ]]; then
  MODE="copy"
else
  echo "Usage: $0 [--copy|--symlink]" >&2
  exit 1
fi

if [[ ! -f "${SRC}" ]]; then
  echo "ERROR: Add-on source not found: ${SRC}" >&2
  exit 1
fi

mkdir -p "${DEST_DIR}"
rm -f "${DEST}"

if [[ "${MODE}" == "symlink" ]]; then
  ln -s "${SRC}" "${DEST}"
  echo "Symlinked ${DEST} -> ${SRC}"
else
  cp "${SRC}" "${DEST}"
  echo "Copied ${SRC} -> ${DEST}"
fi

echo ""
echo "Next step: Open Blender 5.3.1 -> Edit -> Preferences -> Add-ons"
echo "Search for 'Sundsvall Studio' and enable it."
