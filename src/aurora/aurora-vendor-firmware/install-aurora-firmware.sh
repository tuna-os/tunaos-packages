#!/bin/sh
# SPDX-License-Identifier: MIT

type getarg > /dev/null 2>&1 || . /lib/dracut-lib.sh

info ":: Aurora: Installing vendor firmware to root filesystem..."
if [ ! -d /sysroot/lib/firmware/vendor ]; then
    warn ":: Aurora: Vendor firmware directory missing on the root filesystem!"
    return 1
fi
if ! mount -t tmpfs -o mode=0755 vendorfw /sysroot/lib/firmware/vendor; then
    warn ":: Aurora: Cannot mount vendor firmware tmpfs; leaving the root filesystem untouched."
    return 1
fi
cp -a /vendorfw/* /vendorfw/.vendorfw.manifest /sysroot/lib/firmware/vendor
