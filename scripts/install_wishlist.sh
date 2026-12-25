#!/bin/bash
# Bring bilyk.me/wishlist to life on the server. Run it there as root; running it again is safe.
#   bash install_wishlist.sh            install or repair
#   bash install_wishlist.sh password   a new password, which signs everybody out
#   bash install_wishlist.sh remove     back to the static page; the wishes stay in /var/lib/bilyk-wishlist
# Apache's own configuration is not touched, except for switching on mod_proxy if it is off.
set -euo pipefail

NAME=bilyk-wishlist
CODE=/opt/$NAME
STATE=/var/lib/$NAME
OLD_LIST=https://mywishlist.online/w/bad9un/daniels-wishlist
stop() { echo "✗ $*" >&2; exit 1; }
step() { echo "· $*"; }
tool() { runuser -u "$NAME" -- env WISHLIST_STATE="$STATE" python3 "$CODE/scripts/wish_server.py" "$@"; }

[ "$(id -u)" = 0 ] || stop "This has to run as root."
command -v systemctl >/dev/null || stop "There is no systemd here."

if [ "${1:-}" = remove ]; then
    systemctl disable --now $NAME.path $NAME.service
    rm -f /etc/systemd/system/$NAME.{service,path} /etc/systemd/system/$NAME-update.service
    systemctl daemon-reload
    echo "✓ The static page is back. The wishes are still in $STATE."
    exit 0
fi
if [ "${1:-}" = password ]; then
    tool password </dev/tty
    echo "✓ The new password works from now on."
    exit 0
fi

# Everything is checked before anything is changed.
command -v apache2ctl >/dev/null || stop "Apache is not installed here, or runs in a container. Nothing has been changed."
config=$(apache2ctl -t -D DUMP_VHOSTS 2>/dev/null | grep -E '\bbilyk\.me\b' | grep -oE '\(/[^:)]+' | tr -d '(' | sort -u || true)
[ -n "$config" ] || stop "Apache knows no site called bilyk.me. Nothing has been changed."
site=
for file in $config; do
    while read -r root; do
        if [ -f "$root/wishlist/version.txt" ]; then site=$root; fi
    done < <(sed -nE 's/^[[:space:]]*DocumentRoot[[:space:]]+"?([^"]+[^"[:space:]])"?[[:space:]]*$/\1/Ip' "$file")
done
[ -n "$site" ] || stop "None of the folders in $config has wishlist/version.txt. Is the last version of the site deployed? Nothing has been changed."
if ! systemctl is-active --quiet $NAME && python3 -c 'import socket, sys; sys.exit(socket.socket().connect_ex(("127.0.0.1", 8127)))'; then
    stop "Something else is using port 8127. Nothing has been changed."
fi
step "The site is in $site"

command -v git >/dev/null && python3 -c 'from PIL import features; assert features.check("webp")' 2>/dev/null || {
    step "Installing git and Pillow"
    apt-get update -qq && apt-get install -y -qq --no-install-recommends git python3-pil >/dev/null
}
id $NAME >/dev/null 2>&1 || useradd --system --home-dir $STATE --shell /usr/sbin/nologin $NAME
install -d -o $NAME -g $NAME -m 700 $STATE

runuser -u $NAME -- test -r "$site/wishlist/edit.html" || stop "The service may not read $site. Apache has not been touched."

step "Getting the code"
if [ -d $CODE/.git ]; then
    git -C $CODE fetch --quiet --depth 1 origin "${BRANCH:-main}"
    git -C $CODE reset --quiet --hard FETCH_HEAD
else
    git clone --quiet --depth 1 --branch "${BRANCH:-main}" https://github.com/danielbilyk/bilyk.me $CODE
fi

cat > /etc/systemd/system/$NAME.service <<UNIT
[Unit]
Description=bilyk.me/wishlist
After=network-online.target
Wants=network-online.target

[Service]
User=$NAME
ExecStart=/usr/bin/python3 $CODE/scripts/wish_server.py
Environment=WISHLIST_STATE=$STATE WISHLIST_SITE=$site WISHLIST_READY=/run/$NAME/ready PYTHONDONTWRITEBYTECODE=1
# While /run/$NAME/ready exists, Apache sends people here. systemd removes it together with the service.
RuntimeDirectory=$NAME
Restart=always
RestartSec=2
MemoryMax=500M
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$STATE
ProtectHome=read-only
PrivateTmp=yes
PrivateDevices=yes
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX

[Install]
WantedBy=multi-user.target
UNIT

# Each deploy rewrites version.txt; that is the moment to take the new code too.
cat > /etc/systemd/system/$NAME.path <<UNIT
[Unit]
Description=Notice a new version of bilyk.me

[Path]
PathChanged=$site/wishlist/version.txt
Unit=$NAME-update.service

[Install]
WantedBy=multi-user.target
UNIT
cat > /etc/systemd/system/$NAME-update.service <<UNIT
[Unit]
Description=Take the new version of bilyk.me/wishlist

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'git -C $CODE fetch --quiet --depth 1 origin main && git -C $CODE reset --quiet --hard FETCH_HEAD && systemctl restart $NAME'
UNIT

[ -f $STATE/password.json ] || tool password </dev/tty
[ -f $STATE/adopted.json ] || tool adopt "$OLD_LIST" || step "Its reservations have not moved. Run this again later to try once more."

if ! apache2ctl -M 2>/dev/null | grep -q proxy_http_module; then
    step "Switching on mod_proxy"
    a2enmod -q proxy proxy_http
    apache2ctl configtest 2>/dev/null || { a2dismod -q proxy_http proxy; stop "Apache does not accept mod_proxy; switched it off again."; }
fi
systemctl reload apache2

systemctl daemon-reload
systemctl enable --quiet $NAME.service $NAME.path
systemctl restart $NAME.service $NAME.path
for _ in 1 2 3 4 5 6 7 8 9 10; do
    if curl -fsS http://127.0.0.1:8127/wishlist/health >/dev/null 2>&1; then alive=1; break; fi
    sleep 1
done
[ -n "${alive:-}" ] || { journalctl -u $NAME -n 15 --no-pager; systemctl stop $NAME; stop "The service did not start, see above. The static page is still there."; }
if curl -fsS -m 10 https://bilyk.me/wishlist/health 2>/dev/null | grep -q '"alive"'; then
    echo "✓ Done: https://bilyk.me/wishlist/add"
else
    echo "✓ The service runs, but https://bilyk.me/wishlist does not reach it yet. The static page is still there."
fi
