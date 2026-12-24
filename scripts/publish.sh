#!/bin/sh
# Ask the server to publish a commit that is already on main. The key can do nothing else. Needs DEPLOY_KEY.
set -eu
umask 077
keys=$(mktemp -d)
trap 'rm -rf "$keys"' EXIT
printf '%s\n' "$DEPLOY_KEY" > "$keys/key"
echo '91.99.21.194 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIL4XeP9IIl7tTZeSS5HDdygY+Wg60+oWmt93oXis+B6L' > "$keys/known_hosts"
ssh -i "$keys/key" -o IdentitiesOnly=yes -o UserKnownHostsFile="$keys/known_hosts" root@91.99.21.194 "$1"
