# Monitoreo (C57)

Lo que Cloud Monitoring vigila de INVOKE 2 (R57.3 y R57.6). Lo crea la parte de monitoreo de
`docs/DESPLIEGUE - C54 a C59 mis números, CDR general, asignación, observabilidad y pruebas del cuestionario.md`
(o `docs/despliegue.md` en un despliegue de cero), que reemplaza las marcas antes de crear cada recurso:

| Marca | Qué va |
| --- | --- |
| `__PROYECTO__` | El id del proyecto |
| `__CHECK_ID__` | El id de la verificación de disponibilidad de `/api/salud/sistema` |
| `__URL_OBS__` | `https://PROYECTO.web.app/admin.html`, la pantalla de Observabilidad |

| Archivo | Qué es |
| --- | --- |
| `metrica-ari-caido.yaml` | Métrica basada en logs: las líneas «WebSocket ARI caído» de `ari` |
| `alerta-sistema-degradado.json` | La verificación de `/api/salud/sistema` falla dos minutos seguidos |
| `alerta-ari-desconectado.json` | Más de 5 «WebSocket ARI caído» en 5 minutos |
| `alerta-base-llena.json` | Disco de Cloud SQL > 80 % |
| `alerta-vm-caida.json` | La VM `pbx` o `turn` deja de reportar 5 minutos |
| `panel.json` | El panel «INVOKE: infraestructura»: VM, Cloud Run y Cloud SQL |

Las alertas llegan por correo a los canales de `ALERTAS_CORREOS` (P-C57b). La aplicación no lee nada
de Cloud Monitoring: la pantalla de Observabilidad sale de la base, y enlaza el panel por
`INVOKE_PANEL_MONITOREO_URL`.
