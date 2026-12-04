#!/usr/bin/env bash
# Instala o actualiza el Cloud SQL Auth Proxy del PBX (docs/despliegue.md, paso 8.4):
# el binario, con versión y hash fijos en este archivo, y la unidad invoke-sqlproxy.
# Para cambiar de versión se edita VERSION y SHA256 en un PR (el hash es el de las
# notas de la versión en github.com/GoogleCloudPlatform/cloud-sql-proxy/releases).
set -euo pipefail
VERSION=2.28.0
SHA256=c01a2dc25c5ec6441fb05fe2d23e51e5290b3c06cc56f5e9c749806f335bd82e
URL="https://storage.googleapis.com/cloud-sql-connectors/cloud-sql-proxy/v${VERSION}/cloud-sql-proxy.linux.amd64"
aqui="$(cd "$(dirname "$0")" && pwd)"

[[ $EUID -eq 0 ]] || { echo "Correr con sudo" >&2; exit 1; }
grep -Eq '^DB_INSTANCIA=[^:]+:[^:]+:[^:]+$' /etc/invoke/pbx.conf || {
  echo "Falta DB_INSTANCIA=proyecto:región:instancia en /etc/invoke/pbx.conf (docs/despliegue.md, paso 8.1)" >&2
  exit 1
}

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
curl -fsSL -o "$tmp" "$URL"
echo "$SHA256  $tmp" | sha256sum -c --quiet - || { echo "El hash del proxy descargado no coincide: no se instala" >&2; exit 1; }
install -m 0755 "$tmp" /usr/local/bin/cloud-sql-proxy
install -m 0644 "$aqui/invoke-sqlproxy.service" /etc/systemd/system/invoke-sqlproxy.service
systemctl daemon-reload
systemctl enable invoke-sqlproxy

if systemctl is-active --quiet invoke-sqlproxy; then
  # Reiniciar el proxy reinicia también el PBX (Requires=): no se hace solo.
  echo "Proxy v${VERSION} instalado. Entra en uso con: sudo systemctl restart invoke-sqlproxy"
  echo "(reinicia también el PBX y corta las llamadas en curso: fuera del horario de campo)"
else
  systemctl start invoke-sqlproxy
  echo "Proxy v${VERSION} instalado y escuchando en 127.0.0.1:5432"
fi
