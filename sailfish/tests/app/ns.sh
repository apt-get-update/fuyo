#!/bin/sh
# ns.sh CERTS COMMAND...: COMMAND on a machine of its own, made by run.py for each test class (user,
# network, mount and process namespaces; no root): the network is loopback alone, so nothing leaves
# the PC; names come from the test's DNS (net.py) and the certificates trusted are the test's own;
# neither the system's D-Bus nor its mDNS can be reached. All of it ends with COMMAND.
set -e
if [ "$1" != inside ]; then
    exec unshare --user --map-current-user --keep-caps --net --mount --pid --fork --kill-child --mount-proc \
        "$0" inside "$@"
fi
shift
certs=$1
shift
ip link set lo up
echo 0 > /proc/sys/net/ipv4/ip_unprivileged_port_start # 53, 80 and 443, in this namespace alone
for f in resolv.conf nsswitch.conf hosts; do mount --bind "$certs/$f" "/etc/$f"; done
mount --bind "$certs/trusted" /etc/ssl/certs
for d in /run/dbus /run/avahi-daemon /run/nscd; do [ ! -d "$d" ] || mount -t tmpfs none "$d"; done
exec setpriv --ambient-caps=-all --inh-caps=-all "$@"
