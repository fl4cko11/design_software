#!/bin/sh
set -eu
install -d -m 0700 /root/.ssh
install -m 0600 /keys/deploy.pub /root/.ssh/authorized_keys
mkdir -p /run/sshd
ssh-keygen -A
if [ -x /etc/init.d/supervisor ]; then
    /etc/init.d/supervisor start
fi
exec /usr/sbin/sshd -D -e -o PasswordAuthentication=no -o PermitRootLogin=prohibit-password
