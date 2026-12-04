# INVOKE 2 — Correcciones del primer despliegue

Dec 3, 2026 · @Equipos

Cuatro correcciones que salieron de desplegar INVOKE 2 de cero en Google Cloud siguiendo `docs/despliegue.md`. Dos impiden que el sistema arranque y dos rompen al copiar y pegar el documento. Las cuatro comparten una causa: **la prueba de laboratorio del apéndice A no ejercita el modo producción**, así que ninguna podía detectarse antes de un despliegue real.

## Cómo aparecieron

El 3 de diciembre de 2026 se desplegó INVOKE 2 de cero en el proyecto `invoke-equipos`, siguiendo `docs/despliegue.md` paso por paso. Los pasos 1 a 7 salieron sin novedad. El paso 8, el PBX, no arrancó, y de ahí salieron las dos correcciones de código. Las otras dos aparecieron antes, al copiar comandos del documento.

| # | Qué | Dónde | Severidad |
| --- | --- | --- | --- |
| C1 | `cargar_entorno.sh` devuelve 1 en modo producción: el servicio nunca arranca | `infra/asterisk/cargar_entorno.sh` | Bloqueante |
| C2 | El PBX no puede hablar TLS con Cloud SQL; hoy está resuelto bajando el cifrado | `infra/asterisk/`, `docs/despliegue.md` | Bloqueante, con solución provisoria aplicada |
| C3 | `read -rsp` no funciona en zsh, el shell por defecto de macOS | `docs/despliegue.md`, paso 3 | Molesto |
| C4 | Los marcadores `<…>` del documento se interpretan como redirección | `docs/despliegue.md`, pasos 0.4 y 8.3 | Molesto |

Ninguna de las cuatro era detectable antes, y por el mismo motivo: **la prueba de laboratorio del apéndice A corre siempre con `INVOKE_PBX_LABORATORIO=1`**, contra un Postgres local sin TLS y sin tocar el documento de despliegue. Es un buen laboratorio para lo que cubre, pero el camino de producción no lo recorre nadie hasta que alguien despliega. La sección de pruebas, más abajo, es tan importante como las correcciones.

Hay además un **bug de Asterisk, no de este repositorio**, que hizo que el diagnóstico de C2 llevara media hora en lugar de dos minutos. En `res/res_config_pgsql.c`, el error de conexión se registra así:

```c
ast_log(LOG_ERROR, "PostgreSQL RealTime: Failed to connect database %s on %s: %s\n",
        my_database, dbhost, PQresultErrorMessage(NULL));
```

`PQresultErrorMessage(NULL)` es el mensaje de error de un resultado de consulta, y recibe `NULL`: siempre devuelve cadena vacía. Correspondía `PQerrorMessage(pgsqlConn)`. El módulo es incapaz de decir por qué falló una conexión. Vale reportarlo río arriba, y mientras tanto queda como nota operativa: **cualquier problema de esa conexión se diagnostica desde el log de Cloud SQL, no desde el log de Asterisk**.

## C1 — El servicio del PBX no arranca nunca en producción

La última instrucción de `infra/asterisk/cargar_entorno.sh` es:

```bash
[[ "${INVOKE_PBX_LABORATORIO:-0}" == "1" ]] && echo "INVOKE_PBX_LABORATORIO=1"
```

En producción esa condición es falsa, la lista `&&` devuelve 1, y como no hay ninguna instrucción después, **el script entero sale con código 1**. `invoke-pbx.service` lo ejecuta como `ExecStartPre`, systemd lo toma como falla y nunca llega al `docker run`.

El archivo de entorno se escribe bien: el problema es solo el código de salida. En el laboratorio no pasa, porque ahí la condición es verdadera y el script sale 0. Reproducido y confirmado con un script equivalente.

El síntoma, para que quede buscable:

```
invoke-pbx.service: Control process exited, code=exited, status=1/FAILURE
```

**Arreglo:** reemplazar esa línea por un `if`, que además se lee mejor.

```bash
if [[ "${INVOKE_PBX_LABORATORIO:-0}" == "1" ]]; then
  echo "INVOKE_PBX_LABORATORIO=1"
fi
```

No alcanza con agregar `exit 0` al final: resuelve el síntoma y deja la trampa puesta para la próxima línea que alguien agregue.

**Criterios de aceptación:**

- [ ] `cargar_entorno.sh` sale con 0 en modo producción, con el archivo de entorno completo y correcto.
- [ ] Sale con 0 en modo laboratorio, y ahí el archivo incluye `INVOKE_PBX_LABORATORIO=1`.
- [ ] Un test automatizado cubre los dos modos y verifica el código de salida, no solo el contenido.

## C2 — El PBX no puede hablar TLS con Cloud SQL

Este es el que cambia el diseño, y hoy está tapado con una solución provisoria que baja la seguridad.

### Qué pasa

La instancia se crea con `--ssl-mode=ENCRYPTED_ONLY` (paso 4), así que rechaza conexiones sin cifrar. Asterisk no logra completar el TLS. El log de Cloud SQL lo muestra con precisión:

```
LOG:  could not accept SSL connection: EOF detected
FATAL:  pg_hba.conf rejects connection for host "10.10.0.10",
        user "asterisk_rt_login", database "invoke", no encryption
```

Van de a pares: libpq intenta TLS, el handshake muere con el cliente cortando la conexión, y reintenta en claro, que la base rechaza. Forzando `PGSSLMODE=require` desaparece el reintento en claro y quedan solo los `EOF detected` — o sea que el modo TLS se aplica bien y **lo que falla es el handshake desde dentro del proceso de Asterisk**.

Lo que está descartado, con evidencia:

- **No es la configuración.** El `res_pgsql.conf` renderizado tiene todos los valores correctos y la clave completa.
- **No son las credenciales ni la red.** La misma cadena de conexión, con `PGSSLMODE=require`, desde un contenedor `postgres:16` en la misma VM, conecta y responde.
- **No es que falte TLS en la biblioteca.** La libpq del contenedor del PBX enlaza `libssl.so.3`.
- **No se arregla con configuración de Asterisk.** `res_config_pgsql` lee ocho opciones de `[general]` — `dbuser`, `dbpass`, `dbhost`, `dbname`, `dbport`, `dbappname`, `dbsock` y `requirements` — y **ninguna es `sslmode`**. Arma la conexión con `PQconnectdb` sin incluir `sslmode`, así que el único control disponible es la variable de entorno `PGSSLMODE`.

La causa probable es un conflicto de inicialización de OpenSSL: Asterisk lo inicializa para sus propios TLS y DTLS, libpq lo usa dentro del mismo proceso, y se pisan. libpq expone `PQinitOpenSSL()` justo para que una aplicación avise que ya lo inicializó, y `res_config_pgsql` no la llama. No hace falta confirmar la causa exacta para resolverlo: la solución la esquiva por completo.

### Qué hay que construir

**Cloud SQL Auth Proxy en la VM del PBX.** Asterisk se conecta a `127.0.0.1` en claro — tráfico que nunca sale de la máquina — y el proxy hace el TLS contra Cloud SQL con la cuenta de servicio de la VM.

- Servicio systemd propio (`invoke-sqlproxy`), con el proxy escuchando en `127.0.0.1:5432`.
- `invoke-pbx.service` declara `After=` y `Requires=` sobre él: si el proxy no está, el PBX no arranca y lo dice.
- La plantilla `res_pgsql.conf` apunta a `127.0.0.1`, y el entorno lleva `PGSSLMODE=disable` con el comentario de por qué: el tramo es local y el cifrado lo pone el proxy.
- `cargar_entorno.sh` escribe `DB_HOST=127.0.0.1` para el PBX. **Ojo:** el resto del despliegue sigue usando la IP privada de la instancia; esto cambia solo para Asterisk.
- La cuenta de servicio `invoke-pbx` necesita `roles/cloudsql.client`, que hoy no tiene. Va en el paso 5.2 y en `db/accesos_esperados.txt` si corresponde.
- `docs/despliegue.md` gana el paso de instalación del proxy, antes del 8.4, y el paso 4 vuelve a dejar la instancia en `ENCRYPTED_ONLY`.

### La alternativa, y por qué no

Dejar la instancia en `ALLOW_UNENCRYPTED_AND_ENCRYPTED`, que es lo que está aplicado hoy para poder seguir desplegando. Funciona, y el riesgo real es bajo: la base solo tiene IP privada dentro de la VPC. Pero por ese tramo viajan los `ps_auths` con los hashes de las claves SIP de todos los puestos, y es exactamente la postura que el documento había elegido a propósito. Como provisorio está bien; como definitivo es una regresión silenciosa que nadie va a recordar en seis meses.

### Criterios de aceptación

- [ ] La instancia vuelve a `ENCRYPTED_ONLY` y `realtime show pgsql status` responde `Connected`.
- [ ] El log de Cloud SQL no vuelve a registrar `no encryption` ni `could not accept SSL connection` desde la IP del PBX.
- [ ] Con el proxy detenido, el PBX no arranca y el log dice por qué.
- [ ] Los puestos registran su endpoint SIP, que es lo que esta conexión habilita.

## C3 y C4 — Dos comandos del documento que rompen al pegarlos

Los dos son de `docs/despliegue.md` y los dos aparecen porque el documento asume un entorno que no es el de quien lo sigue.

### C3 — `read -rsp` no funciona en zsh

En el paso 3, la línea que carga la clave del trunk sin que quede en el historial:

```bash
read -rsp 'Clave del trunk: ' T && printf '%s' "$T" | gcloud secrets create TRUNK_CLAVE --data-file=-
```

En bash, `-p` muestra un prompt. **En zsh, `-p` significa leer del coproceso**, así que la línea falla. Y zsh es el shell por defecto de macOS desde hace años, que es desde donde se corren todos los comandos marcados «tu máquina». El síntoma es confuso: las seis líneas anteriores funcionan — usan `openssl`, no dependen del shell — y el secreto número siete simplemente no se crea.

**Arreglo:** separar el prompt de la lectura, que funciona igual en los dos shells.

```bash
printf 'Clave del trunk: ' >&2
read -rs T
printf '%s' "$T" | gcloud secrets create TRUNK_CLAVE --data-file=-
unset T; echo
```

Y agregar al paso 0.2 una línea diciendo que los comandos de «tu máquina» se prueban en bash y zsh. Es la clase de supuesto que conviene escribir.

Vale también una verificación después de cargar el secreto, porque un secreto vacío no da error hasta mucho después:

```bash
gcloud secrets versions access latest --secret=TRUNK_CLAVE | wc -c
```

### C4 — Los marcadores `<…>` se interpretan como redirección

En el paso 8.3:

```bash
-m <correo de sistemas>
```

Y en el 0.4, `git checkout <etiqueta o commit de la versión a desplegar>`. Pegados tal cual, el shell lee `<` como redirección de entrada y responde `No such file or directory`.

**Arreglo:** usar marcadores que no sean metacaracteres del shell — `TU_CORREO`, `ETIQUETA` — y decir una vez al principio del documento que las palabras en mayúsculas se reemplazan. En el caso del correo conviene ir más lejos y usar `$CORREO_SISTEMAS`, que ya está en el archivo de valores del paso 0.4; el único cuidado es que ese paso corre en la VM, donde esa variable no existe, así que hay que decir explícitamente que ahí va escrito el correo.

## La parte que importa: el modo producción no se prueba

Corregir las cuatro sin tocar esto deja el mismo agujero para el próximo despliegue. Las cuatro se podrían haber encontrado antes, y ninguna se encontró.

El laboratorio del apéndice A es bueno en lo que cubre: levanta un Asterisk real con la misma imagen y simula la red telefónica con canales `Local`. Pero corre siempre con `INVOKE_PBX_LABORATORIO=1` y contra un Postgres local sin TLS. Dos diferencias con producción, y de cada una salió un bloqueante.

| Qué no se ejercita | Qué se escapó |
| --- | --- |
| `cargar_entorno.sh` con `INVOKE_PBX_LABORATORIO` sin definir | C1: el servicio nunca arranca |
| Una base que exige TLS | C2: Asterisk no completa el handshake |
| Los comandos del documento de despliegue | C3 y C4 |

Tres agregados, de menor a mayor esfuerzo:

**Un test de `cargar_entorno.sh` en los dos modos.** Es el más barato y habría atrapado C1 solo. Verifica el código de salida y el contenido del archivo generado, con los secretos simulados.

**Que el laboratorio use un Postgres con TLS obligatorio.** Levantar el contenedor de Postgres con certificado y `hostssl` en su `pg_hba.conf` acerca el laboratorio a producción en la única dimensión que importó acá. Habría atrapado C2 en la primera corrida, sin desplegar nada.

**Un chequeo de los bloques de comandos del documento.** Más ambicioso y no hace falta que entre en este encargo, pero vale anotarlo: extraer los bloques `bash` de `docs/despliegue.md` y pasarlos por `bash -n` y `zsh -n` detecta C3 y C4 sin ejecutar nada.

Los dos primeros son P0 de este encargo. El tercero es una idea para cuando haya tiempo.

## Orden de trabajo y estado de la VM

1. **C1 con su test.** Es una línea y desbloquea el arranque limpio. Primero porque todo lo demás se verifica reiniciando el servicio.
2. **El Postgres con TLS en el laboratorio.** Antes de C2, no después: así el arreglo de C2 se valida contra una base que exige cifrado en lugar de validarse a mano en la VM.
3. **C2 completo**: proxy, servicio, dependencia, plantilla, permiso de la cuenta de servicio y el paso nuevo en `docs/despliegue.md`.
4. **C3 y C4**, que son solo documentación y no dependen de nada.

La suite entera — `pytest -q`, `node --test tests/js/*.test.mjs` y `tsc -p .` — tiene que seguir verde; hoy lo está, así que cualquier rojo es del cambio.

### Lo que hay que revertir en la VM desplegada

El despliegue siguió adelante con tres parches provisorios. Están puestos a mano y **no** en el repositorio, así que al aplicar este encargo hay que deshacerlos. Mientras tanto el sistema funciona.

| Qué se tocó | Estado hoy | Al aplicar el encargo |
| --- | --- | --- |
| `cargar_entorno.sh` | Tiene un `exit 0` agregado al final | Se saca: lo resuelve C1 |
| `cargar_entorno.sh` | Tiene una línea `PGSSLMODE=disable` | Queda, pero generada por el repositorio y apuntando al proxy |
| Instancia Cloud SQL | `ALLOW_UNENCRYPTED_AND_ENCRYPTED` | Vuelve a `ENCRYPTED_ONLY` |

El árbol de `/opt/invoke` en la VM quedó sucio respecto del tag. La reconciliación es:

```bash
sudo git -C /opt/invoke checkout infra/asterisk/cargar_entorno.sh
sudo git -C /opt/invoke pull
sudo git -C /opt/invoke checkout <ETIQUETA_NUEVA>
```

y después reconstruir la imagen y reiniciar, como indica la sección de mantenimiento del documento de despliegue.

### Para reportar río arriba

El bug de `PQresultErrorMessage(NULL)` en `res/res_config_pgsql.c` no es de este repositorio y no bloquea nada, pero conviene reportarlo al proyecto Asterisk: deja ciego el diagnóstico de cualquier falla de conexión a Postgres. Si alguien lo toma, el arreglo es cambiarlo por `PQerrorMessage(pgsqlConn)`.
