#!/bin/bash
# Recursively unpack nested archives in place, up to N levels, so that
# verify_sources.py can see the real mesh payloads.
set -u
root="${1:-.}"; max="${2:-4}"
for lvl in $(seq 1 "$max"); do
  found=0
  while IFS= read -r -d '' a; do
    d="$(dirname "$a")/$(basename "${a%.*}").unpacked"
    [ -d "$d" ] && continue
    mkdir -p "$d" || continue
    case "${a,,}" in
      *.zip) unzip -qq -o "$a" -d "$d" >/dev/null 2>&1 ;;
      *.rar|*.7z) bsdtar -xf "$a" -C "$d" >/dev/null 2>&1 ;;
      *) rm -rf "$d"; continue ;;
    esac
    [ -n "$(ls -A "$d" 2>/dev/null)" ] || { rm -rf "$d"; continue; }
    found=1
  done < <(find "$root" -type f \( -iname '*.zip' -o -iname '*.rar' -o -iname '*.7z' \) -print0)
  [ "$found" -eq 0 ] && break
done
