#!/bin/sh
# Regenerates the hashed password file from env vars on every start, copies the ACL next to it with
# private permissions (Mosquitto refuses world-readable auth files in future versions), then runs the broker.
set -eu
: "${MQTT_BACKEND_USER:?}" "${MQTT_BACKEND_PASSWORD:?}" "${MQTT_DEVICE_USER:?}" "${MQTT_DEVICE_PASSWORD:?}"
umask 077
PW=/mosquitto/data/passwd
ACL=/mosquitto/data/acl
rm -f "$PW"
touch "$PW"
mosquitto_passwd -b "$PW" "$MQTT_BACKEND_USER" "$MQTT_BACKEND_PASSWORD"
mosquitto_passwd -b "$PW" "$MQTT_DEVICE_USER" "$MQTT_DEVICE_PASSWORD"
cp /mosquitto/config/acl "$ACL"
chown mosquitto:mosquitto "$PW" "$ACL"
chmod 0700 "$PW" "$ACL"
exec mosquitto -c /mosquitto/config/mosquitto.conf
