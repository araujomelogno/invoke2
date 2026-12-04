#!/usr/bin/env bash
# Arma el archivo de entorno del PBX: valores no secretos de /etc/invoke/pbx.conf y
# secretos de Secret Manager. Lo llama invoke-pbx.service antes de cada arranque.
# El destino está en /run (tmpfs): los secretos no quedan en el disco de la VM.
set -euo pipefail
# En las imágenes de Ubuntu de GCE, gcloud es un snap (/snap/bin), y systemd no lo
# tiene en el PATH con el que corre ExecStartPre.
export PATH="$PATH:/snap/bin:/usr/lib/google-cloud-sdk/bin"
command -v gcloud >/dev/null || { echo "No se encuentra gcloud (docs/despliegue.md, paso 6)" >&2; exit 1; }
destino="$1"
umask 077
# Raíz de los archivos del host. Vacía en la VM; los tests la apuntan a un directorio temporal.
raiz="${INVOKE_RAIZ:-}"

# Valores no secretos (IPs, host del trunk, instancia de la base). Ver docs/despliegue.md, paso 8.
# shellcheck source=/dev/null
source "$raiz/etc/invoke/pbx.conf"

# Sin el certificado no arranca (el navegador exige WSS válido). El mensaje de
# disculpas lo controla el contenedor: en el laboratorio puede faltar.
for f in /etc/invoke/keys/pbx.crt /etc/invoke/keys/pbx.key; do
  [[ -f "$raiz$f" ]] || { echo "Falta $f (docs/despliegue.md, paso 8)" >&2; exit 1; }
done
mkdir -p "$raiz/etc/invoke/sonidos" "$raiz/var/lib/invoke/grabaciones"

# Los secretos se leen a variables antes de escribir: un `$(…)` dentro de un echo
# esconde la falla de gcloud (set -e no la ve) y dejaría la clave vacía.
secreto() {
  local valor
  valor=$(gcloud secrets versions access latest --secret="$1") \
    || { echo "No se pudo leer el secreto $1 de Secret Manager (docs/despliegue.md, pasos 3 y 5.2)" >&2; return 1; }
  [[ -n "$valor" ]] || { echo "El secreto $1 está vacío (docs/despliegue.md, paso 3)" >&2; return 1; }
  printf '%s' "$valor"
}
trunk_clave=$(secreto TRUNK_CLAVE)
ari_clave=$(secreto ARI_CLAVE)
db_clave_asterisk=$(secreto DB_CLAVE_ASTERISK)

{
  echo "PBX_IP_PUBLICA=${PBX_IP_PUBLICA}"
  echo "PBX_IP_PRIVADA=${PBX_IP_PRIVADA}"
  echo "TRUNK_HOST=${TRUNK_HOST}"
  echo "TRUNK_IP=${TRUNK_IP}"
  echo "TRUNK_DOMINIO=${TRUNK_DOMINIO}"
  echo "TRUNK_USUARIO=${TRUNK_USUARIO}"
  # Asterisk no habla TLS con la base: res_config_pgsql no completa el handshake dentro
  # del proceso de Asterisk (DI-38). Se conecta en claro al Cloud SQL Auth Proxy de esta
  # misma VM (invoke-sqlproxy.service), que pone el TLS hacia Cloud SQL. El tramo en claro
  # no sale de la máquina. Solo el PBX usa el proxy: el resto llega a la IP privada.
  echo "DB_PUERTO=5432"
  echo "PGSSLMODE=disable"
  echo "DB_NOMBRE=${DB_NOMBRE:-invoke}"
  echo "TRUNK_CLAVE=${trunk_clave}"
  echo "ARI_CLAVE=${ari_clave}"
  echo "DB_CLAVE_ASTERISK=${db_clave_asterisk}"
  # Con if y no con `&&`: una lista `&&` falsa como última orden hace que el script
  # entero salga con 1, y systemd toma el ExecStartPre como falla.
  if [[ "${INVOKE_PBX_LABORATORIO:-0}" == "1" ]]; then
    echo "INVOKE_PBX_LABORATORIO=1"
  fi
} > "$destino"
