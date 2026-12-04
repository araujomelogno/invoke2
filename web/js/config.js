// Configuración pública del cliente web. La config de Firebase NO es secreta
// (identifica el proyecto); los secretos viven en Secret Manager, nunca acá.
// En cada entorno se completa este archivo en el despliegue (docs/despliegue.md, paso 12).
window.INVOKE_CONFIG = window.INVOKE_CONFIG || {
  firebase: {
    apiKey: 'AIzaSyDHV7LXtSmvff0-BNLpu5s_ZC2hJ2-M-sI',
    authDomain: 'invoke-equipos.firebaseapp.com',
    projectId: 'invoke-equipos',
    appId: '1:605757717290:web:6beb27e6dac73a8c1cfc53',
  },
  // URL del gateway de sala (Cloud Run). Vacío = mismo host (desarrollo local).
  salaWs: 'wss://sala-4vuzct3keq-rj.a.run.app/sala',
  zonaHoraria: 'America/Montevideo',
};
