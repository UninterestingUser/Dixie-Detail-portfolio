#!/usr/bin/env bash
# Tests tools/vapid-keys.sh with a fake clipboard: the private key goes only
# to the clipboard and is cleared after Enter, the printed public key is the
# private key's own, and the private key is never in the output. Needs openssl.
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fail() { echo "test-vapid-keys: FAIL: $*" >&2; exit 1; }

cat >"$work/clipboard" <<'EOF'
#!/usr/bin/env bash
case $1 in
	copy) cat >"$CLIP_FILE" ;;
	clear) : >"$CLIP_FILE"; echo cleared >"$CLIP_FILE.log" ;;
esac
EOF
chmod +x "$work/clipboard"

export VAPID_CLIPBOARD="$work/clipboard" CLIP_FILE="$work/clip"
# The fake clipboard keeps the key for this check; the real one is cleared.
echo | "$repo/tools/vapid-keys.sh" >"$work/out" 2>&1 || { cat "$work/out"; fail "the script failed"; }
[[ -f $work/clip.log ]] || fail "the clipboard wasn't cleared after Enter"

# Run it again, keeping the copied key this time, to check the pair.
cat >"$work/clipboard" <<'EOF'
#!/usr/bin/env bash
[[ $1 == copy ]] && cat >"$CLIP_FILE"
exit 0
EOF
echo | "$repo/tools/vapid-keys.sh" >"$work/out" 2>&1 || { cat "$work/out"; fail "the script failed"; }
private=$(cat "$work/clip")
public=$(grep -oE '^VAPID_PUBLIC_KEY=.*' "$work/out" | cut -d= -f2)
[[ ${#private} -eq 43 ]] || fail "the private key isn't 43 characters"
[[ ${#public} -eq 87 && $public == B* ]] || fail "the public key isn't 87 characters starting with B"
grep -qF -- "$private" "$work/out" && fail "the private key was printed"

# The public key the private key gives, from a DER key built around it.
b64url_decode() { local s; s=$(tr -- '-_' '+/'); while (( ${#s} % 4 )); do s+="="; done; printf '%s' "$s" | base64 -d; }
derived=$( { printf '\x30\x31\x02\x01\x01\x04\x20'; printf '%s' "$private" | b64url_decode; printf '\xa0\x0a\x06\x08\x2a\x86\x48\xce\x3d\x03\x01\x07'; } \
	| openssl ec -inform DER -pubout -outform DER 2>/dev/null | tail -c 65 | base64 -w0 | tr '+/' '-_' | tr -d '=')
[[ $derived == "$public" ]] || fail "the printed public key isn't the private key's"

# Without a clipboard it stops before making anything.
if env -u WAYLAND_DISPLAY -u DISPLAY -u VAPID_CLIPBOARD "$repo/tools/vapid-keys.sh" </dev/null >"$work/out" 2>&1; then
	fail "it ran without a clipboard"
fi
grep -q "VAPID_PUBLIC_KEY=" "$work/out" && fail "it printed a key without a clipboard"
echo "test-vapid-keys: ok"
