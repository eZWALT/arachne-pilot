#!/bin/bash
# dl.sh <name> <url> [referer] — download via CDP browser fetch (auto-accepts, no user prompt)
# cookies/auth come from the live browser tab; file lands in ~/Downloads
NAME="$1"; URL="$2"; REF="${3:-}"
JS="(async function(){
  const r = await fetch('$URL', {credentials:'include'"$([ -n "$REF" ] && echo ", headers:{'Referer':'$REF'}")"'});
  const b = await r.blob();
  const buf = await b.arrayBuffer();
  const arr = new Uint8Array(buf);
  let bin = ''; const CH = 32768;
  for (let i = 0; i < arr.length; i += CH) bin += String.fromCharCode.apply(null, arr.subarray(i, i+CH));
  const meta = {name: '$NAME', mimeType: b.type || 'application/octet-stream'};
  const f = new File([bin], meta.name, {type: meta.mimeType});
  const u = URL.createObjectURL(f);
  const a = document.createElement('a'); a.href = u; a.download = '$NAME';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(u), 60000);
  return 'dl started: $NAME ' + arr.length + ' bytes fetched, status ' + r.status;
})()"
echo "$JS" > /tmp/dl_js.txt
echo "run this JS via browser_cdp Runtime.evaluate with awaitPromise"
