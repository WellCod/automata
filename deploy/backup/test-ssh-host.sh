#!/bin/sh
# Usa somente um servidor local descartável com chaves fictícias.
set -eu
umask 077
root=$(mktemp -d)
server=
trap 'if [ -n "$server" ]; then kill "$server"; wait "$server" || true; fi; rm -f "$root"/*; rmdir "$root"' EXIT
mkdir -p /run/sshd
ssh-keygen -q -t ed25519 -N '' -f "$root/host"
ssh-keygen -q -t ed25519 -N '' -f "$root/other"
cat >"$root/config" <<EOF
Port 22459
ListenAddress 127.0.0.1
HostKey $root/host
PidFile $root/sshd.pid
PasswordAuthentication no
KbdInteractiveAuthentication no
LogLevel QUIET
EOF
/usr/sbin/sshd -D -e -f "$root/config" &
server=$!
for _ in 1 2 3 4 5; do
  if ssh-keyscan -T 1 -p 22459 -t ed25519 127.0.0.1 >"$root/reachable" 2>/dev/null; then
    break
  fi
  sleep 1
done
test -s "$root/reachable"
for name in host other; do
  printf '[127.0.0.1]:22459 %s\n' "$(cat "$root/$name.pub")" >"$root/known_hosts"
  if LC_ALL=C ssh -F /dev/null -p 22459 -o BatchMode=yes -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile="$root/known_hosts" -o GlobalKnownHostsFile=/dev/null \
    -o IdentityAgent=none -o ConnectTimeout=2 -- teste@127.0.0.1 true >"$root/result" 2>&1; then
    exit 1
  fi
  if [ "$name" = host ]; then
    grep -q 'Permission denied' "$root/result"
  else
    grep -q 'Host key verification failed' "$root/result"
  fi
done
echo "A chave esperada passou pela verificação; a outra chave foi recusada."
