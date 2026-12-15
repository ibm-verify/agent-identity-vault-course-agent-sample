#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
cd runtime/certs
if [[ -f ca.pem ]]; then
  for f in ca.key tx.pem tx.key rx.pem rx.key jwtsigner.pem jwtsigner.key; do test -s "$f" || { echo "Partial certificate set: $f missing; restore it or use a fresh runtime before starting."; exit 1; }; done
  openssl verify -CAfile ca.pem tx.pem rx.pem
  echo 'Reusing existing lab TLS and signing keys.'; exit 0
fi
openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.pem -days 365 -sha256 -subj '/CN=IAI Vault Sync Lab CA' -addext 'basicConstraints=critical,CA:TRUE' -addext 'keyUsage=critical,keyCertSign,cRLSign'
for role in tx rx; do
  if [[ "$role" == tx ]]; then name=antenna-transmitter; else name=antenna-receiver; fi
  openssl req -new -newkey rsa:2048 -nodes -keyout "$role.key" -out "$role.csr" -subj "/CN=$name"
  printf 'basicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=DNS:%s,DNS:localhost,IP:127.0.0.1\n' "$name" > "$role.ext"
  openssl x509 -req -in "$role.csr" -CA ca.pem -CAkey ca.key -CAcreateserial -out "$role.pem" -days 365 -sha256 -extfile "$role.ext"
done
openssl req -x509 -newkey rsa:2048 -nodes -keyout jwtsigner.key -out jwtsigner.pem -days 365 -sha256 -subj '/CN=IAI Vault Sync SET signer'
openssl verify -CAfile ca.pem tx.pem rx.pem
chmod 600 *.key
