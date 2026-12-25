#!/usr/bin/env bash
# Guest side: install a deb desktop from a tideforge repository and set up
# greetd so that the next boot logs a test user in.
#
# GATE_REPO              flat apt repository, for example
#                        http://10.0.2.2:8735/tideforge/debian-sid/
# GATE_PACKAGES          packages that must come from GATE_REPO
# GATE_ARCHIVE_PACKAGES  packages that must come from the distribution
# GATE_SESSION           name of the /usr/share/wayland-sessions entry
set -euo pipefail

repo=${GATE_REPO:?GATE_REPO is required}
session=${GATE_SESSION:?GATE_SESSION is required}
read -r -a packages <<< "${GATE_PACKAGES:?GATE_PACKAGES is required}"
read -r -a archive_packages <<< "${GATE_ARCHIVE_PACKAGES:?GATE_ARCHIVE_PACKAGES is required}"
gate=/root/gate

# cloud-init still writes the apt sources when ssh comes up. Status 2 is
# "done, with recoverable errors".
cloud-init status --wait > /dev/null || [ $? -eq 2 ]

install -Dm0644 "$gate/repo-key.asc" /etc/apt/keyrings/tunaos.asc
echo "deb [signed-by=/etc/apt/keyrings/tunaos.asc] ${repo%/} ./" > /etc/apt/sources.list.d/tideforge.list
host=${repo#*://}
host=${host%%[:/]*}
printf 'Package: *\nPin: origin "%s"\nPin-Priority: 1001\n' "$host" > /etc/apt/preferences.d/tideforge.pref

export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::Retries=3 -o APT::Update::Error-Mode=any update
# A logind session with a user bus needs the last two; a desktop image has them.
apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
    "${packages[@]}" "${archive_packages[@]}" libpam-systemd dbus-user-session

# Whether the installed version of a package is one the repository serves.
from_repo() {
    apt-cache madison "$1" | awk -F ' *[|] *' -v version="$(dpkg-query -W -f='${Version}' "$1")" \
        -v repo="${repo%/}" '$2 == version && index($3, repo) == 1 { found = 1 } END { exit !found }'
}
for package in "${packages[@]}"; do
    from_repo "$package" || { echo "$package did not come from $repo" >&2; exit 1; }
done
for package in "${archive_packages[@]}"; do
    ! from_repo "$package" || { echo "$package came from $repo, not the distribution" >&2; exit 1; }
done
dpkg-query -W "${packages[@]}" "${archive_packages[@]}"

[ -f "/usr/share/wayland-sessions/$session.desktop" ] || { echo "no session entry: $session" >&2; exit 1; }
password=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
useradd --create-home --shell /bin/bash gate
echo "gate:$password" | chpasswd

# Debian names the greeter user _greetd.
greeter=''
for name in _greetd greetd greeter; do
    if getent passwd "$name" > /dev/null; then greeter=$name; break; fi
done
[ -n "$greeter" ] || { echo 'greetd has no greeter user' >&2; exit 1; }
install -Dm0755 "$gate/greetd-login.py" /usr/local/libexec/greetd-login
printf 'gate\n%s\n%s\n' "$password" "$session" > /etc/greetd/gate-login
chown "root:$(id -gn "$greeter")" /etc/greetd/gate-login
chmod 0640 /etc/greetd/gate-login
cat > /etc/greetd/config.toml << TOML
[terminal]
vt = 7

[default_session]
command = "/usr/local/libexec/greetd-login /etc/greetd/gate-login"
user = "$greeter"
TOML
systemctl enable greetd.service
systemctl set-default graphical.target
