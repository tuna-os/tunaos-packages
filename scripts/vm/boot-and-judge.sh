#!/usr/bin/env bash
# Boot a cloud image in a VM, install a payload, reboot, and judge the boot.
#
# The harness behind .github/workflows/vm-boot-and-judge.yml. It knows nothing
# about the desktop under test: PROVISION and JUDGE are scripts that run as
# root in the guest, and the exit status of JUDGE is the verdict. The guest's
# journal is always collected into EVIDENCE_DIR, also after a failure.
#
# The guest gets a virtio GPU with virgl, drawn by the host's llvmpipe into
# Xvfb, because a compositor on real KMS may refuse a software EGL device (niri
# does). The guest reaches the host's loopback, and so scripts/ghcr-repo-shim.sh,
# at 10.0.2.2.
#
# Environment: IMAGE (qcow2, not modified), PROVISION, JUDGE, EVIDENCE_DIR.
# Every variable named GATE_* is passed to both guest scripts.
set -euo pipefail

image=${IMAGE:?IMAGE is required}
provision=${PROVISION:?PROVISION is required}
judge=${JUDGE:?JUDGE is required}
evidence=${EVIDENCE_DIR:?EVIDENCE_DIR is required}
boot_timeout=${VM_BOOT_TIMEOUT:-300}
ssh_port=${VM_SSH_PORT:-2222}
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$evidence"
work=$(mktemp -d)
qemu_pid='' xvfb_pid=''

key="$work/id"
ssh_options=(-i "$key" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null
    -o LogLevel=ERROR -o IdentitiesOnly=yes -o ConnectTimeout=10
    -o ServerAliveInterval=15 -o ServerAliveCountMax=8)
guest() { ssh "${ssh_options[@]}" -p "$ssh_port" root@127.0.0.1 "$@"; }

cleanup() {
    status=$?
    trap - EXIT
    if [ -n "$qemu_pid" ]; then
        # The journal is most useful when something above failed.
        timeout 120 ssh "${ssh_options[@]}" -p "$ssh_port" root@127.0.0.1 \
            journalctl --no-pager -o short-precise > "$evidence/journal.txt" 2> "$evidence/journal.stderr" \
            || echo 'could not read the journal over ssh; see serial.log' >&2
        kill "$qemu_pid" 2> /dev/null || true
        wait "$qemu_pid" 2> /dev/null || true
    fi
    [ -z "$xvfb_pid" ] || kill "$xvfb_pid" 2> /dev/null || true
    rm -rf -- "$work"
    exit "$status"
}
trap cleanup EXIT

fail() {
    echo "boot-and-judge: $1" >&2
    echo '--- last serial console lines ---' >&2
    tail -n 40 "$evidence/serial.log" >&2 || true
    exit 1
}

# Wait for a boot other than $1, so that a reboot is not judged too early.
wait_for_boot() {
    local previous=$1 deadline=$((SECONDS + boot_timeout)) boot
    while [ "$SECONDS" -lt "$deadline" ]; do
        kill -0 "$qemu_pid" 2> /dev/null || fail 'the VM exited'
        boot=$(guest cat /proc/sys/kernel/random/boot_id 2> /dev/null) || boot=''
        if [ -n "$boot" ] && [ "$boot" != "$previous" ]; then
            boot_id=$boot
            return 0
        fi
        sleep 3
    done
    fail "no ssh login within ${boot_timeout}s"
}

run_in_guest() {
    local script=$1 name environment=() variable
    name=$(basename "$script")
    for variable in "${!GATE_@}"; do
        environment+=("$(printf '%s=%q' "$variable" "${!variable}")")
    done
    guest env "${environment[@]}" bash "/root/gate/$name"
}

ssh-keygen -q -t ed25519 -N '' -f "$key"
mkdir "$work/seed"
printf 'instance-id: gate\nlocal-hostname: gate\n' > "$work/seed/meta-data"
printf '#cloud-config\ndisable_root: false\nssh_authorized_keys:\n  - %s\n' \
    "$(cat "$key.pub")" > "$work/seed/user-data"
xorriso -as mkisofs -quiet -volid cidata -joliet -rock -output "$work/seed.iso" "$work/seed"
qemu-img create -q -f qcow2 -F qcow2 -b "$(realpath "$image")" "$work/disk.qcow2" 16G

exec 3> "$work/display"
Xvfb -displayfd 3 -screen 0 1280x800x24 -nolisten tcp > "$evidence/xvfb.log" 2>&1 &
xvfb_pid=$!
exec 3>&-
for _ in $(seq 1 30); do
    [ ! -s "$work/display" ] || break
    sleep 1
done
[ -s "$work/display" ] || { echo 'boot-and-judge: Xvfb did not start' >&2; exit 1; }

# TCG is the fallback only so that the gate can run, slowly, without KVM.
DISPLAY=":$(cat "$work/display")" LIBGL_ALWAYS_SOFTWARE=1 SDL_VIDEODRIVER=x11 \
    qemu-system-x86_64 -name gate -machine q35 -accel kvm -accel tcg \
    -cpu max -smp "${VM_CPUS:-2}" -m "${VM_MEMORY:-4096}" \
    -drive "file=$work/disk.qcow2,if=virtio,cache=unsafe" \
    -drive "file=$work/seed.iso,if=virtio,format=raw,readonly=on" \
    -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$ssh_port-:22" \
    -device virtio-rng-pci -device virtio-keyboard-pci -device virtio-tablet-pci \
    -vga none -device virtio-vga-gl -display sdl,gl=on \
    -serial "file:$evidence/serial.log" -monitor none \
    > "$evidence/qemu.log" 2>&1 &
qemu_pid=$!

wait_for_boot ''
echo "boot-and-judge: the VM is up; installing the payload with $(basename "$provision")"
guest mkdir -p /root/gate
tar -C "$here" -cf - . | guest tar -C /root/gate -xf -
guest 'cat > /root/gate/repo-key.asc' < "$here/../../public.gpg"
run_in_guest "$provision" 2>&1 | tee "$evidence/provision.log"

echo 'boot-and-judge: rebooting into the payload'
guest systemctl reboot || true
wait_for_boot "$boot_id"

status=0
run_in_guest "$judge" 2>&1 | tee "$evidence/judge.log" || status=$?
[ "$status" -eq 0 ] || fail "$(basename "$judge") failed with status $status"
echo 'boot-and-judge: passed'
