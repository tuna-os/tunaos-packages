# SPDX-License-Identifier: MIT
# Copyright The Asahi Linux Contributors
# Adapted from asahi-scripts functions.sh at 800400dcf961.
# Read a valid UUID from a single /chosen device-tree property file, stopping
# at the first NUL byte and stripping surrounding whitespace only.
aurora_read_dt_uuid_file() (
    set +o pipefail
    LC_ALL=C
    local prop=$1 val
    [[ -f $prop && -r $prop ]] || return 1
    val=$(tr '\n\0' '\r\n' < "$prop" 2>/dev/null | head -n 1)
    val=${val#"${val%%[![:space:]]*}"}
    val=${val%"${val##*[![:space:]]}"}
    case $val in
        [0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]-[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]-[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]-[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]-[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F])
            ;;
        *)
            return 1
            ;;
    esac
    printf '%s\n' "$val"
)

mount_sys_esp() {
    local mountpoint=$1 esp_uuid='' bootmnt property

    mkdir -p "$mountpoint"
    while mountpoint -q "$mountpoint"; do
        umount "$mountpoint"
    done

    # LEGACY-ASAHI(2027-02-28): aura before the rename writes only asahi,efi-system-partition.
    for property in /proc/device-tree/chosen/{aurora,asahi},efi-system-partition; do
        if esp_uuid=$(aurora_read_dt_uuid_file "$property"); then
            break
        fi
    done
    if [[ ! -e /boot/efi/.builder && ! -e /boot/.builder && -n $esp_uuid ]]; then
        mount "PARTUUID=$esp_uuid" "$mountpoint"
        return
    fi

    for bootmnt in /boot/efi /boot; do
        if [[ -d $bootmnt/aurora || -d $bootmnt/m1n1 ]]; then
            mount --bind "$bootmnt" "$mountpoint"
            return
        fi
    done
    echo 'update-aura: cannot locate the system EFI partition' >&2
    return 1
}
