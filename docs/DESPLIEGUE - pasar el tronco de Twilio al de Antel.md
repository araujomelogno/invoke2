# Desplegar el paso del tronco de Twilio al de Antel, sobre el SBC de Isbel — INVOKE 2

Actualizado Dec 24, 2026 · @Equipos

Guía paso a paso para mover la salida telefónica de INVOKE 2 del tronco SIP de Twilio al de Antel, hospedado en el SBC de Isbel. Los pasos se siguen en orden.

**Revisada el 24 de diciembre contra el código** (migración `0041`) **y contra las respuestas de Isbel.** Lo que corre en la VM y el SQL se probaron en un laboratorio, con la imagen real del PBX y el servicio `ari` contra un SBC simulado. Los comandos de `gcloud` se contrastaron con el repositorio, pero no se corrieron. El SBC real de Isbel y la red de Antel no se probaron: cómo responden se ve recién al hacer A3 y A4.

**Cómo leer cada paso.** Igual que en `docs/despliegue.md`, cada paso dice **dónde** se ejecuta, trae los comandos para copiar y pegar y termina con un **Comprobá**. Si una comprobación falla, no sigas. «Si algo falla» dice qué mirar y «Volver atrás» cómo deshacer.

## Qué cambia y qué no

### Lo que se toca

| Dónde | Qué | Cuándo |
| --- | --- | --- |
| `/etc/invoke/pbx.conf` en la VM `pbx` | `TRUNK_HOST`, `TRUNK_IP` y `TRUNK_DOMINIO` pasan a la IP del SBC | En el corte (B3) |
| Plantillas de discado (`invoke.tipo_numero`) | Celular, fijo, gratuito, tarifado e internacionales | En el corte (C2) |
| Servicio `ari` de Cloud Run | `INVOKE_CALLER_ID` pasa a `20999316` | En el corte (B5) |
| `~/invoke-despliegue.env` en la Mac | Los mismos valores, para que un despliegue futuro no vuelva a Twilio | En el corte (B5) |
| Números que nunca se discan (`invoke.numero_prohibido`) y tipo **Tarifado** | Se completa la lista y se decide si algún estudio disca 0900 | Antes del corte (A7). Queda aunque se vuelva a Twilio |
| Asterisk en ejecución | Un tronco de prueba `antel`, al lado del de Twilio. Se borra solo al reiniciar el PBX | A3 a B4 |
| Los estudios activos | Se pausan durante el corte. Los de manual y preview se reactivan al final; los de power y predictivo, de a uno el primer día | B1, D1 y D2 |
| Firewall de GCP | Una regla nueva para el SBC en UDP 5060; la de Twilio (`invoke-pbx-sip`) se borra un día después | A1 y E1 |
| Cuenta de Twilio | Se deshabilita el tronco y se borran sus credenciales | Una semana después (E2) |

### Lo que no se toca

- **Ninguna migración.** El esquema no cambia: las plantillas son datos.
- **`infra/asterisk/pjsip.conf`.** El tronco ya es una plantilla con variables. El `outbound_auth` puede quedar: Asterisk solo lo usa cuando el otro lado pide credenciales, y el SBC no las pide.
- **`TRUNK_USUARIO` y el secreto `TRUNK_CLAVE`.** Quedan como están. Con Antel no se usan, pero `cargar_entorno.sh` los exige para arrancar el PBX: si `TRUNK_CLAVE` no se puede leer o está vacío, el PBX no levanta.
- **La regla de firewall `invoke-pbx-medios`** (TCP 8089 y UDP 10000–20000 desde cualquier origen). Es la de los navegadores de los puestos y del TURN, y por ella entra también el audio del SBC. Si se toca, los puestos se quedan sin audio.
- **`sala`, `pacer` y `descargas`.** De Cloud Run solo cambia `ari`, y solo una variable.
- **`INVOKE_TRUNK`**, en `ari` y en `~/invoke-despliegue.env`. Sigue diciendo `PJSIP/+598{numero}@trunk` y no importa: desde la `0021`, la cadena de cada llamada la arma la base con la plantilla del tipo de número. `ari` solo toma de ahí el nombre del tronco (`trunk`), que no cambia.
- **Los puestos y los códecs.** G.711 alaw de punta a punta, que es lo que pide Antel, ya es lo que hace INVOKE desde C63.
- **Los costos de GCP.** La IP del PBX ya es estática y no se agrega infraestructura.

### Las tres cosas que deciden si sale bien

- **El formato de número.** Antel lo quiere como se marca en Uruguay, e INVOKE guarda los números sin el cero de adelante. Si se cambia el tronco y no las plantillas, no sale ninguna llamada (Parte C).
- **La autenticación es por IP.** El SBC deja pasar lo que viene de nuestra IP pública. Isbel tiene que tenerla cargada (Parte 0).
- **El identificador de llamante.** Antel valida que el `From` sea `20999316`, y con cualquier otro rechaza la llamada. Vive en `INVOKE_CALLER_ID` del servicio `ari`, no en Asterisk (B5).

## Cuándo y cuánto tarda

| Parte | Qué | Corta llamadas | Tiempo |
| --- | --- | --- | --- |
| A | Probar el tronco de Antel al lado del de Twilio y dejar todo listo | No: se puede hacer en horario de sala | Una hora y media, uno o más días antes |
| B | El corte: pausar, cambiar el tronco y el identificador | **Sí**: reinicia el PBX y `ari` | 20 minutos, y hasta 15 más si `ari` tarda en cerrar la instancia anterior (B5) |
| C | Las plantillas de discado | La sala no disca hasta que termina | 5 minutos |
| D | Comprobar, reactivar los estudios y mirar el primer día | No | 20 minutos, y el primer día |
| E | Sacar la regla de Twilio, cerrar su cuenta y controlar el gasto | No | Al día siguiente y a la semana |

**B, C y D1 van en la misma ventana, fuera del horario de sala.** Entre B4 y C2 no sale ninguna llamada: Antel no reconoce las plantillas viejas.

**Qué necesitás:**

- La Mac con `gcloud` y `~/invoke-despliegue.env`, como en las guías anteriores. Las terminales pueden ser bash o zsh.
- Tu usuario de `gcloud`, con permiso para leer `DB_CLAVE_POSTGRES`.
- Un usuario **administrador** y un **encuestador de prueba**, con un puesto que tenga audio.
- Tu celular (abajo, `099XXXXXX`) y un fijo conocido que alguien atienda.

## Parte 0 — Lo que contestó Isbel

Isbel respondió el 22 de diciembre y la parte técnica quedó cerrada.

### Las respuestas

| Tema | Respuesta |
| --- | --- |
| IP del SBC | `200.125.27.241`, UDP 5060. También hay TCP 5060 y TLS 5061, pero se sigue con UDP |
| Origen de la señalización | La misma IP |
| Origen de los medios | La misma IP, desde sus puertos UDP 6000 a 13999 |
| OPTIONS | El SBC responde los nuestros y manda los suyos: Asterisk tiene que contestarlos |
| Autenticación | Por IP de origen. Sin usuario, sin contraseña y sin REGISTER |
| Host de `From`, `To` y Request-URI | Puede ser la IP del SBC |
| Formato del destino | Nacional, como se marca: `099123456` para celulares, 8 dígitos para fijos |
| Número habilitado para el `From` | `20999316`, en formato nacional |
| Quién valida el `From` | Antel. El SBC no modifica `From` ni PAI |
| Códecs | El SBC no transcodifica: G.711 alaw de punta a punta |
| DTMF | RFC 2833, pasa tal cual |
| Códigos SIP | Los genera Antel y el SBC los pasa sin cambios |
| Canales simultáneos | 30 |
| Llamadas al exterior | `00` + código de país + número, «en principio» |
| Facturación | Por minuto |

### Los valores de configuración

| Variable | Valor | Qué hace | Dónde |
| --- | --- | --- | --- |
| `TRUNK_HOST` | `200.125.27.241` | A dónde van los INVITE y los OPTIONS (`contact` del tronco) | `/etc/invoke/pbx.conf` en la VM y `~/invoke-despliegue.env` en la Mac |
| `TRUNK_IP` | `200.125.27.241` | De dónde acepta Asterisk señalización del tronco (`match` del `identify`) | Los mismos dos |
| `TRUNK_DOMINIO` | `200.125.27.241` | El host del `From` (`from_domain`) | Los mismos dos |
| `INVOKE_CALLER_ID` | `20999316` | El usuario del `From`: lo manda `ari` en cada llamada | Servicio `ari` de Cloud Run y `~/invoke-despliegue.env` |
| `TRUNK_USUARIO` y `TRUNK_CLAVE` | Sin cambios | Nada con Antel, pero el PBX los exige para arrancar | — |

### Antes de empezar: nuestra IP tiene que estar cargada en el SBC

Con autenticación por IP, lo único que nos identifica ante el SBC es la IP pública del PBX. **Confirmá con Isbel que la tiene dada de alta.** Si no, todas las llamadas vuelven con `403` o quedan sin respuesta, según cómo esté configurado el SBC, y parece un error nuestro.

**Dónde:** la Mac.

```bash
source ~/invoke-despliegue.env
gcloud compute addresses describe pbx-ip --region=$REGION --format='value(address,status,users)'
```

**Comprobá:** devuelve una IP, `IN_USE` y una dirección que termina en `/instances/pbx`. Esa IP es `$PBX_IP_PUBLICA`, y es la que tiene que tener Isbel.

La IP **ya es estática**: se reservó como `pbx-ip` en la instalación (`docs/despliegue.md`, paso 2) y la VM se creó con ella. No cambia al apagar la VM (`docs/apagar-y-prender.md`), y no hay nada que reservar ni costo nuevo. Lo único a recordar: si algún día se recrea la VM, va con `address=pbx-ip`. Con otra IP, el tronco deja de andar entero y sin aviso.

### Las llamadas al exterior

C64 cargó en la `0033` 202 tipos internacionales, uno por **código** de país, con la plantilla `PJSIP/+{numero}@trunk`, que es el formato E.164 que pide Twilio. El `{numero}` de esos tipos ya es código de país más número, sin el `+` (el patrón de Venezuela es `^58[0-9]{10}$`), así que con Antel la plantilla pasa a **`PJSIP/00{numero}@trunk`**. Va en C2, con las demás.

Isbel dijo «en principio»: se prueba con una llamada real antes de darlo por bueno (A4).

Dos resguardos que ya vienen puestos:

- **De fábrica, ningún estudio tiene habilitado un tipo internacional.** C64 los cargó con `predeterminado = false`, y la base se niega a discar un tipo que el estudio no habilitó. Para llamar a un país, un administrador tiene que habilitar su código en ese estudio. C1 muestra si alguno quedó habilitado. Ojo con los códigos compartidos: el **+1** habilita juntos a Estados Unidos, Canadá y 23 países y territorios más, varios del Caribe, que pueden tener otra tarifa.
- **Llevan `pacer = false`.** En power y predictivo, el discador no los marca nunca. En preview salen cuando el encuestador toca **Llamar** o, si el estudio usa **Preview con disparo automático**, solos en cuanto le llega el caso.

La excepción es **Probar**, en Administración → Telefonía: un administrador puede discar desde ahí cualquier país o un 0900 sin que ningún estudio lo tenga habilitado. Queda registrado, y E3 lo cuenta.

## Seguridad al autenticar por IP

Con Twilio, lo que autenticaba era un usuario y una clave. Con Antel es la IP: el SBC deja pasar todo lo que salga de nuestro PBX. La pregunta de seguridad pasa a ser **quién puede hacer que nuestro PBX origine una llamada**. Esto es lo que hay, verificado en el repositorio:

| Capa | Qué hace | Dónde está |
| --- | --- | --- |
| Firewall, señalización | UDP 5060 entra solo desde la IP del proveedor | Regla `invoke-pbx-sip` (`docs/despliegue.md`, paso 2) |
| Asterisk | No hay endpoint anónimo: un INVITE que no viene de la IP del tronco ni se autentica como puesto se rechaza | `pjsip.conf`, `[global]` y `[trunk-identify]` |
| Entrantes | Toda llamada que entra por el tronco se corta | `extensions.conf`, `[invoke-entrante]` |
| Puestos | Un navegador solo puede entrar a su propia sala: no puede marcar un número afuera | `extensions.conf`, `[invoke-puesto]` |
| ARI | Lo que la protege es `ARI_CLAVE`: quien la tenga puede originar, y no hay que contar con que la red lo impida. El servicio `ari` la usa por el puerto 8088, que además escucha solo en la IP privada y donde el firewall solo deja entrar desde el conector de la VPC | `http.conf`, `ari.conf` y regla `invoke-ari` |
| La base | Antes de cada llamada controla números prohibidos, tipo habilitado para el estudio y permiso del discador automático. En **Probar** (solo administradores) controla los números prohibidos, pero no mira ningún estudio | `tg_evento_validar_discado` (`0021` y `0033`) |
| SSH | Solo por IAP | Regla `invoke-ssh-iap` |

O sea: **las llamadas que salen son las que origina `ari`, y `ari` solo origina lo que la base validó, mientras nadie más tenga `ARI_CLAVE`.** Eso no cambia con Antel. Lo que sí hay que hacer:

1. **Cambiar el origen de la regla de señalización**, de Twilio al SBC (A1 y E1).
2. **Cerrar Twilio** cuando Antel esté estable: sus credenciales siguen sirviendo para originar llamadas facturadas a Equipos (E2).
3. **Completar la lista de números que nunca se discan** y decidir qué se hace con los 0900, antes del corte (A7).
4. **Mirar**, porque todo lo de la tabla previene y nada avisa (E3).
5. **Cuidar `ARI_CLAVE`.** Quien la tenga puede originar sin pasar por la base. Si pudo haberla visto alguien que ya no debería, rotala antes del corte (`docs/despliegue.md`, «Rotar una clave»).

### El audio no necesita regla nueva

La regla `invoke-pbx-medios` ya deja entrar UDP 10000–20000 desde cualquier origen, porque la necesitan los navegadores y el TURN. Ese es el rango de RTP de Asterisk (`rtpstart` y `rtpend` en `infra/asterisk/rtp.conf`), y es adonde llega el audio del SBC.

Los puertos 6000–13999 que dio Isbel son **los del SBC**, de donde sale el audio. Una regla de entrada filtra por puerto de destino, así que ese rango no va en ninguna regla nuestra.

### El techo de 30 canales

El tronco tiene 30 canales simultáneos, y hoy INVOKE no tiene ningún tope de llamadas en curso. El discador automático (el servicio `pacer`) apunta a `agentes_disponibles × N`, con **N máximo** en 3,0 por omisión: con diez encuestadores en power o predictivo ya puede pedir 30. Si se pasa, lo esperable es que Antel rechace con un `503`, que queda como «Ocupado» (causa 34). Qué código manda de verdad todavía no se sabe: si con muchas llamadas a la vez aparece otra causa en Observabilidad, pensá también en el techo. El discador repone cada llamada rechazada a los 2 segundos: mientras dure el exceso, cada rechazo gasta un intento de un caso.

Para el piloto, con menos gente, no molesta. Si se crece, lo barato es bajar el **N máximo** con margen, porque el discador no cuenta las llamadas que ya atendieron y están en el detector de contestador, ni las manuales, ni las de otros estudios. En una simulación con 15 encuestadores, N máximo 2,0 llegó a 36 llamadas a la vez. Una regla prudente: **encuestadores conectados en todos los estudios × N máximo, no más de 24**. Con 15 encuestadores, 1,6.

Si al guardar aparece `violates check constraint "estudio_check1"`, el N vigente está por encima del máximo nuevo:

1. En **Supervisión**, en ese estudio, escribí el N nuevo, dejá **ajuste automático** sin tildar y tocá **Fijar N**. Si queda tildado, el discador lo vuelve a subir.
2. En **Administración → Parámetros**, poné **N inicial** y **N máximo** en ese valor o menos, tildá de nuevo **Ajuste automático de N** y **Guardar**.

Si el error dice `estudio_check`, sin el 1, el que quedó por encima del máximo es el N inicial.

El tope de verdad está especificado como **C90** (tope global de llamadas simultáneas) y todavía no está implementado.

## Parte A — Probar antes del corte, sin cortar el servicio

Se trabaja sobre el PBX de producción, pero sin cambiar el tronco: se agrega un tronco de prueba al lado del de Twilio, y la sala sigue saliendo por Twilio. Se puede hacer en horario de sala.

### A1. Dejar entrar la señalización del SBC

**Dónde:** la Mac.

Se agrega una regla para el SBC sin sacar la de Twilio: las dos reglas conviven hasta E1.

```bash
source ~/invoke-despliegue.env
gcloud compute firewall-rules create invoke-pbx-sip-antel --network=invoke-vpc --target-tags=pbx \
  --source-ranges=200.125.27.241 --allow=udp:5060
gcloud compute firewall-rules list --filter='name~invoke-pbx' \
  --format='table(name,sourceRanges.list(),allowed[].map().firewall_rule().list())'
```

**Comprobá:** aparecen tres reglas: `invoke-pbx-sip` (UDP 5060 desde la IP de Twilio), `invoke-pbx-sip-antel` (UDP 5060 desde `200.125.27.241`) e `invoke-pbx-medios` (TCP 8089 y UDP 10000–20000 desde `0.0.0.0/0`). Esta última no se toca.

### A2. Entrar a la VM

**Dónde:** la Mac.

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Lo que sigue en la Parte A corre en la VM `pbx`, en esa sesión.

### A3. Un tronco de prueba al lado del de Twilio

**Dónde:** la VM `pbx`.

Asterisk puede tener dos troncos a la vez. Se agrega un endpoint `antel` sin tocar el `trunk`. Va a mano dentro del contenedor y no en el repositorio: el servicio borra y recrea el contenedor en cada arranque, así que el tronco de prueba desaparece solo en el próximo `systemctl restart invoke-pbx` o al reiniciar la VM, que es lo que se quiere. Un `core restart` de Asterisk no lo borra.

La primera línea saca el tronco de prueba anterior, si lo hay: así el bloque se puede repetir, o corregir y volver a pegar.

```bash
sudo docker exec invoke-pbx sed -i '/^\[antel\]$/,$d' /etc/asterisk/pjsip.conf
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
from_domain=200.125.27.241
from_user=20999316

[antel]
type=aor
contact=sip:200.125.27.241
qualify_frequency=30

[antel-identify]
type=identify
endpoint=antel
match=200.125.27.241
EOF
sudo docker exec invoke-pbx asterisk -rx "pjsip reload"
sleep 35
sudo docker exec invoke-pbx asterisk -rx "pjsip show aor antel"
```

El `from_user=20999316` es lo que hace pasar la prueba: Antel valida el `From`, y hoy `ari` manda el identificador de Twilio. El tronco de prueba lo fuerza. En producción no hace falta, porque en el corte cambia `INVOKE_CALLER_ID` (B5).

**Comprobá:** el contacto `sip:200.125.27.241` figura **Avail**. Eso dice solo que el SBC contesta: Asterisk pone `Avail` con cualquier respuesta, también con un `403`. Que Isbel tenga cargada nuestra IP lo prueba la llamada de A4. Si queda `Unavail`, no contestó nadie: preguntale a Isbel si tiene cargada nuestra IP y si responde OPTIONS.

Isbel dijo que el SBC manda sus propios OPTIONS y que hay que contestarlos. Para ver qué contesta cada lado:

```bash
sudo docker exec invoke-pbx asterisk -rx "pjsip set logger host 200.125.27.241"
sleep 65
sudo docker logs --since 70s invoke-pbx 2>&1 | tr -d '\r' | awk '/^<--- (Received|Transmitting) SIP/{d=($2=="Received" ? "del SBC:  " : "nuestro:  ")} /^OPTIONS sip:|^SIP\/2\.0 [0-9]/{l=d $0} /^CSeq: *[0-9]+ OPTIONS/ && l{print l; l=""}'
sudo docker exec invoke-pbx asterisk -rx "pjsip set logger off"
```

**Comprobá:** después de cada `del SBC:  OPTIONS …` hay un `nuestro:  SIP/2.0 200 OK`. Si es `404`, el SBC pregunta por un usuario que no es un número: consultale a Isbel si le alcanza con cualquier respuesta. Si es `401`, falta el bloque de arriba, o el PBX se reinició y lo borró. Si no aparece ninguno del SBC, puede que los mande más espaciados: repetí con más tiempo.

### A4. La primera llamada, desde la consola

**Dónde:** la VM `pbx`.

Con tu celular en formato nacional, con el cero (`099XXXXXX`). La aplicación `Echo` te devuelve tu propia voz: si te escuchás, el audio anda en los dos sentidos.

```bash
sudo docker exec invoke-pbx asterisk -rx "pjsip set logger host 200.125.27.241"
sudo docker exec invoke-pbx asterisk -rx "channel originate PJSIP/099XXXXXX@antel application Echo"
```

Atendé, hablá, escuchate y cortá. Después:

```bash
sudo docker logs --since 3m invoke-pbx 2>&1 | tr -d '\r' | awk '/^INVITE sip:|^SIP\/2\.0 [0-9]/{l=$0} /^CSeq: *[0-9]+ INVITE/ && l{print l; l=""}'
sudo docker exec invoke-pbx asterisk -rx "pjsip set logger off"
```

**Comprobá:** en orden, `INVITE`, `100 Trying`, después `180 Ringing` o `183 Session Progress` (sonó el celular) y, al atender, `200 OK`.

El registro muestra solo lo que va y viene del SBC, y el filtro, solo lo que contestó a la llamada: no se mezclan los OPTIONS ni las llamadas de la sala por Twilio. Si repetís la prueba antes de tres minutos salen las dos, cada una con su `INVITE`.

Si no:

- **No sale ningún `INVITE`, o se repite sin `100 Trying`:** el SBC no contesta. Mirá si el contacto de A3 sigue **Avail**; si no, va a Isbel.
- **`403`:** el SBC no reconoce nuestra IP, o Antel no acepta el `From`. Antes de reclamar, hacé A5: desde la consola, Asterisk agrega el nombre `Anonymous` al `From`, y desde `ari` no. Si A5 suena, el rechazo era por ese nombre y podés seguir. Si no, confirmá con Isbel las dos cosas.
- **`404` o `484`:** el número no está en el formato que espera: va con el cero y nueve dígitos.
- **`401` o `407`:** el SBC pide credenciales. No debería, porque autentica por IP: consultalo con Isbel antes de seguir.
- **`486` o `480`:** el celular está ocupado o apagado. Probá con otro.
- **`488`:** no acepta el códec. Tiene que aceptar alaw: va a Isbel.
- **`503`:** no hay canales. Va a Isbel.
- **Atienden, llega el `200 OK` y no te escuchás:** es RTP. Revisá que `invoke-pbx-medios` exista y que el transporte anuncie nuestra IP pública: `sudo docker exec invoke-pbx asterisk -rx "pjsip show transport transport-udp"` tiene que mostrar `external_media_address` con esa IP.
- **Atienden y nunca llega el `200 OK`:** es la falla de supervisión de atención que ya se vio con Twilio. Si pasa también con Antel, el problema está en la red del operador: va a Isbel con la hora y el número.

**Nunca pruebes el 911 ni otro número de emergencia desde la consola.** La consola no pasa por INVOKE, y la llamada saldría de verdad.

Repetí con un fijo (`PJSIP/2XXXXXXX@antel`, ocho dígitos) y, si se van a usar, con un número del exterior (`PJSIP/00` + país + número `@antel`).

**Una llamada larga.** Hacé una vez más la prueba con el celular y dejala abierta más de 16 minutos. A los 15, Asterisk renueva la sesión con el SBC, y si del otro lado no lo aceptan, las entrevistas largas se cortarían ahí. **Comprobá:** a los 16 minutos te seguís escuchando.

### A5. La misma prueba, pasando por INVOKE

**Dónde:** el navegador, como administrador.

A4 prueba el tronco. Esto prueba además la plantilla y el camino de `ari`, que es por donde van a salir las llamadas de la sala. El diálogo **Probar** de Telefonía tiene su propio campo de plantilla, que no se guarda: no hay riesgo de cambiar nada.

1. En **Administración → Telefonía**, en la fila **Celular**, **Probar**.
2. En **Número**, tu celular. En **Plantilla**, `PJSIP/0{numero}@antel`.
3. **Llamar.** Tiene que sonar. Si atendés, la llamada se corta enseguida y el diálogo dice **Atendieron**, con la cadena `PJSIP/099…@antel`.

Lo que no se puede probar antes del corte es una llamada de un puesto: las llamadas de la sala salen con las plantillas guardadas, que dicen `@trunk`. Esa prueba es de las primeras después del corte (D1), y si falla, volver son minutos («Volver atrás»).

### A6. El estudio de prueba

**Dónde:** el navegador, como administrador.

La llamada desde un puesto (D1) necesita un caso de un estudio de prueba. Marcar tu celular en el teclado no sirve: si no está en la muestra, solo se ofrece como llamada administrativa, que existe nada más que en modo manual, no se graba y no se clasifica. Y en un estudio real, el intento queda para siempre.

Si ya tenés el estudio de prueba de las guías anteriores, usá ese. Tiene que cumplir todo esto:

- Está marcado como prueba: en **Parámetros**, «Es un estudio» sin tildar (al crearlo, **Es una prueba o capacitación**).
- Está en modo **preview**, con un cuestionario publicado.
- Tiene asignado al encuestador de prueba.
- Tiene cargada una guía con **tres casos con tu celular**, uno por intento.
- Está **activo**.

**Comprobá:** el encuestador de prueba entra a ese estudio y, al pedir un caso, ve tu celular. Que lo devuelva a la cola sin llamar.

### A7. Los números que nunca se discan, y los 0900

**Dónde:** el navegador, como administrador.

**La lista.** Viene solo con el 911: es la pregunta **P-C17b**, que sigue abierta. Con Twilio importaba poco. Con Antel los cortos pueden completar, y el tipo corto viene habilitado en todos los estudios para discado manual: un encuestador puede marcar a mano cualquier corto que no esté en esa lista. En **Administración → Telefonía → Números que nunca se discan**, agregá los números de emergencia y de servicio que decida Equipos, cada uno con su motivo.

**Los 0900.** El tipo **Tarifado** también viene habilitado en todos los estudios. Después de C2 sale en el formato que Antel espera, y esas llamadas se cobran aparte. La lista de arriba no sirve para bloquearlos, porque compara números exactos. Si ningún estudio los necesita:

1. En **Administración → Telefonía**, en la fila **Tarifado**, **Editar**: destildá **Lo disca todo estudio nuevo** y guardá, sin tocar lo demás.
2. En cada estudio, **Parámetros → Tipos de número que disca**: destildá **Tarifado** y tocá **Guardar tipos de número**.

**Comprobá:** cada número figura en la tabla con su motivo y quién lo agregó. Si sacaste los 0900, la fila **Tarifado** de Telefonía dice «estudios nuevos no», y el historial de cada estudio dice que se deshabilitó.

### A8. Entrar a la base desde la VM

**Dónde:** la VM `pbx`.

La cuenta de la VM no puede leer la clave de administración de la base: hace falta tu usuario. Se prueba ahora porque C2 la necesita con el tronco ya cambiado, cuando la sala no puede discar.

```bash
gcloud auth login --no-launch-browser
```

Seguí el enlace y pegá el código. Después:

```bash
gcloud auth list --filter=status:ACTIVE --format='value(account)'
gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES >/dev/null && echo "leo la clave de la base"
```

**Comprobá:** la primera línea es tu correo, no `invoke-pbx@…`, y la segunda dice `leo la clave de la base`. Si no, no empieces el corte.

## Parte B — El corte

**Cuándo:** fuera del horario de sala. Reiniciar el PBX corta cualquier llamada activa, y actualizar `ari` lo reinicia.

**Orden:** B, C y D1 van en la misma ventana, uno detrás de otro. No se deja el PBX con el tronco nuevo y las plantillas viejas, ni al revés.

### B1. Pausar los estudios y comprobar que no quede nadie

1. **Dónde:** el navegador, como administrador. En cada estudio activo, menos el de prueba de A6: **Parámetros → Pausar**. **Anotá el código y el modo de cada uno que pauses**: al final se reactivan esos, y no otros que ya estaban en pausa. Hacelo con la sala ya desconectada (en **Supervisión**, cada estudio dice «No hay encuestadores conectados en este estudio»): las llamadas que están timbrando no se cuelgan, y si atienden quedan como abandonadas.

   Sin la pausa, un estudio en power o predictivo sigue discando durante el corte. Cada llamada sale mal y gasta un intento de un caso, y lo que el discador mande con el PBX abajo deja el caso trabado.

2. **Dónde:** la VM `pbx`. Si no tenés una sesión abierta, entrá como en A2.

```bash
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -At \
  -c "SELECT 'puestos conectados: ' || count(*) FROM invoke.participante_estado WHERE estado <> 'desconectado'" \
  -c "SELECT 'llamadas sin terminar: ' || count(*) FROM invoke.llamada WHERE finalizada_en IS NULL AND NOT descartada AND originada_en > now() - interval '10 minutes'" \
  -c "SELECT 'estudio activo: ' || codigo || ' (' || modo_discado || ')' FROM invoke.estudio WHERE estado = 'activo' ORDER BY codigo"
sudo docker exec invoke-pbx asterisk -rx "core show channels concise" | grep -c '^PJSIP/trunk-' || true
```

**Comprobá:** `puestos conectados: 0`, `llamadas sin terminar: 0`, el único estudio activo es el de prueba, y la última línea es `0`. Si no, esperá o avisá en la sala: reiniciar ahora corta esas llamadas, y las que están timbrando quedan como «No contesta», con un intento contado.

Si `gcloud` da un error o la consulta no entra a la base, volvé a A8. **Dejá esta sesión abierta**, con `ADMIN_DSN`: la usan C y D1.

### B2. Guardar lo que hay

Cada valor se guarda solo si todavía no es el de Antel: así, repetir el paso no pisa la vuelta atrás.

1. **Dónde:** la VM `pbx`.

```bash
sudo grep -q '^TRUNK_HOST=200.125.27.241' /etc/invoke/pbx.conf || sudo cp /etc/invoke/pbx.conf ~/pbx.conf.twilio
sudo grep '^TRUNK_' ~/pbx.conf.twilio
```

**Comprobá:** se ven `TRUNK_HOST`, `TRUNK_IP`, `TRUNK_DOMINIO` y `TRUNK_USUARIO` con los valores de Twilio.

2. **Dónde:** la Mac. El archivo de valores, y el identificador que `ari` está usando hoy:

```bash
source ~/invoke-despliegue.env
grep -q '^export TRUNK_HOST=200.125.27.241' ~/invoke-despliegue.env || cp ~/invoke-despliegue.env ~/invoke-despliegue.env.twilio
CALLER_HOY=$(gcloud run services describe ari --region=$REGION \
  --format="value(spec.template.spec.containers[0].env.filter('name:INVOKE_CALLER_ID').extract('value').flatten())") \
  && { [ "$CALLER_HOY" = 20999316 ] || echo "$CALLER_HOY" > ~/invoke-caller-id.twilio; }
grep -E '^export (INVOKE_CALLER_ID|TRUNK_)' ~/invoke-despliegue.env.twilio
echo "identificador de ari: [$(cat ~/invoke-caller-id.twilio)]"
```

**Comprobá:** los `TRUNK_` son los de Twilio, y entre corchetes está el identificador de Twilio. Si dice `[]` y `gcloud` no dio ningún error, estaba vacío. Si `gcloud` dio un error, arreglalo y repetí el bloque.

Esos tres archivos son la vuelta atrás.

### B3. Cambiar el tronco

**Dónde:** la VM `pbx`.

```bash
sudo sed -i \
  -e 's|^TRUNK_HOST=.*|TRUNK_HOST=200.125.27.241|' \
  -e 's|^TRUNK_IP=.*|TRUNK_IP=200.125.27.241|' \
  -e 's|^TRUNK_DOMINIO=.*|TRUNK_DOMINIO=200.125.27.241|' \
  /etc/invoke/pbx.conf
sudo grep '^TRUNK_' /etc/invoke/pbx.conf
```

**Comprobá:** los tres dicen `200.125.27.241` y `TRUNK_USUARIO` sigue igual. No lo borres ni toques `TRUNK_CLAVE`: el PBX no arranca sin ellos.

### B4. Reiniciar el PBX

**Dónde:** la VM `pbx`.

```bash
sudo systemctl restart invoke-pbx
sleep 40
sudo systemctl is-active invoke-pbx
sudo docker exec invoke-pbx asterisk -rx "pjsip show aor trunk"
sudo docker exec invoke-pbx asterisk -rx "pjsip show endpoint trunk" | grep -iE "from_domain|match"
```

**Comprobá:**

- `is-active` dice `active`.
- El contacto del `aor trunk` es `sip:200.125.27.241` y figura **Avail**. Dice que el SBC contesta; que acepte las llamadas lo prueba D1.
- `from_domain` y `Match` dicen `200.125.27.241`.

El tronco de prueba `antel` ya no está: el reinicio lo borró, como estaba previsto.

Si el servicio no levanta: `sudo journalctl -u invoke-pbx -n 50`. Lo más común es una línea de `pbx.conf` mal escrita.

**Cada vez que reinicies el PBX, reiniciá `ari` después.** `ari` recuerda los puentes de audio de los puestos, y Asterisk los pierde al reiniciar: si `ari` sigue corriendo, los puestos que ya había atendido quedan sin audio. Acá lo resuelve B5. Si más adelante reiniciás `invoke-pbx` por otro motivo, repetí el paso 1 de B5: crea una revisión nueva aunque el valor sea el mismo.

### B5. El identificador de llamante y el archivo de valores

**Dónde:** la Mac, en otra terminal.

1. Cambialo. Esto crea una revisión nueva de `ari` y la reinicia:

```bash
source ~/invoke-despliegue.env
gcloud run services update ari --region=$REGION --update-env-vars=INVOKE_CALLER_ID=20999316
gcloud run services describe ari --region=$REGION \
  --format="value(spec.template.spec.containers[0].env.filter('name:INVOKE_CALLER_ID').extract('value').flatten())"
gcloud run services logs read ari --region=$REGION --limit=30
```

**Comprobá:**

- El primer comando termina con `is serving 100 percent of traffic`. Si dice `0 percent`, el tráfico había quedado fijo en una revisión anterior: `gcloud run services update-traffic ari --region=$REGION --to-latest`.
- El segundo muestra `20999316`.
- Los logs dicen `conectado a ARI`. Esa línea sola no alcanza: la instancia anterior también la escribe, al reconectarse después de B4.
- En **Administración → Observabilidad**, bloque **Servicios**, `ari` figura con la revisión que nombró el primer comando, y ninguna otra revisión de `ari` latió hace menos de un minuto. Cloud Run puede tardar hasta 15 minutos en cerrar la instancia anterior y, mientras vive, toma parte de las llamadas y las manda con el identificador de Twilio. Podés seguir con el punto 2 y con la Parte C, pero **no empieces D1 hasta que deje de latir**.

2. Dejá los valores nuevos en el archivo de valores. `gcloud run deploy ari` y la guía de instalación arman las variables desde ahí: si queda el valor viejo, un despliegue futuro devuelve `ari` a Twilio sin que nadie lo note. La copia con los de Twilio ya la hizo B2.

```bash
sed -i '' \
  -e "s|^export INVOKE_CALLER_ID=.*|export INVOKE_CALLER_ID='20999316'|" \
  -e "s|^export TRUNK_HOST=.*|export TRUNK_HOST=200.125.27.241|" \
  -e "s|^export TRUNK_IP=.*|export TRUNK_IP=200.125.27.241|" \
  -e "s|^export TRUNK_DOMINIO=.*|export TRUNK_DOMINIO=200.125.27.241|" \
  ~/invoke-despliegue.env
grep -E '^export (INVOKE_CALLER_ID|TRUNK_)' ~/invoke-despliegue.env
```

**Comprobá:** `INVOKE_CALLER_ID`, `TRUNK_HOST`, `TRUNK_IP` y `TRUNK_DOMINIO` tienen los valores nuevos.

**Desde ahora, no vuelvas `ari` a una revisión anterior al corte con `update-traffic`:** trae el identificador de Twilio, y Antel rechaza todas las llamadas. Para volver a una versión anterior del código, desplegá su imagen con la configuración actual (`gcloud run services update ari --image=…`).

## Parte C — Las plantillas de discado

**Este es el paso que, si se olvida, deja la sala sin discar** con el tronco perfectamente conectado. Va enseguida de B, en la misma ventana.

### Por qué cambian

INVOKE guarda cada número normalizado: solo dígitos, sin el 598 y **sin ceros de adelante**. Antel lo quiere como se marca. La diferencia es el cero:

| Tipo | Se marca | INVOKE guarda | Con Twilio | Con Antel |
| --- | --- | --- | --- | --- |
| Celular | `099 123 456` | `99123456` | `PJSIP/+598{numero}@trunk` | **`PJSIP/0{numero}@trunk`** |
| Fijo | `2400 1234` | `24001234` | `PJSIP/+598{numero}@trunk` | `PJSIP/{numero}@trunk` |
| Gratuito | `0800 1234` | `8001234` | `PJSIP/{numero}@trunk` | **`PJSIP/0{numero}@trunk`** |
| Tarifado | `0900 1234` | `9001234` | `PJSIP/{numero}@trunk` | **`PJSIP/0{numero}@trunk`** |
| Corto | `1930` | `1930` | `PJSIP/{numero}@trunk` | Sin cambios |
| Internacionales | `00 58 212 1234567` | `582121234567` | `PJSIP/+{numero}@trunk` | **`PJSIP/00{numero}@trunk`** |

El celular, el gratuito y el tarifado son los que no son obvios: se guardan sin el cero, y sin el cero Antel no los encuentra.

### C1. Ver cómo están

**Dónde:** la VM `pbx`, en la sesión de B1, que ya tiene `ADMIN_DSN`. Si es una sesión nueva, corré antes las dos primeras líneas de B1.

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -At \
  -c "SELECT clave, plantilla FROM invoke.tipo_numero WHERE NOT internacional ORDER BY orden" \
  -c "SELECT 'internacionales', plantilla, count(*) FROM invoke.tipo_numero WHERE internacional GROUP BY plantilla" \
  -c "SELECT 'distinto', clave, plantilla FROM invoke.tipo_numero WHERE internacional AND plantilla <> (SELECT mode() WITHIN GROUP (ORDER BY plantilla) FROM invoke.tipo_numero WHERE internacional) ORDER BY orden" \
  -c "SELECT 'habilitado', e.codigo, x.tipo FROM invoke.estudio_tipo_numero x JOIN invoke.tipo_numero t ON t.clave = x.tipo JOIN invoke.estudio e ON e.id = x.estudio_id WHERE t.internacional ORDER BY 2, 3"
```

**Comprobá:**

- `fijo` y `celular` tienen `PJSIP/+598{numero}@trunk`; `gratuito`, `tarifado` y `corto`, `PJSIP/{numero}@trunk`.
- Hay una sola línea `internacionales`, con `PJSIP/+{numero}@trunk` y `202`, y ninguna `distinto`, que son los que no tienen la misma plantilla que el resto.
- No hay ninguna línea `habilitado`, salvo los estudios que llaman afuera a propósito. Si aparece otro, sacale ese país en **Parámetros** antes de seguir: después de C2 sus llamadas salen al exterior por Antel.

Si alguna plantilla es distinta, alguien la cambió desde Telefonía: anotala, porque es lo que habría que restaurar en «Volver atrás». Si aparece otro tipo nacional, su plantilla sigue el mismo criterio: el número como se marca.

### C2. Cambiarlas

**Dónde:** la VM `pbx`, misma sesión.

Una sola transacción: o cambian todas o ninguna. La base exige un autor para cualquier cambio de este catálogo, y sin el `set_config` el `UPDATE` falla. El cambio queda en el historial de **Telefonía** con autor `migracion_antel`.

```bash
sudo docker run --rm -i --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;
SELECT set_config('invoke.autor', 'migracion_antel', true);
UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/00{numero}@trunk' WHERE internacional;
UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/0{numero}@trunk'  WHERE clave IN ('celular', 'gratuito', 'tarifado');
UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/{numero}@trunk'   WHERE clave = 'fijo';
COMMIT;
SQL
```

**Tarda alrededor de medio minuto sin mostrar nada** antes del primer `UPDATE`: por cada tipo, la base vuelve a revisar que su patrón no se solape con los demás. Esperá a ver `COMMIT`. Si se corta antes, no cambió nada: repetilo.

**Comprobá:** la salida dice `UPDATE 202`, `UPDATE 3`, `UPDATE 1` y `COMMIT`, sin ningún `ERROR`. Repetí el comando de C1: `fijo` con `PJSIP/{numero}@trunk`; `celular`, `gratuito` y `tarifado` con `PJSIP/0{numero}@trunk`; `corto` sin cambios; los internacionales con `PJSIP/00{numero}@trunk`.

El historial de **Telefonía** muestra los últimos 100 cambios: los cuatro nacionales quedan arriba.

Afecta solo a las llamadas que empiezan después: la cadena se arma al originar.

### Lo que se destraba con Antel

Con Twilio quedó sin responder si el tronco completa cortos y 0800: es la pregunta **P-C17** del pedido C17. Después de D1 se puede contestar con **Probar**, en **Administración → Telefonía**: en la fila Gratuito con un 0800 conocido, y en la fila Corto con un corto de un servicio que conozcas.

El 911 también se prueba con **Probar**, pero **primero mirá que figure en «Números que nunca se discan»**: un administrador lo pudo haber sacado, y sin él la llamada sale de verdad. Si no está, agregalo. Con el 911 en la lista, probalo en la fila Corto y **sin tocar la plantilla**: INVOKE tiene que negarse antes de discar. Lo que se compara con la lista es el número que escribís, no la cadena que arma la plantilla.

Si los cortos completan, el tipo corto sigue con `pacer = false`: detrás de un corto suele haber un menú, y el detector de contestador lo cortaría como máquina.

### El identificador de llamante: lo que no es técnico

El número que ve el respondente pasa a ser `20999316`, un fijo de Montevideo. Si el de Twilio era un celular (lo muestra B2), cambia lo que ve la gente antes de atender, y no se atiende igual un celular que un fijo.

Puede subir la contactabilidad o bajarla, según el público. Lo seguro es que **cambia**, y justo encima del piloto: si se compara antes y después de migrar sin tenerlo en cuenta, se le atribuye al sistema nuevo un efecto que es del número en la pantalla del teléfono. Conviene avisarle a investigación y anotar la fecha del cambio.

El discador también lo sufre: en power calcula cuántas llamadas hacer con la contactabilidad de los últimos 14 días. Durante dos semanas mezcla la del número viejo con la del nuevo, y puede llamar de más (sube el abandono) o de menos.

## Parte D — Comprobar

### D1. En la misma ventana

1. **Una prueba desde INVOKE.** En **Administración → Telefonía**, **recargá la página**: si quedó abierta desde A5, muestra las plantillas viejas, y guardar un tipo desde ahí las vuelve a poner. En la fila **Celular** tiene que decir `PJSIP/0{numero}@trunk`, y en **Fijo**, `PJSIP/{numero}@trunk`. Ahí, **Probar** en **Celular** con tu celular y en **Fijo** con un fijo conocido, sin tocar la plantilla. Las dos tienen que sonar, y al atender el diálogo dice **Atendieron**. Prueba juntas la plantilla guardada, el identificador de llamante y el tronco.
2. **Una llamada desde un puesto, en el estudio de prueba de A6.** Entrá como el encuestador de prueba, pedí un caso (es tu celular) y tocá **Llamar**. Atendé: tiene que haber audio en los dos sentidos. Mirá que tu celular muestre `20999316`. Colgá y clasificá.
3. **Que la llamada quedó con la cadena nueva.** En la VM, en la sesión de B1:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT ocurrido_en, datos ->> 'numero_normalizado', datos ->> 'tipo_numero', datos ->> 'cadena'
   FROM invoke.evento WHERE tipo = 'llamada_originada' ORDER BY id DESC LIMIT 5"
```

**Comprobá:** la llamada del puesto figura con una cadena `PJSIP/0…@trunk`. Si dice `+598`, C2 no se aplicó.

4. **Que la grabación subió al bucket.** El tronco no debería afectarla, pero es el momento de confirmarlo. Un minuto después de cortar, en la misma sesión:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT tipo, ocurrido_en, llamada_id FROM invoke.evento WHERE tipo IN ('grabacion', 'grabacion_subida') ORDER BY id DESC LIMIT 2"
```

**Comprobá:** las dos líneas son de la llamada de recién, con el mismo `llamada_id`: una `grabacion_subida` y una `grabacion`. Las de **Probar** no se graban.

Si alguna de las cuatro falla y no se resuelve en el momento: «Volver atrás».

5. **Reactivar los estudios**, recién cuando las cuatro dieron bien. De los que anotaste en B1, activá ahora solo los de manual y preview: **Parámetros → Activar**. Los de power y predictivo quedan en pausa hasta el día siguiente: se activan de a uno, con la sala trabajando (D2).
6. **Cerrar tu sesión de `gcloud` en la VM:**

```bash
gcloud auth revoke
```

### D2. El primer día de operación

**Empezá de a poco.** Si Antel rechaza las llamadas, en manual y preview se nota en la primera. En power y predictivo, el discador repone cada rechazo a los 2 segundos: en una simulación con 10 encuestadores gastó unos 450 casos por minuto, cada uno con un intento contado que volver a Twilio no devuelve. Abrí el día en manual o preview, o con un solo estudio en power y pocos encuestadores, y mirá Observabilidad unos minutos antes de activar el siguiente.

**Dónde mirar:** **Administración → Observabilidad**, como administrador. En el bloque **Telefonía, todo el sistema**, la fila **Fallas del tronco** y la tabla **Causas de fin más frecuentes hoy**.

| Qué ves | Cómo queda en los resultados | Qué es |
| --- | --- | --- |
| Causa **21** (Rechazada), muchas | «No contesta». **El semáforo sigue en verde** | Antel no acepta el `From` (B5), o el SBC dejó de reconocer nuestra IP |
| Causa **1** (Número inexistente) o **28** (Número inválido), muchas | «Fuera de servicio». **El semáforo sigue en verde** | El formato del número (C2) |
| Causa **34** (Sin circuito disponible) | «Ocupado». Suma en **Fallas del tronco** | El techo de 30 canales: bajá el N máximo |
| `ari` en rojo, «el tronco está fuera de línea» | Ninguno: la llamada queda abierta, el puesto sigue llamando sin que suene y el caso queda trabado | El SBC no contesta: «Si algo falla» |

Además:

| Qué mirar | Qué diría si sale mal |
| --- | --- |
| Tasa de contacto por franja, contra la semana anterior | Si baja, puede ser el identificador de llamante nuevo (Parte C) |
| Proporción de «fuera de servicio», «no contesta» y «ocupado» | Si cambia y no es nada de la tabla de arriba, Antel puede devolver códigos SIP distintos de los de Twilio para la misma situación, y el mapeo de causas a disposiciones necesita revisión |
| Contestador detectado (Observabilidad, fila **Contestador**) y abandono, en power y predictivo | Si saltan, el detector puede estar leyendo distinto el audio de Antel. Pasá esos estudios a preview y probá con celulares propios |
| Abandono en power, las primeras dos semanas. Se mira en **Supervisión**, en cada estudio, en **Abandono real**: Observabilidad solo cuenta el del predictivo | El discador todavía calcula con la contactabilidad del número anterior (Parte C). Bajá el N máximo |
| Audio en un solo sentido | RTP: que `invoke-pbx-medios` siga en pie |
| Atienden y la llamada no se conecta | Supervisión de atención en la red del operador: a Isbel, con hora y número |
| Llamadas que se cortan siempre a los 15 o a los 30 minutos | La renovación de la sesión SIP (A4): a Isbel, con hora y número |

## Parte E — Después del corte

### E1. Sacar la regla de Twilio, un día después

Recién después de un día entero de operación con Antel. Mientras la regla esté, volver atrás no necesita tocar el firewall.

**Dónde:** la Mac.

```bash
source ~/invoke-despliegue.env
gcloud compute firewall-rules list --filter='name~invoke-pbx' \
  --format='table(name,sourceRanges.list(),allowed[].map().firewall_rule().list())'
```

**Comprobá:** está `invoke-pbx-sip-antel`, con UDP 5060 desde `200.125.27.241`. Recién entonces:

```bash
gcloud compute firewall-rules delete invoke-pbx-sip --quiet
```

**No borres `invoke-pbx-medios`:** es la de los puestos.

Después de esto, volver a Twilio exige recrear la regla: está en «Volver atrás».

### E2. Cerrar Twilio, una semana después

Cuando el tronco de Antel lleve una semana estable. Mientras el tronco de Twilio siga habilitado, sus credenciales sirven para originar llamadas facturadas a Equipos desde cualquier lugar, y nadie revisa una factura que debería venir en cero.

En la consola de Twilio:

1. Deshabilitá o borrá el **Elastic SIP Trunk**.
2. Borrá la **credential list** asociada, que es lo que autentica.
3. Dejá una **alerta de facturación** en la cuenta: si vuelve a aparecer consumo, algo quedó abierto.

**No deshabilites ni borres el secreto `TRUNK_CLAVE`.** El PBX lo lee en cada arranque y no levanta si no puede. Una vez borrada la credential list, esa clave ya no autentica nada y puede quedar donde está.

La cuenta no se borra: el histórico de llamadas y las facturas sirven para comparar costos. Después de E2 ya no se puede volver a Twilio.

### E3. Mirar

Todo lo de la sección de seguridad previene; nada avisa. La forma normal de enterarse de un fraude telefónico es la factura, cuando el daño ya está hecho.

**Una vez por semana, las llamadas al exterior, los 0900 y las de madrugada.** En la Mac:

```bash
source ~/invoke-despliegue.env
gcloud compute ssh pbx --zone=$ZONA --tunnel-through-iap
```

Y en la VM, primero tu sesión, como en A8:

```bash
gcloud auth login --no-launch-browser
```

```bash
DB_IP=$(gcloud sql instances describe invoke --format='value(ipAddresses[0].ipAddress)')
ADMIN_DSN="postgresql://postgres:$(gcloud secrets versions access latest --secret=DB_CLAVE_POSTGRES)@$DB_IP:5432/invoke"
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c "
SELECT (e.ocurrido_en AT TIME ZONE 'America/Montevideo')::date AS dia,
       count(*) FILTER (WHERE e.tipo = 'llamada_originada') AS llamadas,
       count(*) FILTER (WHERE e.tipo = 'prueba_discado') AS pruebas,
       count(*) FILTER (WHERE t.internacional OR e.datos ->> 'cadena' LIKE 'PJSIP/00%') AS al_exterior,
       count(*) FILTER (WHERE t.clave = 'tarifado' OR e.datos ->> 'cadena' LIKE 'PJSIP/090%') AS tarifados,
       count(*) FILTER (WHERE extract(hour FROM e.ocurrido_en AT TIME ZONE 'America/Montevideo') NOT BETWEEN 8 AND 21) AS de_22_a_8
FROM invoke.evento e LEFT JOIN invoke.tipo_numero t ON t.clave = e.datos ->> 'tipo_numero'
WHERE e.tipo IN ('llamada_originada', 'prueba_discado') AND e.ocurrido_en > now() - interval '7 days'
GROUP BY 1 ORDER BY 1"
gcloud auth revoke
```

**Comprobá:** `al_exterior`, `tarifados` y `de_22_a_8` en cero, salvo que haya un estudio que lo explique. `pruebas` son las de **Probar**. Cualquier otra cosa se mira ese mismo día.

**Una vez por mes, contra el detalle de llamadas que factura Antel.** La consulta semanal cuenta intentos y no muestra destinos. Para comparar, en la misma sesión:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" \
  -c "SELECT count(*) AS atendidas, round(sum(extract(epoch FROM finalizada_en - atendida_en)) / 60) AS minutos
      FROM invoke.llamada WHERE atendida_en > now() - interval '31 days'" \
  -c "SELECT to_char(e.ocurrido_en AT TIME ZONE 'America/Montevideo', 'YYYY-MM-DD HH24:MI') AS hora, e.tipo, e.datos ->> 'cadena' AS cadena
      FROM invoke.evento e LEFT JOIN invoke.tipo_numero t ON t.clave = e.datos ->> 'tipo_numero'
      WHERE e.tipo IN ('llamada_originada', 'prueba_discado') AND e.ocurrido_en > now() - interval '31 days'
        AND (t.internacional OR t.clave = 'tarifado' OR e.datos ->> 'cadena' LIKE 'PJSIP/00%' OR e.datos ->> 'cadena' LIKE 'PJSIP/090%')
      ORDER BY e.id"
```

**Comprobá:** las atendidas y los minutos se parecen a los de Antel, y cada llamada al exterior o a un 0900 de su detalle está en la segunda lista. Una que esté ahí y no acá no pasó por INVOKE: es la que hay que investigar. Las únicas esperables son las que hiciste desde la consola en A4.

**Pedile a Antel un tope.** Preguntá qué tope de gasto o de minutos internacionales ofrece sobre el tronco. Es lo único que sigue funcionando cuando nadie mira, y conviene pedirlo ahora que se está contratando.

### E4. Lo que queda para desarrollo

Para el corte no hace falta ningún pedido: `pjsip.conf` no cambia y no hay migraciones. Después, dos cosas.

**Textos que siguen describiendo Twilio.** Van cuando el corte esté firme, no antes:

- `web/js/admin.js`: la ayuda de la plantilla de discado dice que fijos y celulares usan `+598`.
- `docs/manual.md`: la tabla de tipos de número y los destinos del exterior.
- `docs/despliegue.md`: el formato del número (0.3), `INVOKE_TRUNK` (paso 0), las plantillas (7.1), la regla `invoke-pbx-sip` (paso 2 y 8.6) y la tabla de «Problemas frecuentes».
- `docs/DESPLIEGUE - C17 a C20 números cortos, reservas de casos, desactivación y descarga.md`, paso B4: el segundo `UPDATE` hoy alcanza también a los internacionales.
- `docs/costos.md`: la telefonía que va aparte pasa a ser Antel.
- Una base creada de cero nace con las plantillas de Twilio (`0021` y `0033`, que no se editan): la guía de instalación tiene que mandar a C2, o hace falta una migración nueva.

**Defectos del código que esta guía esquiva.** Ninguno frena el corte, y existen también con Twilio:

- Si el tronco está fuera de línea, `ari` no cierra la llamada que no pudo originar, y el caso queda trabado.
- `ari` no olvida los puentes de audio cuando Asterisk se reinicia (B4).

## Si algo falla

Las respuestas SIP de la prueba con el tronco `antel` están en A4, y lo que se ve durante el primer día, en D2.

| Síntoma | Qué mirar |
| --- | --- |
| B1, C1 o C2: `gcloud` da un error de permiso o pide iniciar sesión, y después `psql` dice `fe_sendauth: no password supplied` | La clave llegó vacía: en la VM no hay sesión con tu usuario, o venció. A8, y de nuevo las dos primeras líneas de B1. Si el tronco ya está cambiado y no se resuelve en minutos, «Volver atrás», pasos 1 y 3: las plantillas todavía son las de Twilio |
| B2 o B3: `Permission denied` en `pbx.conf` | Faltó el `sudo`: el archivo solo lo lee root |
| B4: `invoke-pbx` no queda `active` | `sudo journalctl -u invoke-pbx -n 50`. Una línea de `pbx.conf` mal escrita, o `TRUNK_CLAVE` que no se puede leer |
| B4: el contacto del `aor trunk` queda **Unavail** | El SBC no contesta. Si en A3 contestaba, compará `TRUNK_HOST` con `200.125.27.241`. Si está bien, va a Isbel. Si no lo resuelven dentro de la ventana, «Volver atrás», pasos 1 y 3 |
| B5: los logs de `ari` no dicen `conectado a ARI` | El PBX todavía está levantando. Si en dos minutos sigue igual, mirá los logs con `--limit=100` y B4 |
| D1.1: **Probar** termina con causa 21 | Primero, en Observabilidad, que no siga latiendo la revisión anterior de `ari` (B5), que disca con el identificador de Twilio: si late, esperá a que se cierre y repetí la prueba. Si no, Antel rechaza el `From` o la IP: que B5 haya quedado en `20999316` |
| D1.1: **Probar** termina con causa 1 o 28 | El formato. La cadena del diálogo tiene que ser `PJSIP/099…@trunk`; si dice `+598`, falta C2 o recargar la página |
| D1.1: «Asterisk no originó la llamada» | El tronco está fuera de línea: `sudo docker exec invoke-pbx asterisk -rx "pjsip show aor trunk"` |
| D1.2: el puesto no tiene audio y **Probar** anda | `ari` no se reinició después del PBX (B4). Repetí el paso 1 de B5 y recargá el puesto |
| Con la sala en marcha: `ari` en rojo, «el tronco está fuera de línea» | El SBC dejó de contestar: seguí los pasos de abajo |

**Si el SBC deja de contestar con la sala trabajando.** El orden importa: primero se cierran las sesiones y después se pausa. Con el estudio en pausa, Supervisión ya no lo lista y el discador ya no libera sus casos.

1. Avisá en la sala que nadie disque.
2. En **Supervisión**, en cada estudio, **Cerrar sesión** en todos los puestos, también en los que están disponibles. El que quedó llamando no se destraba solo; así su caso vuelve a la cola. En power y predictivo hacelo en menos de dos minutos: apenas no queda ningún puesto, el discador descarta las llamadas que quedaron abiertas y devuelve esos casos sin contar el intento.
3. Esperá diez segundos y pausá los estudios: **Parámetros → Pausar**. Anotá cuáles.
4. Llamá a Isbel y mirá `pjsip show aor trunk` hasta que vuelva a **Avail**. Si no vuelve pronto y todavía no hiciste E2, «Volver atrás».

Si igual quedaron casos trabados sin puesto, esta consulta los cuenta. En la VM, con `ADMIN_DSN` y sin llamadas en curso; si no da `0`, avisá a desarrollo:

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -Atc \
  "SELECT count(*) FROM invoke.caso_estado WHERE estado = 'en_llamada' AND asignado_a IS NULL"
```

## Volver atrás

Mientras no se haya hecho E2, volver a Twilio son unos minutos. **Las tres cosas van juntas**: con el tronco de Twilio las plantillas de Antel no discan, y Twilio rechaza un `From` que no sea suyo.

**También corta llamadas**: reinicia el PBX y `ari`. Antes de empezar, los estudios tienen que estar en pausa y la consulta de B1 en cero:

- **Si estás en la ventana del corte**, eso ya está hecho.
- **Si la sala está trabajando y Antel rechaza las llamadas**, pausá enseguida, sin esperar a que terminen: en power y predictivo el discador sigue llamando hasta que pausás, y cada rechazo gasta un intento. Anotá cuáles pausaste y después esperá los ceros.
- **Si el SBC no contesta**, primero los pasos de «Si algo falla». `llamadas sin terminar` puede tardar diez minutos en bajar a cero: con `puestos conectados: 0` y la última línea de B1 en `0`, seguí sin esperarla.

Qué pasos hacen falta:

- **Si paraste en B1 o en B2:** ninguno, porque no cambió nada. Reactivá los estudios. No sigas con lo de abajo: sin las copias de B2, el paso 3 deja a `ari` sin identificador.
- **Si paraste de B3 en adelante:** los pasos 1, 3 y 4 van siempre. El 3 va aunque no hayas llegado a B5, porque es el que reinicia `ari`. El 2, solo si llegaste a C2.
- **Si ya hiciste E1:** primero hay que recrear la regla de Twilio, con la IP que quedó en la copia. En la Mac:

```bash
TRUNK_IP_TWILIO=$(source ~/invoke-despliegue.env.twilio; echo "$TRUNK_IP")
echo "$TRUNK_IP_TWILIO"
gcloud compute firewall-rules create invoke-pbx-sip --network=invoke-vpc --target-tags=pbx \
  --source-ranges=$TRUNK_IP_TWILIO --allow=udp:5060
```

**Comprobá:** el `echo` muestra la IP de Twilio, no `200.125.27.241`.

1. **El tronco.** En la VM `pbx` (si es una sesión nueva, entrá como en A2):

```bash
sudo cp ~/pbx.conf.twilio /etc/invoke/pbx.conf
sudo systemctl restart invoke-pbx
sleep 40
sudo docker exec invoke-pbx asterisk -rx "pjsip show aor trunk"
```

**Comprobá:** el contacto vuelve a ser el de Twilio y figura **Avail**.

2. **Las plantillas.** En la misma VM, con `ADMIN_DSN` armada como en B1. Si en C1 anotaste alguna plantilla distinta, corregila después desde Telefonía:

```bash
sudo docker run --rm -i --network host postgres:16 psql "$ADMIN_DSN" -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;
SELECT set_config('invoke.autor', 'vuelta_a_twilio', true);
UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/+{numero}@trunk'    WHERE internacional;
UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/{numero}@trunk'     WHERE clave IN ('gratuito', 'tarifado');
UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/+598{numero}@trunk' WHERE clave IN ('fijo', 'celular');
COMMIT;
SQL
```

**Comprobá:** tarda lo mismo que C2, alrededor de medio minuto, y dice `UPDATE 202`, `UPDATE 2`, `UPDATE 2` y `COMMIT`.

3. **El identificador y el archivo de valores.** En la Mac. Primero, qué cambió en el archivo desde el corte:

```bash
diff ~/invoke-despliegue.env.twilio ~/invoke-despliegue.env
```

**Comprobá:** solo difieren `INVOKE_CALLER_ID`, `TRUNK_HOST`, `TRUNK_IP` y `TRUNK_DOMINIO`. Si no muestra nada, no habías llegado a B5: seguí igual. Si hay algo más, se agregó después del corte: anotalo y volvé a ponerlo después de copiar.

```bash
cp ~/invoke-despliegue.env.twilio ~/invoke-despliegue.env
source ~/invoke-despliegue.env
gcloud run services update ari --region=$REGION --update-env-vars=INVOKE_CALLER_ID=$(cat ~/invoke-caller-id.twilio)
gcloud run services logs read ari --region=$REGION --limit=30
```

**Comprobá:** termina con `is serving 100 percent of traffic`, los logs dicen `conectado a ARI` y, en Observabilidad, la revisión anterior de `ari` dejó de latir, como en B5.

4. **Que ande.** Recargá **Administración → Telefonía** y hacé **Probar** en **Celular** y en **Fijo**, sin tocar la plantilla. **Comprobá:** suenan, y la cadena vuelve a decir `+598`. Recién entonces, reactivá los estudios que pausaste.

Los intentos del rato con Antel quedan contados. Para ver cuántos fueron, en la VM, con la hora del corte en lugar de `FECHA_Y_HORA` (por ejemplo, `2026-12-28 20:00-03`):

```bash
sudo docker run --rm --network host postgres:16 psql "$ADMIN_DSN" -c \
  "SELECT disp_tel, causa_fin, count(*) AS llamadas, count(DISTINCT caso_id) AS casos
   FROM invoke.llamada WHERE originada_en >= 'FECHA_Y_HORA' AND atendida_en IS NULL
   GROUP BY 1, 2 ORDER BY 3 DESC"
```
