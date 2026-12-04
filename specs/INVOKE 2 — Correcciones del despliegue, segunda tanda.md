# INVOKE 2 — Correcciones del despliegue, segunda tanda

Dec 4, 2026 · @Equipos

Seis correcciones más, de terminar el despliegue y de probarlo: los pasos 12 a 14, que la primera tanda no había alcanzado. Continúan la numeración de **Correcciones del primer despliegue**, cuyas cuatro ya están implementadas.

La primera es la más peligrosa de las diez: **el paso 12.3 puede desplegar a otro proyecto de Google Cloud sin avisar**, y es lo que pasó en el despliegue real.

## De dónde salen

La primera tanda se escribió con el despliegue frenado en el paso 8. Destrabado eso, los pasos 9 a 14 sacaron seis cosas más. Verificado contra el repositorio en el commit `519fe50`: las cuatro anteriores están implementadas y ninguna de estas seis lo está.

| # | Qué | Dónde | Severidad |
| --- | --- | --- | --- |
| C5 | El despliegue de Functions y Hosting puede irse a otro proyecto de la organización, en silencio | `docs/despliegue.md`, paso 12.3 | Grave |
| C6 | `web/js/config.js` está versionado y sin excluir: los valores de producción pueden terminar en el repositorio | `web/js/config.js`, `.gitignore` | Molesto |
| C7 | Crear un usuario con clave corta devuelve «error interno» en lugar de decir qué pasó | `invoke/servicios/usuarios.py`, `web/js/admin.js` | Molesto |
| C8 | La pata de audio del puesto nunca se conecta: el dialplan no acepta puestos con id de un solo dígito | `infra/asterisk/extensions.conf` | Grave |
| C9 | El número se disca tal como vino en la muestra: con espacios no se arma ni el INVITE | `services/ari/main.py`, `0006` | Grave |
| C10 | A ps\_aors le falta la columna contact que Asterisk consulta: ERROR en cada recarga | `db/migrations/` | Molesto |

El patrón es distinto al de la primera tanda. Allá eran caminos que ninguna prueba recorría; C6 y C7 son **errores del usuario que el sistema no sabe rechazar a tiempo**, y terminan igual: algo falla lejos de donde se cometió el error, y entender qué pasó exige leer un log.

C5 es de otra categoría: no da error en absoluto. C8 y C9 son los urgentes — mientras no se apliquen, un encuestador no puede hacer una sola llamada — y van primero.

## C5 — El despliegue puede irse a otro proyecto

El paso 12.3 es este:

```bash
source ~/invoke-despliegue.env
python3.12 -m venv functions/venv
functions/venv/bin/pip install -r functions/requirements.txt
echo '{"projects":{"default":"'$PROYECTO'"}}' > .firebaserc

firebase deploy --only functions:invoke
firebase deploy --only hosting
```

Tres problemas encadenados:

- **No se verifica que `$PROYECTO` tenga valor.** Si la terminal es nueva, o el `source` falló, o alguna línea anterior cortó la ejecución, la variable queda vacía.
- **Con la variable vacía, el `.firebaserc` se escribe igual**, como `{"projects":{"default":""}}`. No da error.
- **Los dos `firebase deploy` no pasan `--project`.** Sin un destino válido en el `.firebaserc`, el CLI recurre al proyecto activo que tenga guardado de otro trabajo.

Qué pasó en el despliegue real: las dos primeras líneas fallaron — `python3.12` no estaba instalado — y el bloque siguió. El resultado fue este encabezado:

```
=== Deploying to 'draga-inn'...
```

Un proyecto ajeno, sin relación con INVOKE 2. El despliegue se abortó a mano al ver el nombre. Si el nombre se hubiera parecido al correcto, o si nadie hubiera estado mirando esa línea, las Functions de INVOKE 2 habrían quedado publicadas en otro proyecto — pisando lo que hubiera ahí con el mismo nombre.

**Lo que hay que construir:** que el paso falle fuerte y temprano en lugar de improvisar un destino.

- Un bloque de verificación al principio de 12.3 que corte si falta algo: `$PROYECTO` vacío, `python3.12` ausente, o `$PROYECTO` distinto del proyecto activo de `gcloud`.
- `--project "$PROYECTO"` explícito en **todos** los comandos de `firebase` del documento, no solo los dos de 12.3.
- Antes de desplegar, mostrar el destino y confirmarlo: el nombre del proyecto impreso en una línea propia.

Una forma, para fijar la idea:

```bash
source ~/invoke-despliegue.env
: "${PROYECTO:?falta PROYECTO: corré source ~/invoke-despliegue.env}"
command -v python3.12 >/dev/null || { echo "falta python3.12 (paso 0.2)" >&2; exit 1; }
[ "$(gcloud config get-value project 2>/dev/null)" = "$PROYECTO" ] \
  || { echo "gcloud apunta a otro proyecto" >&2; exit 1; }
echo "Desplegando a: $PROYECTO"
```

La construcción `${VAR:?mensaje}` es la pieza central: corta ahí mismo con un mensaje, en lugar de expandirse a cadena vacía.

**Criterios de aceptación:**

- [ ] Con `PROYECTO` sin definir, el paso 12.3 falla con un mensaje claro y no escribe el `.firebaserc` ni invoca a `firebase`.
- [ ] Con `gcloud` apuntando a otro proyecto, el paso falla y lo dice.
- [ ] Ningún comando `firebase` del documento depende del proyecto activo guardado en la máquina.
- [ ] El destino del despliegue aparece impreso antes de empezar.

## C6 — `config.js` está versionado y nada impide subirlo

`web/js/config.js` está en el repositorio con valores de ejemplo, el paso 12.1 pide editarlo con los de producción, y **no está en el `.gitignore`**. La única protección es una frase: «Este archivo es propio de cada entorno: no lo subas al repositorio con los valores de producción».

No es un problema de seguridad: la configuración de Firebase viaja al navegador y el `apiKey` no es secreto. El problema es que el repositorio deja de servir para otro entorno. El próximo que despliegue arranca con los valores de producción de este pegados, y el archivo aparece como modificado en cada `git status` de cualquiera que trabaje en la web.

**Lo que hay que construir** es el patrón habitual, que convierte la advertencia en un mecanismo:

- Renombrar el archivo versionado a `web/js/config.ejemplo.js`, con los valores de ejemplo actuales.
- Agregar `web/js/config.js` al `.gitignore`.
- El paso 12.1 arranca copiando uno sobre otro: `cp web/js/config.ejemplo.js web/js/config.js`, y después se edita la copia.
- `firebase.json` ya sube todo `web/`, así que el despliegue no cambia. Vale confirmar que el `ignore` de Hosting no excluya el `config.js` real y que sí excluya el de ejemplo.
- Que el paso 12.3 falle si `web/js/config.js` no existe o todavía tiene los valores de ejemplo. Desplegar una web con `apiKey: 'API_KEY'` produce una pantalla de inicio de sesión que no funciona y no dice por qué.

**Criterios de aceptación:**

- [ ] `git status` sale limpio después de editar `web/js/config.js` con valores reales.
- [ ] Un clon nuevo no trae valores de ningún entorno.
- [ ] El paso 12.3 se niega a desplegar si el archivo falta o conserva los valores de ejemplo.

## C7 — Una clave corta sale como «error interno»

Al crear el primer usuario desde **Administración → Usuarios**, con una clave inicial de menos de seis caracteres, la pantalla responde «error interno; quedó registrado». La causa real solo aparece en el log de Cloud Functions:

```
ValueError: Invalid password string. Password must be a string at least 6 characters long.
```

Es el mínimo que impone Firebase Auth. `usuarios.guardar` ya valida que haya correo, nombre y al menos un rol, y `_uid_firebase` ya devuelve un 400 claro cuando falta la clave — pero nadie mira el largo, así que la excepción sube hasta el manejador general y se convierte en un 500 genérico.

Dicho de otro modo: la validación existe y está incompleta. Un administrador apurado escribiendo cuatro caracteres tiene que pedirle a sistemas que lea un log para enterarse.

**Lo que hay que construir:**

- En `usuarios.guardar`, validar el largo junto con el resto, antes de tocar Firebase: clave presente y de al menos 6 caracteres, con un 400 que lo diga.
- En el formulario de `web/js/admin.js`, `minlength` en el campo y el mensaje antes de mandar nada.
- Conviene que el mínimo que muestra la interfaz sea más alto que el de Firebase — doce, por ejemplo — porque esa clave la usa una persona real para entrar al sistema. Si se decide subirlo, que el número esté escrito en un solo lugar.

Dos cosas que el mismo rastro deja confirmadas y conviene no volver a investigar: el permiso `roles/firebaseauth.admin` de la cuenta de Functions **funciona**, porque la llamada llegó hasta `create_user`; y **no quedó nada a medias en la base**, porque el alta en Firebase ocurre antes del `INSERT`.

**Criterios de aceptación:**

- [ ] Crear un usuario con clave de menos del mínimo devuelve 400 con un mensaje que nombra el requisito.
- [ ] El formulario no deja enviar una clave demasiado corta.
- [ ] Un test cubre el caso.

## C8 — El dialplan rechaza a los puestos de un solo dígito

El encuestador abre la estación, inicia sesión, y al pedir una llamada manual la pantalla responde «el audio del puesto no está conectado». No hay forma de hacer una encuesta. Afecta a todo puesto cuyo `participante_id` tenga un solo dígito: los nueve primeros usuarios del sistema, es decir todos los de un despliegue nuevo.

La pata permanente de audio (ADR-011) funciona así: el navegador llama a `sala-<participante_id>`, el dialplan la deja entrar a Stasis, `services/ari` emite `audio_conectado`, y recién ahí queda cargado `participante_estado.canal_audio`. `invoke/servicios/estacion.py` exige ese campo antes de originar nada:

```python
if not pe.get("canal_audio"):
    raise ErrorHttp(409, "el audio del puesto no está conectado")
```

El patrón del dialplan, en `infra/asterisk/extensions.conf`, es este:

```
exten => _sala-X.,1,NoOp(Puesto ${EXTEN:5})
 same => n,GotoIf($["${CHANNEL(endpoint)}" = "p${EXTEN:5}"]?ok:rechazo)
```

En Asterisk `X` es **exactamente un dígito** y `.` es **uno o más** caracteres adicionales. El patrón exige entonces al menos dos caracteres después de `sala-`: matchea `sala-12`, no matchea `sala-1`. Confirmado contra el PBX desplegado:

```
$ asterisk -rx "dialplan show sala-1@invoke-puesto"
There is no existence of sala-1@invoke-puesto extension
```

La llamada se rechaza sin llegar nunca a Stasis, nunca se emite `audio_conectado`, y el encuestador ve un mensaje que habla del audio cuando el problema está en el plan de marcación.

**Por qué no lo agarró ninguna prueba.** No hay ninguna que ejercite el dialplan: `invoke-puesto` aparece en el repositorio solo en el `.conf` y en la documentación. Y el laboratorio del Apéndice A crea sus puestos después de los usuarios de prueba, así que sus ids ya son de dos dígitos. Es el mismo hueco estructural que produjo C1 a C4: el laboratorio no recorre el camino de producción.

**Lo que hay que construir:**

- Cambiar el patrón a `_sala-.` en `infra/asterisk/extensions.conf`. Es un carácter. `${EXTEN:5}` sigue devolviendo lo mismo, y el control real lo sigue haciendo la línea siguiente: un endpoint `p7` que marque `sala-9` cae igual en `Hangup(21)`.
- Revisar `[invoke-entrante]`, que usa `_X.` y tiene el mismo defecto. Hoy no afecta a nada porque solo cuelga, pero conviene dejarlo consistente.
- Una prueba que cubra el patrón, con ids de uno, dos y tres dígitos.
- Que el laboratorio del Apéndice A levante al menos un puesto con id de un solo dígito, para que el camino quede recorrido.

**Criterios de aceptación:**

- [ ] `dialplan show sala-1@invoke-puesto` encuentra la extensión; también con ids de dos y tres dígitos.
- [ ] Un endpoint `p7` que marque `sala-9` sigue siendo rechazado con `Hangup(21)`.
- [ ] Una prueba automatizada cubre el patrón.
- [ ] El laboratorio corre con un puesto de id de un dígito y la encuesta manual funciona de punta a punta.

**Estado de la VM.** Para poder seguir probando, el `extensions.conf` de `/opt/invoke` en la VM `pbx` puede haberse corregido a mano antes de que esto se aplique. Al desplegar el cambio hay que confirmar que el archivo de la VM quede igual al del repositorio y no se pise con la versión vieja.

## C9 — El número se disca tal como está escrito en la muestra

Con C8 aplicado, la estación origina la llamada y el canal muere en el acto: «llamada terminada», 00:00, sin ningún código de respuesta que explique nada. La traza del PBX lo dice en una línea:

```
-- Called 598 99 980 5351@trunk
```

El número sale al trunk **con los espacios**. `598 99 980 5351@trunk` no es un destino SIP válido, así que pjsip ni siquiera llega a armar el INVITE. No hay 403 ni 404 de Twilio que mirar: la llamada nunca sale de la VM.

El recorrido es este. `invoke.telefono` guarda dos columnas: `numero`, el texto tal como vino en la muestra, y `numero_normalizado`, generada, que `invoke.normalizar_telefono` reduce al número nacional significativo uruguayo — solo dígitos, sin prefijo internacional y sin el 0. Esa función existe, está probada y se usa para lista negra, duplicados y equivalencias entre casos. Pero el camino de discado no la toca: `invoke.reservar_casos_pacer` escribe `'numero', t.numero` en los datos de `llamada_originada`, y `services/ari/main.py` hace `cfg.trunk.format(numero=d["numero"])` con ese valor crudo.

Dicho de otro modo: el sistema sabe normalizar teléfonos y no normaliza justo donde hace falta. Ninguna muestra con los teléfonos escritos como los escribe un cliente — con espacios, puntos, guiones o paréntesis — se puede discar.

**Confirmado contra Twilio.** Cargando el número a mano sin espacios, la llamada sí sale y el trunk la rechaza:

```
SIP/2.0 400 Invalid phone number
X-Twilio-Error: 32101 The called number is not correctly formatted.
```

El INVITE va a `sip:59824132543@...`: los dígitos correctos, sin el `+`. Twilio exige E.164 con el signo. O sea que el formato no se arregla solo sacando los espacios — el destino tiene que quedar normalizado de verdad.

Dos cosas que el mismo rastro deja confirmadas y conviene no volver a investigar: la **credencial del trunk funciona** — Twilio devuelve 407, Asterisk responde con el digest y el segundo INVITE pasa la autenticación — y el **caller ID sale bien formado**, como `+59899327314`. Lo único que falta es el prefijo del lado del destino.

**Por qué no lo agarró ninguna prueba.** El laboratorio del Apéndice A disca contra una PSTN simulada con `INVOKE_TRUNK='Local/{numero}@invoke-lab-pstn'`, y su muestra de prueba trae los números ya limpios. Un canal `Local/` acepta cualquier cosa como extensión, así que el formato nunca se ejerció.

**Lo que hay que construir.** La normalización no se duplica en Python: la regla 3 dice que las invariantes viven en la base.

- Que las funciones que emiten `llamada_originada` pongan `numero_normalizado` en los datos del evento, además de `numero`. Son `invoke.reservar_casos_pacer` y el camino de la llamada manual.
- Que `services/ari` disque ese campo. `numero` queda para mostrar en pantalla y en los reportes.
- Que `INVOKE_TRUNK` lleve el prefijo internacional, porque `normalizar_telefono` lo saca: `PJSIP/+598{numero}@trunk`. Es configuración, no código, y el paso 0.4 del documento de despliegue ya contempla el caso de los prefijos del proveedor.
- Decidir qué pasa con un teléfono que normaliza a algo no discable: vacío, demasiado corto, demasiado largo. Hoy se intenta igual y se gasta un intento. Debería resolverse al cargar la muestra, como un teléfono inválido, y no en el momento de llamar.

**Criterios de aceptación:**

- [ ] Un teléfono cargado como `099 123 456`, `+598 99 123 456` o `0059899123456` produce el mismo destino SIP.
- [ ] La traza muestra el destino sin espacios ni signos.
- [ ] Un test recorre el camino entero, de la muestra al string de discado, con números en varios formatos.
- [ ] Un teléfono que no normaliza a algo discable se rechaza al cargar la muestra y queda informado en el resumen de carga.
- [ ] El laboratorio del Apéndice A trae al menos un número con espacios en su muestra de prueba.

## C10 — `asterisk.ps_aors` no tiene la columna que Asterisk consulta

En la misma traza, cada vez que Asterisk enumera los AOR:

```
res_config_pgsql.c: Query Failed: SELECT * FROM asterisk.ps_aors WHERE contact != '' ORDER BY contact
Query Failed because: ERROR:  column "contact" does not exist
```

La migración `0005` crea `asterisk.ps_aors` con cuatro columnas y lo dice explícitamente: «solo las columnas que INVOKE usa; las demás toman el valor por defecto del template en `pjsip.conf`». El supuesto no se sostiene para `contact`: Asterisk no la lee como un atributo más del objeto, la usa en un `WHERE` para buscar los AOR con contacto estático. Si la columna no existe, la consulta entera falla.

Hoy no rompe nada visible. Los puestos registran dinámicamente y sus contactos no viven en esa tabla — `sorcery.conf` no mapea `contact` a realtime, así que van al almacén propio de Asterisk — y el trunk tiene su contacto fijo en `pjsip.conf`. Lo que deja es un ERROR en el log en cada recarga y en cada ciclo de qualify, y una trampa para el día en que alguien configure un AOR con contacto estático y no entienda por qué no se usa.

**Lo que hay que construir.** Una migración nueva — la `0005` no se edita, regla 4 — que agregue a `asterisk.ps_aors` las columnas que Asterisk 22 consulta, `contact` entre ellas. Y, de paso, la verificación que faltaba: comparar `ps_aors`, `ps_auths` y `ps_endpoints` contra el esquema realtime que espera Asterisk 22 y agregar toda columna que aparezca en un `WHERE`, no solo las que INVOKE escribe. Los GRANT nuevos van en el mismo cambio a `db/accesos_esperados.txt`.

**Criterios de aceptación:**

- [ ] `pjsip show aors` y una recarga del PBX no dejan ningún ERROR de `res_config_pgsql` en el log.
- [ ] `scripts/probar_pbx.py` verifica que el log quede limpio después de una recarga.
- [ ] `python scripts/verificar_accesos.py` pasa.

## Orden y una observación menor

1. **C8 y C9 primero.** Son los dos que bloquean: mientras no estén, no sale ninguna llamada y no se puede probar nada más.
2. **C5**, el único que puede hacer daño fuera del proyecto, y el único que no avisa.
3. **C6**, que comparte archivo con C5 — las dos verificaciones nuevas del 12.3 entran juntas.
4. **C7**, independiente de los demás.
5. **C10**, que no bloquea nada y puede ir junto con cualquiera de los anteriores.

La suite entera — `pytest -q`, `node --test tests/js/*.test.mjs` y `tsc -p .` — tiene que seguir verde.

### Menor: `python3.12` falla de forma críptica

El paso 0.2 ya pide Python 3.12 y da el comando para verificarlo, así que el documento está bien. Lo que no está bien es cómo falla cuando alguien se saltea esa verificación: en macOS no hay `python3.12`, la tentación es usar `python3` — que es el del sistema, bastante viejo — y el entorno virtual se crea sin chistar. El error aparece recién en el `pip install`, y dice esto:

```
ERROR: Could not find a version that satisfies the requirement firebase-functions==0.4.2
       (from versions: none)
```

Nada ahí menciona la versión de Python. La verificación de C5 ya cubre el caso — `command -v python3.12` — así que alcanza con dos renglones en el paso 0.2: cómo instalarlo en macOS (`brew install python@3.12`) y la advertencia de que `python3` **no** sirve como reemplazo.

### Para cuando se cierre

Al aplicar esto, el `docs/despliegue.md` queda con siete correcciones encima de la versión con la que se hizo el primer despliegue, más C8, C9 y C10, que tocan el dialplan, el discado y el esquema. Vale una línea en `docs/decisiones.md` diciendo que el documento fue recorrido de punta a punta una vez, en diciembre de 2026, y que de ahí salieron estas diez. Es la clase de dato que al próximo que lo lea le dice cuánta confianza tenerle.
