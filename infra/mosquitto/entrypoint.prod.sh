#!/bin/sh
# Production entrypoint. Differs from entrypoint.sh in two ways:
#  1. Separate password/ACL files per listener (see mosquitto.prod.conf): the backend user only on the
#     internal 1883 listener, the device user only on the public 8883 listener.
#  2. TLS certificate handling. Caddy obtains/renews the Let's Encrypt certificate for $DOMAIN into its data
#     volume (mounted read-only at /caddy-data). Its files are private to Caddy, so we copy them to
#     /mosquitto/data/certs owned by mosquitto, and re-copy + SIGHUP the broker whenever the certificate or
#     key changes (checked every CERT_CHECK_S, default 6 h). A new pair is only installed after a throw-away
#     broker instance loaded it successfully (the image has no openssl, and a mismatching key makes
#     mosquitto refuse to start the listener).
set -eu
: "${DOMAIN:?}" "${MQTT_BACKEND_USER:?}" "${MQTT_BACKEND_PASSWORD:?}" "${MQTT_DEVICE_USER:?}" "${MQTT_DEVICE_PASSWORD:?}"
umask 077
DATA=/mosquitto/data
CERTS=$DATA/certs
# Caddy is pinned to Let's Encrypt in infra/caddy/Caddyfile, so this directory name is stable.
SRC=/caddy-data/caddy/certificates/acme-v02.api.letsencrypt.org-directory/$DOMAIN

rm -f "$DATA/passwd" "$DATA/acl"   # leftovers of the single-listener layout
: > "$DATA/passwd.backend"
: > "$DATA/passwd.device"
mosquitto_passwd -b "$DATA/passwd.backend" "$MQTT_BACKEND_USER" "$MQTT_BACKEND_PASSWORD"
mosquitto_passwd -b "$DATA/passwd.device" "$MQTT_DEVICE_USER" "$MQTT_DEVICE_PASSWORD"
# acl: "pattern" lines (device rules) go to the device listener, everything else (backend user) to the other.
grep '^pattern' /mosquitto/config/acl > "$DATA/acl.device"
grep -v '^pattern' /mosquitto/config/acl > "$DATA/acl.backend"
mkdir -p "$CERTS"
chown mosquitto:mosquitto "$CERTS" "$DATA"/passwd.* "$DATA"/acl.*
chmod 0700 "$CERTS"
chmod 0700 "$DATA"/passwd.* "$DATA"/acl.*

cert_sum() { cat "$SRC/$DOMAIN.crt" "$SRC/$DOMAIN.key" 2>/dev/null | md5sum | cut -d' ' -f1; }

# Copies crt+key to a staging dir, proves a broker can load the pair, then moves both into place.
install_certs() {
  stage=$CERTS/stage
  rm -rf "$stage"
  mkdir -p "$stage"
  cp "$SRC/$DOMAIN.crt" "$stage/fullchain.pem"
  cp "$SRC/$DOMAIN.key" "$stage/privkey.pem"
  chown -R mosquitto:mosquitto "$stage"
  chmod 0700 "$stage"
  chmod 0600 "$stage"/*.pem
  cat > "$stage/test.conf" <<CONF
listener 18883 127.0.0.1
allow_anonymous false
password_file $DATA/passwd.device
certfile $stage/fullchain.pem
keyfile $stage/privkey.pem
CONF
  mosquitto -c "$stage/test.conf" >"$stage/test.log" 2>&1 &
  tpid=$!
  sleep 2
  if ! kill -0 "$tpid" 2>/dev/null; then
    echo "certificate/key pair rejected by mosquitto, keeping the current files:" >&2
    cat "$stage/test.log" >&2
    rm -rf "$stage"
    return 1
  fi
  kill "$tpid" 2>/dev/null || true
  wait "$tpid" 2>/dev/null || true
  mv -f "$stage/fullchain.pem" "$CERTS/fullchain.pem"
  mv -f "$stage/privkey.pem" "$CERTS/privkey.pem"
  rm -rf "$stage"
  chown mosquitto:mosquitto "$CERTS" "$CERTS"/*.pem
  chmod 0700 "$CERTS"
  chmod 0600 "$CERTS"/*.pem
}

# Caddy gets the certificate on its first start; wait for it (up to ~5 min, then the restart policy retries).
i=0
while [ ! -s "$SRC/$DOMAIN.crt" ] || [ ! -s "$SRC/$DOMAIN.key" ]; do
  i=$((i + 1))
  if [ "$i" -gt 60 ]; then
    echo "certificate for $DOMAIN not found in Caddy storage" >&2
    exit 1
  fi
  echo "waiting for Caddy to obtain the certificate for $DOMAIN ..."
  sleep 5
done
last=$(cert_sum)
install_certs || exit 1

mosquitto -c /mosquitto/config/mosquitto.conf &
MPID=$!
trap 'kill -TERM "$MPID" 2>/dev/null' TERM INT

(
  while sleep "${CERT_CHECK_S:-21600}"; do
    now=$(cert_sum)
    if [ -n "$now" ] && [ "$now" != "$last" ]; then
      sleep 10   # let Caddy finish writing both files
      now=$(cert_sum)
      echo "certificate or key changed, validating and reloading broker"
      # remember the hash even when rejected, so a bad pair is retried only when the files change again
      if install_certs; then
        kill -HUP "$MPID" && echo "broker reloaded"
      fi
      last=$now
    fi
  done
) &

wait "$MPID" || true
wait "$MPID" 2>/dev/null || true
