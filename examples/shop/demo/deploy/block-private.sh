#!/bin/sh
# Keeps the tunnel's container away from private addresses: the other machines in your tailnet,
# which it could reach by way of this computer, those in the network around it, and the cloud's
# own service with details of the computer. If this fails, the tunnel doesn't start.
#
# Podman has an option for such routes, but the version in Ubuntu 24.04 ignores it silently.
set -eu
pid=$(podman inspect --format '{{.State.Pid}}' backroom-demo-tunnel)
for range in 100.64.0.0/10 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16; do
  podman unshare nsenter --target "$pid" --net ip route replace unreachable "$range"
done
