# INVOKE 2 — Pasar del tronco de Twilio al de Antel sobre el SBC de Isbel

Actualizado Dec 23, 2026 · @Equipos

Guía paso a paso para mover la salida telefónica de INVOKE 2 desde el tronco SIP de Twilio a un tronco de Antel hospedado en un SBC de Isbel en Uruguay. Escrita contra el repositorio en `main` (migración `0027`).

## Qué cambia y qué no

La buena noticia: **esto es configuración, no código**. El tronco nunca estuvo escrito a mano en ningún archivo del repositorio. `infra/asterisk/pjsip.conf` es una plantilla con variables, y la cadena que se disca por cada tipo de número vive en la base y se edita desde administración.

### Lo que se toca

| Dónde | Qué |
| --- | --- |
| `/etc/invoke/pbx.conf` en la VM `pbx` | `TRUNK_HOST`, `TRUNK_IP`, `TRUNK_DOMINIO`, `TRUNK_USUARIO` |
| Secret Manager | Una versión nueva del secreto `TRUNK_CLAVE` |
| Regla de firewall de GCP | Hoy deja entrar UDP 5060 solo desde la IP de Twilio; pasa a la del SBC de Isbel |
| `invoke.tipo_numero.plantilla` | La cadena de discado por tipo, desde **Administración → Telefonía**. Sin desplegar nada |
| Posiblemente `pjsip.conf` | Solo si el SBC autentica por IP en vez de por usuario y clave, o si exige registro |

### Lo que no se toca

- **Ninguna migración.** El esquema no cambia.
- **Ningún servicio de Cloud Run.** `ari`, `sala`, `pacer` y `descargas` quedan igual: ninguno le habla al proveedor.
- **El código de la aplicación.** `services/ari` recibe la cadena ya armada por la base y la pasa a Asterisk; no sabe quién es el proveedor.
- **Los puestos.** Los encuestadores siguen conectados por WSS al mismo PBX; de su lado no cambia nada.
- **Los códecs.** Ya está en G.711 (`alaw`, `ulaw`), que es lo que un SBC en Uruguay va a querer. No hay transcodificación que agregar.

### Las tres cosas que importan de verdad

Todo lo demás de esta guía es mecánica. Lo que decide si la migración sale bien o mal es:

1. **El formato de número.** Twilio exige E.164 con `+`, y por eso las plantillas de hoy dicen `PJSIP/+598{numero}@trunk`. Un SBC conectado a Antel casi seguro quiere formato nacional, sin `+598`. Si se cambia el tronco y no las plantillas, **todas las llamadas fallan**.
2. **Cómo autentica el SBC.** Twilio usa usuario y clave (digest). Un SBC de operador en Uruguay autentica muy habitualmente **por IP**, sin credenciales. Son dos configuraciones distintas de `pjsip.conf`.
3. **El identificador de llamante.** Con Twilio salía cualquier cosa. Antel va a exigir que el `From` lleve un número que les pertenezca, y ese número es el que va a ver el respondente en su celular. Eso no es un detalle técnico: cambia la tasa de contacto.

## Parte 0 — Lo que contestó Isbel

Esta parte era una lista de preguntas. **Isbel respondió el 22 de diciembre y la parte técnica quedó cerrada.** Lo que sigue son los valores con los que se configura.

### Las respuestas

| Tema | Respuesta |
| --- | --- |
| IP del SBC | `200.125.27.241`, UDP 5060. También hay TCP 5060 y TLS 5061, pero se sigue con UDP |
| Origen de la señalización | La misma IP |
| Origen de los medios | La misma IP, puertos UDP 6000 a 13999 |
| OPTIONS | El SBC responde los nuestros **y manda los suyos**: Asterisk tiene que contestarlos |
| Autenticación | **Por IP de origen.** Sin usuario, sin contraseña y sin REGISTER |
| Host de `From`, `To` y Request-URI | Puede ser la IP del SBC |
| Formato del destino | **Nacional, como se marca**: `099123456` para celulares, 8 dígitos para fijos |
| Número habilitado para el `From` | **`20999316`**, en formato nacional |
| Quién valida el `From` | ANTEL. El SBC no modifica `From` ni PAI: los pasa tal cual |
| Códecs | El SBC no transcodifica: G.711 alaw de punta a punta |
| DTMF | RFC 2833, pasa tal cual |
| Códigos SIP | Los genera ANTEL y el SBC los pasa sin cambios |
| Canales simultáneos | **30** |
| Facturación | Por minuto, más barato que Twilio |

### Los valores de configuración

| Variable | Valor | Dónde |
| --- | --- | --- |
| `TRUNK_HOST` | `200.125.27.241` | `/etc/invoke/pbx.conf` en la VM |
| `TRUNK_IP` | `200.125.27.241` | `/etc/invoke/pbx.conf` en la VM |
| `TRUNK_DOMINIO` | `200.125.27.241` | `/etc/invoke/pbx.conf` en la VM |
| `INVOKE_CALLER_ID` | `20999316` | Variable de entorno del servicio `ari` en Cloud Run |
| `TRUNK_USUARIO` y `TRUNK_CLAVE` | **Dejan de usarse** | El tronco autentica por IP |

Cuidado con el penúltimo: el identificador de llamante **no vive en Asterisk**, sino en `INVOKE_CALLER_ID`, que lee `ari` y manda en cada originación. Cambiarlo es actualizar el servicio de Cloud Run, no `pjsip.conf`.

### Las llamadas al exterior

Isbel confirmó: **`00` + código de país + número**, como desde cualquier teléfono de Uruguay.

Eso se traduce en un cambio de una línea, pero aplicado a muchas filas. C64 sembró en la `0033` unos doscientos tipos internacionales, uno por país, y todos con la plantilla **`PJSIP/+{numero}@trunk`** — el formato E.164 con `+` que pide Twilio.

El `{numero}` de esos tipos **ya es código de país más número, sin el `+`**: el patrón de Venezuela, por ejemplo, es `^58[0-9]{10}$`. Así que con Antel la plantilla pasa a:

**`PJSIP/00{numero}@trunk`**, para los doscientos tipos internacionales a la vez.

**Y hay un resguardo que ya viene puesto:** C64 sembró esos tipos con `pacer = false`. El discador automático no marca al exterior ni puede hacerlo; solo el encuestador, a mano. Eso limita bastante la exposición, que con autenticación por IP no es un detalle menor.

De todos modos, con doscientos destinos internacionales habilitados y la puerta abierta por IP, **la regla de firewall del paso B7 deja de ser opcional**. Un tronco que disca a cualquier parte del mundo y acepta señalización de cualquier origen es exactamente la combinación que buscan los que revenden minutos ajenos.

Isbel dijo «en principio», así que esto se prueba con una llamada real a un número del exterior antes de darlo por bueno.

La ventana y el número de prueba se coordinan con Isbel en el momento.

## Lo que cambia de riesgo al autenticar por IP

Con Twilio la puerta era un usuario y una contraseña. Con Antel la única puerta es **de dónde viene el tráfico**. Eso simplifica la configuración y mueve tres cosas que conviene resolver antes de migrar, no después.

### 1. La IP pública de la PBX tiene que ser estática

Si la IP de la VM `pbx` cambia, el tronco deja de funcionar **entero y sin aviso**: Antel va a ver tráfico de una IP que no conoce y lo va a descartar. En Compute Engine una IP efímera se pierde al apagar la máquina, y acá hay apagado programado.

Para verificarlo, en la **Mac**:

```bash
source ~/invoke-despliegue.env
gcloud compute instances describe pbx --zone=southamerica-east1-a --project=$PROYECTO \
  --format='value(networkInterfaces[0].accessConfigs[0].natIP)'
gcloud compute addresses list --project=$PROYECTO \
  --format='table(name,address,status,region.basename(),users.basename())'
```

**Comprobá:** la IP del primer comando aparece en la lista del segundo. Si no aparece, es efímera y hay que reservarla, conservando la misma dirección:

```bash
gcloud compute addresses create pbx-sip --addresses=LA_IP_ACTUAL \
  --region=southamerica-east1 --project=$PROYECTO
```

Pasar la IP actual en `--addresses` promueve la efímera a estática sin cambiarla: no hay corte y no hay que avisarle nada a Isbel.

**El apagado programado no la afecta.** Google considera una IP estática como en uso mientras esté asociada a una instancia, esté prendida o apagada. Cuesta **US$ 0,005 por hora**, unos **US$ 3,65 al mes**; hoy, con efímera, se paga solo mientras la VM corre. La diferencia es **menos de dos dólares por mes**. Lo que sí cuesta el doble, US$ 0,01 por hora, es una IP reservada y no asignada a nada: si algún día se destruye la VM, hay que liberar la reserva.

### 2. El firewall se puede cerrar, y conviene

Con Twilio había que aceptar señalización de muchos orígenes posibles. Antel es **una sola IP**, para señalización y para medios. Así que una vez cortado Twilio, la regla de 5060 pasa a aceptar solo `200.125.27.241` y se descarta todo lo demás.

No es cosmético: hoy la PBX recibe escaneo de internet contra sus puertos SIP. Cerrarlo a una dirección lo termina.

### 3. El techo de 30 canales

El tronco tiene **30 canales simultáneos**. El pacer apunta a `agentes_disponibles × N`, y el N máximo por omisión es 3,0. O sea:

**30 ÷ 3,0 = 10 encuestadores.** A partir de ahí, en predictivo y con el N arriba, el pacer puede pedir más llamadas de las que el tronco aguanta.

Para el piloto, con menos gente, no molesta. Pero **el pacer no tiene hoy ningún tope de llamadas en curso**: nada le impide pedir 36 con 12 encuestadores. Cuando pase, Antel va a rechazar por falta de circuitos y esos rechazos van a entrar al diccionario como si fueran resultados de la llamada.

La solución barata para el piloto es **bajar `n_maximo` a 2,0** en los estudios, que con 15 encuestadores deja justo en 30. Un tope real de llamadas en curso por estudio es un pedido aparte, chico, y conviene tenerlo antes de crecer.

## Parte A — Probar sin tocar producción

No se corta a ciegas. Antes del corte hay que haber escuchado una llamada real salir por Antel.

### A1. Abrir el firewall al SBC

La regla de hoy deja entrar UDP 5060 solo desde Twilio. Se **agrega** una regla para Isbel, sin sacar la de Twilio: así los dos troncos conviven.

```bash
source ~/invoke-despliegue.env
SBC_IP=<la IP que dio Isbel>
gcloud compute firewall-rules create invoke-sip-isbel \
  --network=invoke --direction=INGRESS --priority=1000 \
  --source-ranges=$SBC_IP --allow=udp:5060 --target-tags=pbx
gcloud compute firewall-rules list --filter='name~invoke-sip' --format='table(name,sourceRanges.list(),allowed[].map().firewall_rule().list())'
```

**Comprobá:** aparecen las dos reglas, la de Twilio y la nueva.

Si los medios vienen de otro rango, agregá también la regla de UDP para RTP con los puertos que indique Isbel.

### A2. Un endpoint de prueba, en paralelo

Este es el truco que hace segura la migración: Asterisk puede tener **dos troncos a la vez**. Se agrega un endpoint `antel` sin tocar el `trunk` existente.

En la VM `pbx`, con el PBX andando:

```bash
sudo docker exec -it invoke-pbx asterisk -rx "pjsip show endpoints"
```

Para la prueba, el bloque nuevo va **a mano** dentro del contenedor, no en el repositorio: es temporal y se pierde al recrear el contenedor, que es exactamente lo que se quiere.

```bash
sudo docker exec -i invoke-pbx tee -a /etc/asterisk/pjsip.conf >/dev/null <<'EOF'

[antel]
type=endpoint
transport=transport-udp
context=invoke-entrante
disallow=all
allow=alaw,ulaw
aors=antel
direct_media=no
rtp_symmetric=yes
force_rport=yes
from_domain=SBC_DOMINIO
; Si autentica por usuario y clave, descomentar y completar:
;outbound_auth=antel-auth

[antel]
type=aor
contact=sip:SBC_HOST
qualify_frequency=30

[antel-identify]
type=identify
endpoint=antel
match=SBC_IP

;[antel-auth]
;type=auth
;auth_type=userpass
;username=USUARIO
;password=CLAVE
EOF
sudo docker exec -it invoke-pbx asterisk -rx "pjsip reload"
sudo docker exec -it invoke-pbx asterisk -rx "pjsip show aor antel"
```

**Comprobá:** el `aor` aparece y, a los 30 segundos, el contacto figura **Avail**. Si queda `Unavail`, el SBC no responde al `OPTIONS`: revisá IP, puerto y firewall antes de seguir.

### A3. La primera llamada

Con el rastreo SIP prendido, para ver exactamente qué contesta el SBC:

```bash
sudo docker exec -it invoke-pbx asterisk -rx "pjsip set logger on"
sudo docker exec -it invoke-pbx asterisk -rx \
  "channel originate PJSIP/099XXXXXX@antel application Playback invoke-disculpas"
sudo docker logs --tail=200 -f invoke-pbx
```

Probá con **tu propio celular** y, en este orden, los formatos que haga falta hasta que uno complete:

| Formato a probar | Cadena |
| --- | --- |
| Nacional | `PJSIP/099XXXXXX@antel` |
| Con código de país | `PJSIP/598099XXXXXX@antel` |
| E.164 | `PJSIP/+59899XXXXXX@antel` |

**Anotá cuál funcionó**: ese es el que va a las plantillas de la Parte C.

Qué mirar en la respuesta:

- **200 OK y suena el teléfono:** listo, ese es el formato.
- **404 o 484:** el formato no es el que espera. Probá el siguiente.
- **403:** autenticación o IP no reconocida. Volvé a Parte 0.
- **407 y después nada:** pide credenciales y no las tiene. Completá el bloque `antel-auth`.
- **Suena pero no hay audio:** es RTP. Firewall de medios, o `external_media_address` mal.

Apagá el rastreo cuando termines: `pjsip set logger off`.

### A4. Probar con un puesto real

Antes del corte, una llamada completa con audio en los dos sentidos: un encuestador conectado al puesto, llamando a un celular conocido, por el tronco nuevo. Es la única prueba que cubre el camino entero — WSS, puente, RTP hacia el SBC — y la única que detecta audio en un solo sentido.

## Parte B — El corte

**Cuándo:** fuera del horario de sala, con cero llamadas en curso. El PBX se reinicia y corta cualquier llamada activa.

**Cuánto tarda:** unos 10 minutos, de los cuales el PBX está abajo menos de uno.

### B1. Sin llamadas en curso

```bash
sudo docker exec invoke-pbx asterisk -rx "core show channels concise" | grep -c '^PJSIP/trunk-' || true
```

**Comprobá:** imprime `0`. Si no, esperá a que terminen: reiniciar ahora las corta sin registrar el cierre.

### B2. Guardar lo que hay

```bash
sudo cp /etc/invoke/pbx.conf ~/pbx.conf.twilio
grep '^TRUNK_' ~/pbx.conf.twilio
```

**Comprobá:** se ven los cuatro valores de Twilio. Ese archivo es la vuelta atrás.

### B3. La clave nueva en Secret Manager

Solo si el SBC autentica por usuario y clave. Se agrega una **versión nueva** del secreto; la de Twilio queda como versión anterior y se puede volver a ella.

```bash
printf '%s' 'LA_CLAVE_DEL_SBC' | gcloud secrets versions add TRUNK_CLAVE --data-file=-
gcloud secrets versions list TRUNK_CLAVE --limit=3 --format='table(name,state,createTime)'
```

**Comprobá:** la versión nueva figura `ENABLED` y es la de número más alto. El PBX lee `latest`, así que toma esa en el próximo arranque.

No pegues la clave en un comando que quede en el historial: usá un archivo con `umask 077` y borralo, o `gcloud secrets versions add TRUNK_CLAVE --data-file=archivo`.

### B4. Cambiar el tronco

```bash
sudo sed -i \
  -e 's|^TRUNK_HOST=.*|TRUNK_HOST=SBC_HOST|' \
  -e 's|^TRUNK_IP=.*|TRUNK_IP=SBC_IP|' \
  -e 's|^TRUNK_DOMINIO=.*|TRUNK_DOMINIO=SBC_DOMINIO|' \
  -e 's|^TRUNK_USUARIO=.*|TRUNK_USUARIO=SBC_USUARIO|' \
  /etc/invoke/pbx.conf
grep '^TRUNK_' /etc/invoke/pbx.conf
```

**Comprobá:** los cuatro valores son los de Isbel.

### B5. Si el SBC autentica por IP

Si **no** hay usuario y clave, hay que sacar el `outbound_auth` del endpoint, porque con él Asterisk responde a un `407` que nunca va a llegar y puede confundir el diálogo. Es un cambio en `infra/asterisk/pjsip.conf` del repositorio — condicionarlo a una variable — y por lo tanto **un pedido para Claude Code**, no algo a parchear a mano en la VM: un parche a mano se pierde en el próximo despliegue y deja el PBX roto sin que nadie sepa por qué.

Mientras tanto, dejarlo puesto suele ser inofensivo: si el SBC no pide autenticación, Asterisk nunca usa esas credenciales. Verificalo en la prueba de A3.

### B6. Reiniciar el PBX

```bash
sudo systemctl restart invoke-pbx
sleep 20
sudo systemctl is-active invoke-pbx
sudo docker exec invoke-pbx asterisk -rx "pjsip show aor trunk"
sudo docker exec invoke-pbx asterisk -rx "pjsip show endpoint trunk" | head -20
```

**Comprobá:**

- `is-active` dice `active`.
- El contacto del `aor trunk` apunta al SBC y figura **Avail**.
- El endpoint muestra el `from_domain` nuevo.

Si el servicio no levanta, el motivo suele ser un secreto ilegible o una variable vacía: `sudo journalctl -u invoke-pbx -n 50`.

### B7. Firewall: dejar Twilio hasta el final

La regla de Twilio se saca **después** de un día entero de operación con Antel, no ahora. Mientras esté, volver atrás es cambiar `pbx.conf` y reiniciar.

Cuando ya no haga falta:

```bash
gcloud compute firewall-rules delete invoke-sip --quiet
```

## Parte C — El formato de número

**Este es el paso que si se olvida deja el sistema sin discar una sola llamada**, con el tronco perfectamente conectado. Va inmediatamente después de B6, en la misma ventana.

### Cómo está hoy

Las plantillas las cargó la migración `0021` pensadas para Twilio, que exige E.164:

| Tipo | Patrón | Plantilla actual |
| --- | --- | --- |
| Fijo | `^[24][0-9]{7}$` | `PJSIP/+598{numero}@trunk` |
| Celular | `^9[0-9]{7}$` | `PJSIP/+598{numero}@trunk` |
| Gratuito (0800, 0805) | `^80[05][0-9]{4}$` | `PJSIP/{numero}@trunk` |
| Tarifado (0900 a 0908) | `^90[0-8][0-9]{4}$` | `PJSIP/{numero}@trunk` |
| Corto (3 o 4 dígitos) | `^[0-9]{3,4}$` | `PJSIP/{numero}@trunk` |

`{numero}` es el número **normalizado**: ocho dígitos sin el 598, sin espacios y sin ceros de adelante.

### Qué cambiar

Antel pide el número **en formato nacional, tal como se marca**. Las plantillas quedan así:

| Tipo | Hoy (Twilio) | Con Antel |
| --- | --- | --- |
| Celular | `PJSIP/+598{numero}@trunk` | **`PJSIP/0{numero}@trunk`** |
| Fijo | `PJSIP/+598{numero}@trunk` | `PJSIP/{numero}@trunk` |
| Gratuito, tarifado, corto | `PJSIP/{numero}@trunk` | sin cambios |

**El celular es el único que no es obvio, y es la trampa de toda esta migración.** INVOKE normaliza los celulares a **ocho dígitos sin el cero**: `099 123 456` se guarda como `99123456`, y el patrón del tipo es `^9[0-9]{7}$`. Pero Antel espera `099123456`, con el cero. Por eso la plantilla tiene que agregarlo: `0{numero}`.

Si se deja `{numero}` a secas, se van a discar celulares de ocho dígitos y Antel los va a rechazar todos, sin que quede claro si el problema es de formato o de habilitación.

Los fijos ya se normalizan a ocho dígitos, que es exactamente lo que pide Antel, así que solo hay que sacarles el `+598`.

**Y los internacionales**, que C64 ya cargó con `PJSIP/+{numero}@trunk`, pasan a `PJSIP/00{numero}@trunk`. Son unos doscientos tipos: conviene un solo `UPDATE` sobre los que tienen `internacional = true`, no fila por fila.

Cada cambio queda registrado con autor en `invoke.telefonia_cambio`, y **afecta solo a las llamadas que empiezan después**.

Si preferís verlo en la base:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT clave, nombre, patron, plantilla, pacer FROM invoke.tipo_numero ORDER BY orden"
```

### Lo que se destraba con Antel

Con Twilio, los números cortos y los 0800 no se pueden completar: es la pregunta abierta **P-C17b** del pedido C17, que quedó sin responder porque no había con qué probarla. Con un tronco de Antel pasan a ser plausibles.

Vale la pena probar, en la misma ventana y con `channel originate`:

| Prueba | Qué confirma |
| --- | --- |
| Un 0800 conocido | Si el tronco completa gratuitos |
| Un corto como el 1930 | Si completa números cortos |
| El 911 | Que el sistema lo **bloquea** antes de llegar al tronco. Tiene que fallar en INVOKE, no en Antel |

Lo que dé esa prueba cierra P-C17b. Si los cortos completan, el permiso `pacer` de ese tipo sigue en `false` a propósito: detrás de un corto suele haber un menú de opciones y el detector de contestador lo cortaría como máquina.

### El identificador de llamante

**El número habilitado es `20999316`**, en formato nacional. ANTEL valida el número presentado y el SBC no modifica `From` ni PAI, así que presentar cualquier otra cosa termina en rechazo.

No se configura en Asterisk: vive en **`INVOKE_CALLER_ID`**, la variable de entorno del servicio `ari` en Cloud Run, que `ari` manda en cada originación. Hoy vale `+59899327314`, el número de Twilio.

### Y acá hay algo que no es técnico

El identificador de llamante pasa de ser **un celular** a ser **un fijo de Montevideo**. Eso cambia lo que ve el respondente antes de atender, y la gente no atiende igual un celular que un fijo.

Puede subir la contactabilidad o bajarla, según el público. Lo que es seguro es que **cambia**, y cae justo encima del piloto: si se compara la contactabilidad de antes y después de migrar sin tener esto en cuenta, se le va a atribuir al sistema nuevo un efecto que es del número que aparece en la pantalla del teléfono.

Conviene avisarle a investigación antes de migrar, y anotar la fecha del cambio para poder separar los dos efectos después.

## Parte D — Comprobar, volver atrás y costos

### D1. En la misma ventana

1. **Una llamada manual desde un puesto** a un celular conocido, con audio en los dos sentidos. Colgar y clasificar el intento.
2. **Que la llamada quedó registrada**, con la cadena que armó la base:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT ocurrido_en, datos ->> 'numero', datos ->> 'tipo_numero', datos ->> 'cadena'
   FROM invoke.evento WHERE tipo = 'llamada_originada' ORDER BY id DESC LIMIT 5"
```

**Comprobá:** la cadena es la de la plantilla nueva. Si todavía dice `+598`, la Parte C no se aplicó.

3. **Que la grabación subió al bucket.** El cambio de tronco no debería afectarla, pero es el momento de confirmarlo.

### D2. El primer día de operación

Lo que hay que mirar, y contra qué compararlo:

| Indicador | Qué diría si sale mal |
| --- | --- |
| **Tasa de contacto por franja**, contra la semana anterior | Si baja, el identificador de llamante nuevo no genera confianza |
| **Proporción de «fuera de servicio» y «no contesta»** | Si sube, el SBC puede estar devolviendo códigos distintos a los de Twilio, y el mapeo de causas SIP a disposiciones necesita revisión |
| **Llamadas que fallan al originarse** | Formato de número o límite de simultáneas |
| **Audio en un solo sentido** | RTP: firewall de medios |
| **Simultáneas máximas alcanzadas** | Si el pacer choca contra el tope contratado, `n` se vuelve inalcanzable y se desperdicia tiempo de sala |

El segundo punto merece atención especial: distintos proveedores devuelven distintas causas SIP para la misma situación real. Si las disposiciones automáticas empiezan a quedar raras, es eso y no un defecto del sistema.

### D3. Volver atrás

Mientras la regla de firewall de Twilio siga puesta y el secreto conserve su versión anterior, la vuelta atrás es de dos minutos:

```bash
sudo cp ~/pbx.conf.twilio /etc/invoke/pbx.conf
gcloud secrets versions list TRUNK_CLAVE --limit=5 --format='table(name,state)'
gcloud secrets versions enable <la version de Twilio> --secret=TRUNK_CLAVE
gcloud secrets versions disable <la version del SBC> --secret=TRUNK_CLAVE
sudo systemctl restart invoke-pbx
```

Y en **Administración → Telefonía**, devolver las plantillas a `PJSIP/+598{numero}@trunk` para fijo y celular. **Esto no hay que olvidarlo**: con el tronco de Twilio y las plantillas de Antel, no disca nada.

### Costos

La comparación honesta tiene tres componentes, y solo uno lo conocemos:

| Concepto | Twilio hoy | Antel sobre SBC |
| --- | --- | --- |
| Por minuto a celular uruguayo | **US$0,3255** | De la propuesta de Isbel |
| Abono fijo mensual | Ninguno | Abono del SBC más el del tronco |
| Tasación | Por minuto | Confirmar si es por segundo |

El punto de equilibrio es directo:

> **minutos al mes × (0,3255 − tarifa de Antel) = abono fijo mensual**

Por encima de esos minutos conviene Antel; por debajo, no. Con un operativo que gasta unos US$10 por día de sala — el orden de magnitud que ya mediste — son unos 30 minutos diarios de conversación facturada, unos 600 al mes. Si Antel cobrara la mitad, el ahorro sería cercano a **US$100 mensuales**, y cualquier abono por encima de eso hace que la migración no cierre por costo.

Tres cosas que no entran en esa cuenta y conviene tener presentes:

- **La tasación por segundo contra por minuto** pesa mucho en un discador: las llamadas que no contestan o duran diez segundos son muchas, y redondearlas a un minuto cambia la factura bastante más de lo que parece.
- **La calidad y la tasa de contacto** pueden valer más que la tarifa. Un número local que la gente atiende más mejora el rendimiento del operativo entero, y eso no se mide en dólares por minuto.
- **Este cambio no toca la infraestructura de GCP**: los \~US$170 a US$300 mensuales de `docs/costos.md` quedan exactamente igual.

### Para el repositorio

Esta guía debería terminar en `docs/` del repositorio, como las demás. Y si el SBC autentica por IP, el cambio de `pjsip.conf` de B5 es un pedido para Claude Code — condicionar `outbound_auth` a una variable — con su propia guía de despliegue, según la regla 14.
