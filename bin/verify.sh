#!/bin/bash
# verify.sh <file> — magic-byte sniff + size check for pilot proofs
f="$1"
[ -f "$f" ] || { echo "MISSING: $f"; exit 1; }
sz=$(stat -f%z "$f")
[ "$sz" -lt 1024 ] && { echo "TOO_SMALL($sz): $f"; exit 1; }
# binary sniffing
hdr=$(xxd -p -l 8 "$f" 2>/dev/null)
case "$hdr" in
  674c5446*) fmt="glTF (GLB container)";;
  efbbbf*)   fmt="text(utf8-bom)";;
  504b0304*) fmt="zip (blend inside? glb? stl?)";;
  789c*|1f8b*) fmt="gzip";;
  25504446*) fmt="pdf";;
  3c3f786d*|3c746974*|3c646f63*|3c21444f*|3c68746d*|3c48544d*) fmt="xml/html";;
  7b22*|5b7b*|5b0a*|7b0a*) fmt="json";;
  00000100*|00000014*|00000018*) fmt="mp4/qt";;
  fffd*) fmt="mp2t";;
  89504e47*) fmt="png";;
  ffd8*) fmt="jpeg";;
  49492a00*|4d4d2a00*) fmt="tiff";;
  495343*) fmt="blend(?)";;
  41430330*) fmt="abc(alembic)";;
  78617273*) fmt="xar";;
  75737461*) fmt="ustar(tar)";;
  6d6f7669*) fmt="mov";;
  425a68*) fmt="bzip2";;
  664c6143000*) fmt="flac";;
  4344303031*) fmt="iso(?)";;
  4f676753*) fmt="ogg";;
  664c6143*) fmt="flac";;
  52494646*) fmt="riff(wav/avi)";;
  464f524d*) fmt="iff";;
  5a57*) fmt="zstd";;
  *) fmt="unknown/ascii";;
esac
echo "OK ($sz bytes, $hdr, $fmt): $f"
[ "$sz" -ge 1024 ] && exit 0 || exit 1
