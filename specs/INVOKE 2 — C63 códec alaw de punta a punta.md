# C63 códec alaw de punta a punta

Dec 17, 2026 · @Equipos

## El problema no es de diseño: es una divergencia

La PBX en producción está ofreciendo ulaw antes que alaw, y eso contradice lo que dice el repositorio. No hay que decidir el orden de códecs: ya está decidido y escrito.

`infra/asterisk/pjsip.conf` configura el tronco así, con el comentario que lo justifica:

```
; ADR-004: G.711 (PCMA) extremo a extremo, para que Asterisk solo puentee.
disallow=all
allow=alaw,ulaw
```

Con esa configuración, el INVITE saliente debería ofrecer `m=audio <puerto> RTP/AVP 8 0 101`, con el 8 (PCMA, alaw) primero. La captura de la llamada real ofrece `0 8 101`, con el 0 (PCMU, ulaw) primero.

Los puestos siguen la misma regla por otro camino: la API escribe `ps_endpoints.allow` en cada inicio de sesión y solo habilita Opus para el participante que tenga `invoke.participante.opus_habilitado`. La pantalla de supervisión ya muestra cuáles transcodifican.

Entonces hay dos explicaciones posibles, y hay que distinguirlas antes de tocar nada:

1. El `pjsip.conf` que corre en la VM `pbx` no es el del repositorio. Quedó una copia vieja, anterior a ADR-004, o alguien lo editó a mano.
2. El archivo es el correcto, pero algo posterior reordena los códecs: la plantilla de discado, el endpoint del puesto que origina, o una variable de canal.

### Verificado en la VM: es la segunda

El 17 de diciembre se comprobó sobre la PBX en producción. El archivo que corre es el del repositorio:

```
$ sudo docker exec invoke-pbx grep -nE "^(disallow|allow)=" /etc/asterisk/pjsip.conf
38:disallow=all
39:allow=alaw,ulaw
```

Y Asterisk lo tiene cargado bien. Pero en la misma salida aparece la causa:

```
$ sudo docker exec invoke-pbx asterisk -rx "pjsip show endpoint trunk"
 allow                       : (alaw|ulaw)
 codec_prefs_outgoing_offer  : prefer:pending, operation:union, keep:all, transcode:allow
```

El `allow` está en el orden correcto, pero `codec_prefs_outgoing_offer` dice `prefer:pending`, que es el valor por defecto. Con `prefer:pending`, el orden de la oferta saliente **no sale del `allow` del endpoint**: sale de la topología que el núcleo le pasa al canal saliente. El `allow` solo decide qué códecs están permitidos, no en qué orden se ofrecen.

La documentación de Asterisk lo dice en estos términos: para una oferta saliente, `pending` es la lista que llega del núcleo y `configured` es “the one created from Bob’s endpoint allowed codecs list”, y agrega que “the defaults always prefer the pending topology”.

Entonces no hay archivo viejo ni edición a mano: la configuración expresa la intención de ADR-004 pero no la impone. Falta el parámetro que hace ganar el orden configurado.

## La evidencia

Viene de la captura SIP de la llamada `CA0d26c6423bac50311d2a0e95c7e32b62`, del 17 de diciembre a las 20:14 UTC, hacia `+59899980535`.

La oferta la hace nuestra PBX, en el INVITE que sale de `35.199.74.163`:

```
o=- 2027923644 2027923644 IN IP4 35.199.74.163
s=Asterisk
m=audio 15192 RTP/AVP 0 8 101
a=rtpmap:0 PCMU/8000
a=rtpmap:8 PCMA/8000
a=rtpmap:101 telephone-event/8000
```

El `s=Asterisk` y la IP pública confirman que ese SDP lo genera la PBX, no el proveedor. En SIP el que llama propone el orden de preferencia, así que el orden es nuestro.

Twilio responde en el `183 Session Progress` con la misma lista, `m=audio 11538 RTP/AVP 0 8 101`, en vez de elegir un solo códec. Es poco habitual, pero no cambia quién propuso qué.

### Lo que esta evidencia no prueba

No se puede afirmar qué códec terminó usándose. Eso se ve en los paquetes RTP, y la captura disponible llegó truncada en 8192 bytes y con los bytes binarios convertidos a UTF-8, así que solo sobrevivió el texto SIP. Para cerrar ese punto hace falta una captura completa, comprimida en `.gz` o `.zip` para que no se corrompa al subirla.

Tampoco tiene relación con el otro problema abierto de esa misma llamada: que después del `183` nunca llegó un `200 OK` y la llamada quedó clasificada como no contesta pese a que la persona atendió. Son dos cosas distintas y se tratan por separado.

## Objetivos

1. Que el INVITE saliente hacia el tronco ofrezca `8 0 101`, con alaw primero, en vez de `0 8 101`.
2. Que un puesto sin Opus habilitado negocie alaw y que Asterisk solo puentee, sin transcodificar, que es lo que ADR-004 ya decidió y hoy no se cumple.
3. Que lo que Equipos le declara a Isbel y a Antel sobre códecs sea verificable en una captura, y no quede desmentido en la primera prueba de interoperabilidad.
4. Que el orden de códecs quede impuesto por configuración y no dependa del valor por defecto de Asterisk, para que no vuelva a cambiar solo al actualizar de versión.

## Fuera de alcance

- **No se toca `allow`.** El conjunto de códecs permitidos ya es el correcto en el tronco y en los puestos. El problema es el orden, no el conjunto, y cambiar `allow` rompería las aserciones de `tests/test_base.py`.
- **No se le quita Opus a quien lo tiene habilitado.** Ese puesto sigue transcodificando, que es lo que ADR-004 previó como excepción visible, y la consola de supervisión lo sigue marcando.
- **No se resuelve el `200 OK` faltante.** La misma llamada que dio la evidencia tiene otro problema: el operador nunca contestó la señalización y quedó como no contesta pese a que la persona atendió. Eso es calidad de ruta del proveedor y se reclama, no se configura.
- **No se tocan las llamadas entrantes.** La Fase 1 las rechaza en el dialplan, así que los parámetros de oferta entrante del tronco quedan como están.
- **No se tocan señalización, rango RTP, ICE ni coturn.**
- **No se adelanta la migración al SBC de Isbel.** Este cambio sirve igual antes y después de migrar.

## Requisitos P0

**R63.1 — El tronco impone su orden en la oferta saliente.** En `infra/asterisk/pjsip.conf`, el endpoint `[trunk]` suma:

```
codec_prefs_outgoing_offer=prefer: configured, operation: union, keep: all, transcode: allow
```

`prefer: configured` hace que mande el orden de `allow` en vez del que trae el núcleo. `union` y `keep: all` mantienen ulaw al final de la lista, así que un proveedor que solo hable ulaw sigue conectando.

**R63.2 — Los puestos imponen su orden en la oferta que reciben del navegador.** Los endpoints de los puestos no están en el archivo: se leen de `asterisk.ps_endpoints` por realtime y los escribe `invoke/servicios/credenciales.py`. Esa tabla hoy no tiene columna para este parámetro, así que hace falta una migración nueva que la agregue con valor por omisión:

```sql
ALTER TABLE asterisk.ps_endpoints
  ADD COLUMN codec_prefs_incoming_offer text
  DEFAULT 'prefer: configured, operation: intersect, keep: all, transcode: allow';
```

Con valor por omisión en la columna, `credenciales.py` no cambia: su `INSERT` no nombra la columna y el valor entra solo. Las filas que ya existen se actualizan en la misma migración.

**R63.3 — Opus sigue ganando donde está habilitado.** `intersect` con `prefer: configured` respeta el orden de `allow` de cada puesto: `opus,alaw,ulaw` para el que lo tenga habilitado y `alaw,ulaw` para el resto. El comportamiento actual de los puestos con Opus no cambia.

**R63.4 — Nada de `keep: first`.** Dejar un solo códec en la lista haría fallar toda llamada con un par que no lo soporte. El objetivo es el orden, no la exclusividad.

**R63.5 — Sin secretos nuevos.** El cambio es configuración de códecs: no agrega variables de entorno ni toca Secret Manager.

## Requisitos P1 y consideraciones futuras

**R63.6 (P1) — Lista de códecs del tronco parametrizable.** Hoy `allow=alaw,ulaw` está escrito en el archivo. Pasarlo a variable de entorno, con `alaw,ulaw` por omisión, permitiría ajustarlo contra el SBC de Isbel sin reconstruir la imagen:

```
disallow=all
allow=${TRUNK_CODECS}
```

Sigue el mismo patrón que `TRUNK_HOST`, `TRUNK_IP` y `TRUNK_DOMINIO`, que ya se resuelven con `envsubst` en `cargar_entorno.sh`. No agrega secretos: la lista de códecs no lo es.

**R63.7 (P1) — Dejar rastro del códec negociado por llamada.** Hoy `invoke.calidad_red` registra el códec que ve el navegador y la consola de supervisión marca en vivo qué puestos transcodifican, pero no queda histórico de qué se negoció del lado del tronco. Sin eso, la única forma de saber si este cambio funcionó en producción es mirar capturas de a una.

Es lo que convertiría este pedido en algo medible: una consulta que diga qué proporción de las llamadas del día negoció alaw.

**P2 — Cuando entren las llamadas entrantes.** Si con Antel se habilitan entrantes, hay que revisar también `codec_prefs_incoming_offer` y `codec_prefs_outgoing_answer` del tronco. No entra ahora porque la Fase 1 las rechaza en el dialplan, pero conviene no diseñar nada que lo impida.

## Criterios de aceptación

Este pedido se verifica en el cable, no leyendo la configuración. La documentación de Asterisk no cubre cómo se arma la topología para un canal originado por ARI — su propio prefacio deja las operaciones de ARI fuera de lo documentado — así que el efecto del cambio hay que comprobarlo con una captura, no darlo por sentado.

**La oferta saliente lleva alaw primero.**

- Dado el tronco con `codec_prefs_outgoing_offer` configurado,
- cuando se origina una llamada desde un puesto en modo preview,
- entonces el INVITE saliente dice `m=audio <puerto> RTP/AVP 8 0 101`, con `a=rtpmap:8 PCMA/8000` antes de `a=rtpmap:0 PCMU/8000`.

**Un puesto sin Opus no transcodifica.**

- Dado un participante con `opus_habilitado` en falso,
- cuando está en una llamada conectada,
- entonces `core show channel` muestra el mismo formato de lectura y escritura en las dos patas, y la tarjeta del puesto en la consola de supervisión no dice «transcodifica».

**Un puesto con Opus no cambia de comportamiento.**

- Dado un participante con `opus_habilitado` en verdadero,
- cuando está en una llamada conectada,
- entonces negocia Opus igual que antes y la consola lo sigue marcando como transcodificando.

**Un par que solo habla ulaw sigue conectando.**

- Dado un proveedor o navegador que responde solo con PCMU,
- cuando contesta la oferta,
- entonces la llamada se establece y hay audio en las dos direcciones.

### Cómo comprobarlo

En la **VM** `pbx`, primero que el parámetro esté cargado:

```bash
sudo docker exec invoke-pbx asterisk -rx "pjsip show endpoint trunk" | grep -i codec_prefs
```

Después, con el registro SIP encendido, una llamada de prueba y el registro apagado enseguida, porque deja mucho ruido:

```bash
sudo docker exec invoke-pbx asterisk -rx "pjsip set logger on"
# hacer una llamada de prueba desde un puesto
sudo docker logs --tail 400 invoke-pbx | grep -B2 -A8 "m=audio"
sudo docker exec invoke-pbx asterisk -rx "pjsip set logger off"
```

## Riesgos

**La calidad de audio no cambia.** alaw y ulaw son las dos variantes de G.711, ambas a 64 kbps y con la misma inteligibilidad. El riesgo de este cambio no es sonoro: es de compatibilidad.

**El cambio en los puestos alcanza a todos a la vez.** La columna nueva en `asterisk.ps_endpoints` con valor por omisión aplica a todos los endpoints apenas Asterisk los relee. Conviene probar primero con un participante, cambiándole la fila a mano, antes de dejar el valor por omisión para todos.

**PCMA en el navegador.** Chrome y Firefox soportan PCMA, pero hasta ahora el orden lo proponía el navegador y a partir de este cambio lo impone Asterisk. Hay que probar la sala con los navegadores que usan los encuestadores, no solo con uno.

**El despliegue corta llamadas.** Reiniciar Asterisk para tomar el `pjsip.conf` nuevo termina todo lo que esté en curso. Necesita ventana sin operativo.

**Puede no alcanzar.** El riesgo real de este pedido es que `prefer: configured` no gobierne la oferta de un canal originado por ARI, que es un caso que la documentación de Asterisk no cubre. Si después del cambio la captura sigue mostrando `0 8 101`, el pedido no está cumplido y hay dos caminos de reserva: pasar los formatos explícitamente en el `POST /channels` de `services/ari`, o usar `keep: first` para dejar un solo códec, que es más rígido y requiere estar seguro de que el proveedor habla alaw. Conviene reservar tiempo para esa segunda vuelta en vez de darla por descartada.

## Despliegue

Qué cambia:

| Archivo | Cambio |
| --- | --- |
| `infra/asterisk/pjsip.conf` | `codec_prefs_outgoing_offer` en el endpoint `[trunk]` |
| `db/migrations/00NN_orden_de_codecs.sql` | columna nueva en `asterisk.ps_endpoints` con valor por omisión, y actualización de las filas existentes |
| `docs/DESPLIEGUE - C63 orden de códecs alaw.md` | guía nueva, regla 14 |
| `tests/test_despliegue_doc.py` | la guía se suma a `GUIAS` |
| `scripts/verificar_despliegues.py` | la guía se suma a `GUIAS`, con la migración y el commit de la imagen de la PBX como marcas |
| `docs/despliegue.md` | enlaza la guía |
| `tests/test_base.py` | aserción de que la columna nueva existe y trae su valor por omisión |

Orden de ejecución: primero la migración, que es aditiva y no rompe la imagen vieja, y después reconstruir la imagen de la PBX y reiniciar Asterisk. No hay cambios en Cloud Run: `ari`, `pacer`, `sala` y `descargas` quedan igual.

Los puestos no necesitan reinicio: sus endpoints se leen de Postgres por realtime y toman el valor nuevo en la próxima búsqueda. El tronco sí, porque vive en el archivo.

Volver atrás es desplegar la imagen anterior de la PBX. La columna queda: es aditiva, no molesta, y la regla 4 impide editar una migración aplicada.

No tiene costo recurrente. No agrega servicios, imágenes ni almacenamiento: lo único que cuesta es la ventana sin llamadas para reiniciar.

## Preguntas abiertas

**P-C63a — ¿Antes o después de migrar a Antel?** El cambio sirve igual en los dos casos. Hacerlo antes permite llegar a la prueba de interoperabilidad con el SBC de Isbel ofreciendo lo que se declaró por escrito. Decide Equipos.

**P-C63b — ¿Entra R63.6, la lista de códecs parametrizable?** Es poco trabajo y ahorra una reconstrucción de imagen durante la migración, pero no es necesaria para cumplir el objetivo. Decide Equipos.

**P-C63c — ¿Entra R63.7, el rastro del códec por llamada?** Sin eso, la única verificación posible es por captura, de a una llamada. Con eso se puede medir en producción qué proporción negoció alaw. Puede ir en este pedido o en uno propio. Decide Equipos.

**P-C63d — ¿Qué se hace con el correo a Isbel?** Está redactado y dice que Equipos trabaja con alaw de punta a punta, que hoy no es cierto. Las opciones son mandarlo después de aplicar este cambio, o corregir esa línea y mandarlo ahora. Es la única pregunta que bloquea algo con fecha.

**P-C63e — ¿Qué navegadores usan los encuestadores?** Define el alcance de la prueba de la sala. Responde campo.
