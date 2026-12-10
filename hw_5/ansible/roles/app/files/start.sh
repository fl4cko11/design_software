#!/bin/sh
set -eu
set -a
. /etc/hw5/app.env
set +a
exec /usr/bin/java -Xms16m -Xmx96m -XX:ActiveProcessorCount=1 -jar /opt/hw5/current/app.jar
