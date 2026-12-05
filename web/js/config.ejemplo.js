// Configuración pública del cliente web: EJEMPLO. La config de Firebase NO es secreta
// (identifica el proyecto); los secretos viven en Secret Manager, nunca acá.
//
// Cada entorno tiene su web/js/config.js, que NO está en el repositorio (.gitignore):
//   cp web/js/config.ejemplo.js web/js/config.js
// y se completa con los valores del paso 10.2 (docs/despliegue.md, paso 12.1). El
// despliegue (scripts/desplegar_web.sh) se niega a subir una copia con estos valores.
// En desarrollo local, sin config.js, scripts/servidor_local.py sirve este archivo.
window.INVOKE_CONFIG = window.INVOKE_CONFIG || {
  firebase: {
    apiKey: 'TU_API_KEY',
    authDomain: 'TU_PROYECTO.firebaseapp.com',
    projectId: 'TU_PROYECTO',
    appId: 'TU_APP_ID',
  },
  // URL del gateway de sala (Cloud Run). Vacío = mismo host (desarrollo local).
  salaWs: '',
  zonaHoraria: 'America/Montevideo',
};
