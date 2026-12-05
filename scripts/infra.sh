#!/usr/bin/env bash
# Apaga y prende la infraestructura de INVOKE 2 entre pruebas: docs/despliegue.md, «Apagar entre pruebas».
#
#   source ~/invoke-despliegue.env
#   bash scripts/infra.sh estado    # qué está prendido
#   bash scripts/infra.sh apagar    # deja de cobrar CPU y memoria
#   bash scripts/infra.sh prender   # vuelve a dejar todo listo para el campo
#
# Apagado: Cloud Run sin instancias mínimas, las VM `pbx` y `turn` detenidas y Cloud SQL detenido.
# No se borra nada: los discos, la base, las IP fijas, las grabaciones y el conector de VPC quedan
# (y se siguen cobrando: unos 45 USD por mes). Functions y Hosting no tienen costo fijo y no se tocan.
#
# El orden importa:
# - Al apagar, primero `pacer` (deja de encolar llamadas) y al final `ari`, que así alcanza a
#   consumir lo que quedó en invoke.comando_telefonia. Un comando pendiente no vence: si `ari` se
#   apagara con uno en la cola, lo discaría al prender, horas después.
# - Al prender, primero la base (Asterisk y los servicios la necesitan), después las VM y al
#   final Cloud Run.
# - Nunca se apaga con llamadas en curso por el trunk: el script lo pregunta al PBX y se niega.
set -euo pipefail

falla() { echo "ERROR: $*" >&2; exit 1; }
paso() { echo; echo "── $*"; }

accion="${1:-}"
case "$accion" in
  apagar | prender | estado) ;;
  *) falla "uso: bash scripts/infra.sh apagar|prender|estado" ;;
esac

: "${PROYECTO:?falta PROYECTO: corré source ~/invoke-despliegue.env (paso 0.4)}"
: "${REGION:?falta REGION: corré source ~/invoke-despliegue.env (paso 0.4)}"
: "${ZONA:?falta ZONA: corré source ~/invoke-despliegue.env (paso 0.4)}"
case "$PROYECTO" in
  *[!a-z0-9-]*) falla "PROYECTO='$PROYECTO' no es un id de proyecto de Google Cloud" ;;
esac
activo="$(gcloud config get-value project 2>/dev/null || true)"
[ "$activo" = "$PROYECTO" ] \
  || falla "gcloud apunta a '${activo:-ninguno}' y PROYECTO es '$PROYECTO'. Corregilo con: gcloud config set project $PROYECTO"

# Sin arreglos asociativos ni nada que no tenga el bash 3.2 de macOS.
SQL=invoke
VMS=(pbx turn)
MINIMO_PRENDIDO=1  # instancias mínimas de ari, pacer y sala cuando está prendido (paso 11.2)

estado_sql() { gcloud sql instances describe "$SQL" --format='value(settings.activationPolicy,state)'; }
estado_vm() { gcloud compute instances describe "$1" --zone="$ZONA" --format='value(status)'; }
minimo_run() {
  local n
  n="$(gcloud run services describe "$1" --region="$REGION" --format='yaml(spec.template.metadata.annotations)' \
        | sed -n "s|.*autoscaling.knative.dev/minScale: *'*\([0-9]*\).*|\1|p")"
  echo "${n:-0}"
}

mostrar_estado() {
  echo "Proyecto: $PROYECTO"
  printf '  %-8s %s\n' "base" "$(estado_sql)"
  for vm in "${VMS[@]}"; do printf '  %-8s %s\n' "$vm" "$(estado_vm "$vm")"; done
  for s in pacer sala ari; do printf '  %-8s instancias mínimas: %s\n' "$s" "$(minimo_run "$s")"; done
}

minimo() {
  echo "$1 → instancias mínimas $2"
  gcloud run services update "$1" --region="$REGION" --min-instances="$2" --quiet
}

llamadas_en_curso() {
  # Canales del trunk: las llamadas reales hacia afuera. Las patas de los puestos no cuentan.
  local canales
  canales="$(gcloud compute ssh pbx --zone="$ZONA" --tunnel-through-iap --quiet \
               --command='sudo docker exec invoke-pbx asterisk -rx "core show channels concise"')" \
    || falla "no pude preguntarle al PBX si hay llamadas en curso (gcloud compute ssh pbx). No apago a ciegas"
  printf '%s\n' "$canales" | grep -c '^PJSIP/trunk-' || true
}

confirmar() {
  echo
  echo "$1 en: $PROYECTO"
  if [ -t 0 ]; then
    read -r -p "¿Seguro? [s/N] " respuesta
    case "$respuesta" in s | S | si | sí | Si | Sí) ;; *) falla "cancelado" ;; esac
  fi
}

case "$accion" in
  estado)
    mostrar_estado
    ;;

  apagar)
    if [ "$(estado_vm pbx)" = RUNNING ]; then
      paso "Llamadas en curso por el trunk"
      n="$(llamadas_en_curso)"
      [ "$n" = 0 ] || falla "hay $n llamada(s) por el trunk. Esperá a que terminen; apagar ahora las corta sin registrar el cierre"
      echo "ninguna"
    fi
    confirmar "Apagar INVOKE 2 (Cloud Run, pbx, turn y Cloud SQL)"

    paso "Cloud Run: pacer y sala"
    minimo pacer 0
    minimo sala 0
    echo "esperando 20 segundos a que ari consuma los comandos que dejó pacer"
    sleep 20
    paso "Cloud Run: ari"
    minimo ari 0

    paso "VM pbx y turn"
    gcloud compute instances stop "${VMS[@]}" --zone="$ZONA" --quiet

    paso "Cloud SQL (tarda unos minutos)"
    gcloud sql instances patch "$SQL" --activation-policy=NEVER --quiet

    paso "Estado"
    mostrar_estado
    echo
    echo "Apagado. Cloud Run cierra sus últimas instancias solo en unos 15 minutos. Para volver: bash scripts/infra.sh prender"
    ;;

  prender)
    confirmar "Prender INVOKE 2"

    paso "Cloud SQL (tarda unos minutos)"
    gcloud sql instances patch "$SQL" --activation-policy=ALWAYS --quiet

    paso "VM pbx y turn"
    gcloud compute instances start "${VMS[@]}" --zone="$ZONA" --quiet

    paso "Cloud Run: ari, sala y pacer"
    for s in ari sala pacer; do minimo "$s" "$MINIMO_PRENDIDO"; done

    paso "Estado"
    mostrar_estado
    echo
    echo "Prendido. Asterisk tarda uno o dos minutos en arrancar; ari se conecta solo cuando está."
    echo "Comprobá: gcloud run services logs read ari --region=$REGION --limit=20  (tiene que decir «conectado a ARI»)"
    ;;
esac
