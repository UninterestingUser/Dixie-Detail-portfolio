#!/usr/bin/env bash
# Make the push notifications' VAPID key pair (decision 0140). Run it once,
# on the workstation, from a desktop session:
#
#   tools/vapid-keys.sh
#
# It puts the private key on the clipboard, to paste into Bitwarden as the
# secret VAPID_PRIVATE_KEY (project "Dixie Detail"), and prints only the
# public key, for VAPID_PUBLIC_KEY in the production host's .env. The private
# key is never printed and never written to disk: it lives in this script's
# memory and the clipboard, which the script clears when you press Enter.
#
# Both are base64url without padding: the private key is the 32-octet P-256
# scalar, the public key the 65-octet uncompressed point, as the app reads
# them (app/notifications/webpush.py). A new pair signs every device out of
# notifications: each turns them on again. See
# docs/guides/installing-the-control-app.md.
#
# Needs openssl and wl-copy (sudo dnf install wl-clipboard), or xclip under
# X11. VAPID_CLIPBOARD names another clipboard command, run as
# "$VAPID_CLIPBOARD copy" (the key on its input) and "$VAPID_CLIPBOARD clear"
# (tools/test-vapid-keys.sh uses it).
set -euo pipefail

die() { echo "vapid-keys: $*" >&2; exit 1; }
command -v openssl >/dev/null || die "install openssl: sudo dnf install openssl"

if [[ -n ${VAPID_CLIPBOARD:-} ]]; then
	copy() { "$VAPID_CLIPBOARD" copy; }
	clear_clipboard() { "$VAPID_CLIPBOARD" clear; }
elif [[ -n ${WAYLAND_DISPLAY:-} ]] && command -v wl-copy >/dev/null; then
	copy() { wl-copy; }
	clear_clipboard() { wl-copy --clear; }
elif [[ -n ${DISPLAY:-} ]] && command -v xclip >/dev/null; then
	copy() { xclip -selection clipboard; }
	clear_clipboard() { printf '' | xclip -selection clipboard; }
else
	die "no clipboard: run it in a desktop session, with wl-copy (sudo dnf install wl-clipboard)"
fi

b64url() { base64 -w0 | tr '+/' '-_' | tr -d '='; }

# The key in PEM, in a variable only. SEC1's DER form of a P-256 key starts
# with these 7 octets, then the 32-octet private scalar.
pem=$(openssl ecparam -name prime256v1 -genkey -noout)
prefix=$(printf '%s\n' "$pem" | openssl ec -outform DER 2>/dev/null | head -c 7 | od -An -tx1 | tr -d ' \n')
[[ $prefix == 30770201010420 ]] || die "openssl wrote an unexpected key form"
private=$(printf '%s\n' "$pem" | openssl ec -outform DER 2>/dev/null | head -c 39 | tail -c 32 | b64url)
public=$(printf '%s\n' "$pem" | openssl ec -pubout -outform DER 2>/dev/null | tail -c 65 | b64url)
unset pem
[[ ${#private} -eq 43 && ${#public} -eq 87 && $public == B* ]] || die "the keys came out the wrong length"

printf '%s' "$private" | copy || die "couldn't copy the private key to the clipboard"
unset private

cat <<EOF
The private key is on the clipboard. In Bitwarden Secrets Manager, project
"Dixie Detail", create the secret VAPID_PRIVATE_KEY and paste it as the value.

The public key, for VAPID_PUBLIC_KEY in the production host's .env (not secret):

VAPID_PUBLIC_KEY=$public

EOF
read -rp "Press Enter once the secret is saved, to clear the clipboard. " _ || true
clear_clipboard
echo "Clipboard cleared. Then deploy (ops/deploy.sh), which restarts the stack with both."
