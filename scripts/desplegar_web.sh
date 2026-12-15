#!/usr/bin/env bash
# Despliega la API (Cloud Functions) y la web (Hosting) de INVOKE 2: docs/despliegue.md, paso 12.3.
#
#   source ~/invoke-despliegue.env
#   bash scripts/desplegar_web.sh            # las dos
#   bash scripts/desplegar_web.sh functions  # solo la API
#   bash scripts/desplegar_web.sh hosting    # solo la web
#
# Es un script y no un bloque para pegar porque un bloque pegado en una terminal no se corta
# cuando falla una línea: sigue con la siguiente. En el despliegue real, python3.12 faltaba,
# las dos primeras líneas fallaron, $PROYECTO estaba vacío y `firebase deploy` eligió solo
# otro proyecto de la organización (C5 de la segunda tanda). Acá todo se verifica antes de
# escribir nada, y ningún `firebase` corre sin `--project`.
set -euo pipefail

falla() { echo "ERROR: $*" >&2; exit 1; }

que="${1:-todo}"
case "$que" in
  todo | functions | hosting) ;;
  *) falla "uso: bash scripts/desplegar_web.sh [functions|hosting]" ;;
esac

[ -f firebase.json ] && [ -d web ] && [ -d functions ] \
  || falla "corré el script desde la raíz del repositorio"

# ── Verificaciones: si falta algo, se corta acá, sin haber tocado nada ──
: "${PROYECTO:?falta PROYECTO: corré source ~/invoke-despliegue.env (paso 0.4)}"
case "$PROYECTO" in
  *[!a-z0-9-]*) falla "PROYECTO='$PROYECTO' no es un id de proyecto de Google Cloud" ;;
esac

activo="$(gcloud config get-value project 2>/dev/null || true)"
[ "$activo" = "$PROYECTO" ] \
  || falla "gcloud apunta a '${activo:-ninguno}' y PROYECTO es '$PROYECTO'. Corregilo con: gcloud config set project $PROYECTO"

command -v firebase >/dev/null || falla "falta la Firebase CLI (paso 0.2)"

if [ "$que" != hosting ]; then
  command -v python3.12 >/dev/null \
    || falla "falta python3.12 (paso 0.2). python3 no sirve: en macOS es una versión vieja y el pip install falla sin decir por qué"
  [ -f "functions/.env.$PROYECTO" ] || falla "falta functions/.env.$PROYECTO (paso 12.2)"
  ! grep -q '^INVOKE_AUTH_DEV=' "functions/.env.$PROYECTO" \
    || falla "functions/.env.$PROYECTO define INVOKE_AUTH_DEV: nunca en un despliegue, deja entrar sin contraseña"
fi

if [ "$que" != functions ]; then
  config=web/js/config.js
  [ -f "$config" ] || falla "falta $config: copiá web/js/config.ejemplo.js y completalo (paso 12.1)"
  ! grep -Eq "TU_API_KEY|TU_PROYECTO|TU_APP_ID|'API_KEY'|'APP_ID'|'PROYECTO'" "$config" \
    || falla "$config conserva valores de ejemplo: completalo con los del paso 10.2 (paso 12.1)"
  grep -Eq "projectId: *['\"]$PROYECTO['\"]" "$config" \
    || falla "el projectId de $config no es '$PROYECTO': es la configuración de otro entorno"
  grep -Eq "salaWs: *['\"]wss://" "$config" \
    || falla "salaWs de $config no es una URL wss:// (paso 12.1)"
fi

# Cada secreto que declara functions/main.py tiene que existir en Secret Manager. Si falta, firebase
# pregunta su valor en medio del despliegue y lo crea con lo que se escriba (C34 a C53: ANTHROPIC_API_KEY).
if [ "$que" != hosting ] && [ -f functions/main.py ]; then
  declarados="$(grep -o '^SECRETOS = \[[^]]*\]' functions/main.py || true)"
  for s in $(grep -o '"[A-Z_][A-Z0-9_]*"' <<< "$declarados" || true); do
    s="${s//\"/}"
    gcloud secrets describe "$s" --project "$PROYECTO" >/dev/null 2>&1 \
      || falla "falta el secreto $s en Secret Manager (paso 3 de docs/despliegue.md)"
  done
fi

# ── Destino, en una línea propia ──
echo
echo "Desplegando a: $PROYECTO"
echo
if [ -t 0 ]; then
  read -r -p "¿Es ese el proyecto? [s/N] " respuesta
  case "$respuesta" in s | S | si | sí | Si | Sí) ;; *) falla "cancelado" ;; esac
fi

echo '{"projects":{"default":"'"$PROYECTO"'"}}' > .firebaserc

if [ "$que" != hosting ]; then
  python3.12 -m venv functions/venv
  functions/venv/bin/pip install -q -r functions/requirements.txt
  # El predeploy de firebase.json copia invoke/ y schemas/ dentro de functions/.
  firebase deploy --only functions:invoke --project "$PROYECTO"
fi
if [ "$que" != functions ]; then
  firebase deploy --only hosting --project "$PROYECTO"
fi

echo
echo "Listo: https://$PROYECTO.web.app"
