#!/bin/bash
set -euxo pipefail
zstd -d --sparse base.vma.zst -o base.vma
vma verify base.vma
vma extract base.vma extracted
ls -la extracted
disk=$(find extracted -maxdepth 1 -name "*.raw" -type f)
test "$(echo "$disk" | wc -l)" = 1
test -f "$disk"
qemu-system-x86_64 -machine accel=tcg -m 1024 -smp 2 -drive "file=$disk,format=raw,if=virtio" -netdev user,id=net0 -device virtio-net-pci,netdev=net0 -device virtio-serial-pci -chardev socket,path=/tmp/gateway-agent.sock,server=on,wait=off,id=agent0 -device virtserialport,chardev=agent0,name=org.qemu.guest_agent.0 -display none -serial file:boot.log -daemonize -pidfile /tmp/gateway-qemu.pid
python3 gateway/verify-vm.py
kill "$(cat /tmp/gateway-qemu.pid)"
for i in $(seq 1 20); do test ! -e /proc/$(cat /tmp/gateway-qemu.pid) && break; sleep 1; done
virt-customize -a "$disk" --run-command "rm -f /usr/local/bin/.idc-gateway* /tmp/idc-upgrade* /var/lib/caddy/.local/share/caddy/idc-upgrade-proof; passwd -l root; systemctl enable caddy qemu-guest-agent"
virt-sysprep -a "$disk" --operations machine-id,ssh-hostkeys,logfiles,tmp-files,bash-history
config=extracted/qemu-server.conf
test -f "$config"
grep -q "#qmdump#map:scsi0:drive-scsi0:" "$config" || echo "#qmdump#map:scsi0:drive-scsi0:local-lvm:raw:" >> "$config"
vma create -c "$config" gateway.vma "drive-scsi0=$disk"
vma verify gateway.vma
zstd -T0 -10 gateway.vma -o idc-web-gateway-0.2.0.vma.zst
sha256sum idc-web-gateway-0.2.0.vma.zst idc-gateway > SHA256SUMS
