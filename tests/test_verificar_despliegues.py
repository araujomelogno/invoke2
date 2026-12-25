"""scripts/verificar_despliegues.py: qué guías de docs/ están aplicadas en un entorno.

El registro GUIAS tiene que seguir al repositorio: cada guía está, cada migración pertenece a una
sola guía, cada ruta y cada marca existen en el código, y cada commit pedido toca el servicio. La
lógica se prueba con un entorno falso, sin gcloud ni red.
"""
from __future__ import annotations

import pathlib
import re
import subprocess

import pytest
import verificar_despliegues as vd

RAIZ = pathlib.Path(__file__).resolve().parent.parent
DOCS = RAIZ / "docs"


def _controles(tipo):
    return [(g, c) for g in vd.GUIAS for c in g.controles if isinstance(c, tipo)]


# ─────────────────────────── el registro sigue al repositorio ───────────────────────────

def test_cada_guia_de_docs_esta_en_el_registro():
    en_docs = {p.name for p in DOCS.glob("DESPLIEGUE - *.md")} | {p.name for p in DOCS.glob("aplicar-correcciones-*.md")}
    en_docs.add("despliegue.md")
    registradas = {g.archivo for g in vd.GUIAS}
    assert en_docs - registradas == set(), "guía nueva sin sumar a GUIAS en scripts/verificar_despliegues.py"
    assert registradas - en_docs == set(), "GUIAS nombra un archivo que no está en docs/"
    assert len(registradas) == len(vd.GUIAS)


def test_cada_guia_comprueba_algo():
    for g in vd.GUIAS:
        assert g.controles, g.archivo


def test_cada_migracion_pertenece_a_una_sola_guia():
    todas = sorted(p.name for p in (RAIZ / "db" / "migrations").glob("*.sql"))
    vistas: dict[str, str] = {}
    for g, c in _controles(vd.Migraciones):
        assert c.nombres, f"{g.archivo}: ninguna migración con esos números"
        for n in c.nombres:
            assert n not in vistas, f"{n} está en {vistas[n]} y en {g.archivo}"
            vistas[n] = g.archivo
    assert sorted(vistas) == todas, "migración nueva sin guía en GUIAS: " + ", ".join(sorted(set(todas) - set(vistas)))


def test_las_guias_van_en_el_orden_de_sus_migraciones():
    """El script sugiere seguir las ✘ de arriba abajo: el orden de GUIAS tiene que ser el de aplicación."""
    primeras = [c.nombres[0] for _, c in _controles(vd.Migraciones)]
    assert primeras == sorted(primeras)


def test_cada_ruta_existe_y_pide_sesion():
    from invoke.api import app
    for g, c in _controles(vd.Ruta):
        coinciden = [r for r in app.rutas if r.metodo == c.metodo and r.patron.match(c.ruta)]
        assert coinciden, f"{g.archivo}: {c.metodo} {c.ruta} no existe en invoke/api.py"
        if c.ruta == "/api/salud":
            assert coinciden[0].publica
        else:
            assert not coinciden[0].publica, f"{c.ruta} es pública: sin sesión no respondería 401"


def test_sin_sesion_las_rutas_responden_401_y_una_inexistente_404():
    from invoke.api import app
    from invoke.enrutador import Peticion
    for _, c in _controles(vd.Ruta):
        if c.ruta == "/api/salud":
            continue
        r = app.despachar(Peticion(metodo=c.metodo, ruta=c.ruta))
        assert r.estado == 401, (c.ruta, r.estado)
    r = app.despachar(Peticion(metodo="GET", ruta="/api/no-existe-esta-ruta"))
    assert r.estado == 404


def test_cada_funcion_aparte_esta_declarada():
    main = (RAIZ / "functions" / "main.py").read_text()
    for g, c in _controles(vd.Funcion):
        assert f"def {c.nombre}(" in main, f"{g.archivo}: functions/main.py no declara {c.nombre}"
    assert f'"region": "{vd.REGION_FUNCIONES}"' in (RAIZ / "firebase.json").read_text()


def test_cada_marca_esta_en_la_web():
    for g, c in _controles(vd.Web):
        archivo = RAIZ / "web" / "js" / c.archivo
        assert archivo.exists(), f"{g.archivo}: falta web/js/{c.archivo}"
        assert c.marca in archivo.read_text(), f"{g.archivo}: web/js/{c.archivo} ya no tiene «{c.marca}»"


def test_la_variable_de_functions_esta_en_el_ejemplo_o_la_guia():
    for g, c in _controles(vd.Recurso):
        if c.tipo == "variable":
            assert c.nombre in (DOCS / g.archivo).read_text(), (g.archivo, c.nombre)


def test_cada_restriccion_validada_la_agrega_una_migracion_de_su_guia_not_valid():
    """Validada mira un CHECK que una migración de la misma guía agregó NOT VALID: si no, no hay nada que validar."""
    for g, c in _controles(vd.Validada):
        assert vd.IDENTIFICADOR_CALIFICADO.fullmatch(c.tabla) and vd.IDENTIFICADOR.fullmatch(c.restriccion), c
        migraciones = [m for m in g.controles if isinstance(m, vd.Migraciones)]
        textos = [(RAIZ / "db" / "migrations" / n).read_text() for m in migraciones for n in m.nombres]
        patron = re.compile(rf"ALTER TABLE {re.escape(c.tabla)} ADD CONSTRAINT {c.restriccion}\b.*?NOT VALID;", re.S)
        assert any(patron.search(t) for t in textos), f"{g.archivo}: ninguna migración agrega {c.restriccion} NOT VALID"


def _clon_completo() -> bool:
    r = subprocess.run(["git", "-C", str(RAIZ), "rev-parse", "--is-shallow-repository"], capture_output=True, text=True, check=False)
    return r.returncode == 0 and r.stdout.strip() == "false"


@pytest.mark.skipif(not _clon_completo(), reason="clon superficial: faltan los commits viejos")
def test_cada_commit_pedido_existe_y_toca_el_servicio():
    for g, c in _controles(vd.Imagen):
        assert len(c.commit) == 40, f"{g.archivo}: el commit va completo"
        assert subprocess.run(["git", "-C", str(RAIZ), "cat-file", "-e", f"{c.commit}^{{commit}}"], check=False).returncode == 0
        tocados = subprocess.run(["git", "-C", str(RAIZ), "show", "--name-only", "--format=", c.commit],
                                 capture_output=True, text=True, check=True).stdout.split()
        imagen = {"ari", "pacer", "sala", "descargas"}
        propios = [t for t in tocados if t.startswith((f"services/{c.nombre}/", "invoke/", "schemas/", "infra/"))]
        assert c.nombre in imagen and propios, f"{g.archivo}: {c.commit[:7]} no cambia nada de la imagen de {c.nombre}"


# ─────────────────────────── la lógica, con un entorno falso ───────────────────────────

class Falso(vd.Entorno):
    def __init__(self, base=True):
        super().__init__("invoke-prueba", "southamerica-east1", "southamerica-east1-a", base=base)
        self.migraciones = {p.name for p in (RAIZ / "db" / "migrations").glob("*.sql")}
        self.etiquetas = {}              # (nombre, trabajo) → etiqueta; si falta, la última
        self.desconocidas = set()        # etiquetas que no son commits del repositorio
        self.viejas = set()              # etiquetas anteriores a todo
        self.codigos = {}                # url → código
        self.sin_marca = set()           # archivos de web/js sin la marca nueva
        self.recursos_faltan = set()
        self.falla_base = None
        self.pbx_viejo = False           # el Asterisk de la VM sin la configuración nueva
        self.sin_validar = set()         # (tabla, restricción) que siguen NOT VALID
        self.restricciones_faltan = set()

    def migraciones_aplicadas(self):
        if self.falla_base:
            raise RuntimeError(self.falla_base)
        return set(self.migraciones)

    def imagen(self, nombre, trabajo):
        return self.etiquetas.get((nombre, trabajo), "ultima")

    def es_commit(self, ref):
        return ref not in self.desconocidas

    def contiene(self, etiqueta, commit):
        return etiqueta not in self.viejas

    def http(self, metodo, url):
        if url in self.codigos:
            return self.codigos[url], ""
        if url.endswith("/api/salud"):
            return 200, '{"ok": true}'
        if "/js/" in url:
            archivo = url.rsplit("/", 1)[-1]
            if archivo in self.sin_marca:
                return 200, "// versión anterior"
            return 200, (RAIZ / "web" / "js" / archivo).read_text()
        return 401, ""

    def existe(self, tipo, nombre):
        return (tipo, nombre) not in self.recursos_faltan

    def validada(self, tabla, restriccion):
        if self.falla_base:
            raise RuntimeError(self.falla_base)
        if (tabla, restriccion) in self.restricciones_faltan:
            return None
        return (tabla, restriccion) not in self.sin_validar

    def pbx(self, orden):
        if self.pbx_viejo:
            return " codec_prefs_outgoing_offer : prefer:pending, operation:union, keep:all, transcode:allow\n"
        return "\n".join(c.marca for _, c in _controles(vd.Pbx) if c.orden == orden)


def _correr(ent):
    lineas: list[str] = []
    codigo = vd.verificar(ent, salida=lineas.append)
    return codigo, "\n".join(lineas)


def _linea(texto, archivo):
    return next(l for l in texto.splitlines() if archivo in l)


def test_todo_aplicado_sale_0():
    codigo, texto = _correr(Falso())
    assert codigo == 0, texto
    assert "✘" not in texto and "?" not in texto.replace("¿", "")
    assert "a mano" in _linea(texto, "aplicar-correcciones-primer-despliegue.md")


def test_una_migracion_sin_aplicar_marca_su_guia():
    ent = Falso()
    ultima = next((RAIZ / "db" / "migrations").glob("0028_*.sql")).name
    ent.migraciones.discard(ultima)
    codigo, texto = _correr(ent)
    assert codigo == 1
    assert "FALTA" in _linea(texto, "C34 a C53")
    assert ultima in texto
    assert "FALTA" not in _linea(texto, "C24 a C33")


def test_una_imagen_anterior_marca_su_guia():
    ent = Falso()
    ent.etiquetas[("pacer", False)] = "vieja"
    ent.viejas.add("vieja")
    codigo, texto = _correr(ent)
    assert codigo == 1
    assert "FALTA" in _linea(texto, "pacer predictivo")
    assert "la imagen es de vieja" in texto
    assert "FALTA" not in _linea(texto, "C34 a C53")


def test_un_trabajo_que_no_existe():
    ent = Falso()
    ent.etiquetas[("descargas", True)] = None
    ent.recursos_faltan.add(("trabajo", "descargas"))
    codigo, texto = _correr(ent)
    assert codigo == 1
    assert "el trabajo descargas no existe" in texto
    assert "FALTA" in _linea(texto, "C17 a C20")


def test_una_ruta_404_es_functions_viejo():
    ent = Falso()
    ent.codigos["https://invoke-prueba.web.app/api/libreria"] = 404
    codigo, texto = _correr(ent)
    assert codigo == 1
    assert "FALTA" in _linea(texto, "C34 a C53")
    assert "Functions está en una versión anterior" in texto


def test_la_funcion_aparte_se_llama_directo_en_su_region():
    ent = Falso()
    ent.codigos["https://southamerica-east1-invoke-prueba.cloudfunctions.net/armar_desde_word?estudio=1"] = 404
    codigo, texto = _correr(ent)
    assert codigo == 1
    assert "función armar_desde_word" in texto


def test_hosting_sin_la_marca():
    ent = Falso()
    ent.sin_marca.add("acciones.js")
    codigo, texto = _correr(ent)
    assert codigo == 1
    assert "FALTA" in _linea(texto, "C24 a C33")
    assert "Hosting está en una versión anterior" in texto


def test_un_secreto_que_falta():
    ent = Falso()
    ent.recursos_faltan.add(("secreto", "ANTHROPIC_API_KEY"))
    codigo, texto = _correr(ent)
    assert codigo == 1
    assert "secreto ANTHROPIC_API_KEY" in texto


def test_el_bucket_lleva_el_proyecto():
    ent = Falso()
    ent.recursos_faltan.add(("bucket", "invoke-prueba-descargas"))
    codigo, texto = _correr(ent)
    assert codigo == 1
    assert "bucket invoke-prueba-descargas" in texto


def test_una_etiqueta_desconocida_no_se_puede_comprobar():
    ent = Falso()
    ent.etiquetas[("ari", False)] = "abc1234"
    ent.desconocidas.add("abc1234")
    codigo, texto = _correr(ent)
    assert codigo == 2, texto
    assert "corré git fetch" in texto


def test_falta_tiene_prioridad_sobre_no_se_pudo_comprobar():
    ent = Falso()
    ent.etiquetas[("ari", False)] = "abc1234"
    ent.desconocidas.add("abc1234")
    ent.codigos["https://invoke-prueba.web.app/api/libreria"] = 404
    assert _correr(ent)[0] == 1


def test_sin_base_no_entra_a_la_vm():
    ent = Falso(base=False)
    ent.falla_base = "no debería llamarse"
    codigo, texto = _correr(ent)
    assert codigo == 2
    assert "--sin-base" in texto
    assert "no debería llamarse" not in texto


def test_la_base_se_consulta_una_sola_vez_y_su_error_se_informa():
    ent = Falso()
    llamadas = []

    def contar():
        llamadas.append(1)
        raise RuntimeError("la consulta en la VM pbx falló: timeout")
    ent.migraciones_aplicadas = contar
    codigo, texto = _correr(ent)
    assert len(llamadas) == 1
    assert codigo == 2
    assert "timeout" in texto


def test_una_excepcion_en_un_control_no_corta_los_demas():
    ent = Falso()

    def rompe(nombre, trabajo):
        raise OSError("gcloud no está instalado")
    ent.imagen = rompe
    codigo, texto = _correr(ent)
    assert codigo == 2
    assert "gcloud no está instalado" in texto
    assert "aplicada" in _linea(texto, "tablero de operativos")


def test_un_pbx_sin_reiniciar_marca_su_guia():
    ent = Falso()
    ent.pbx_viejo = True
    codigo, texto = _correr(ent)
    assert codigo == 1
    assert "FALTA" in _linea(texto, "C63 orden de códecs")
    assert "imagen anterior" in texto
    assert "FALTA" not in _linea(texto, "C60 a C62")


def test_un_pbx_que_no_responde_no_es_falta():
    ent = Falso()
    ent.pbx = lambda orden: ""
    codigo, texto = _correr(ent)
    assert codigo == 2
    assert "no respondió" in texto


def test_sin_base_tampoco_entra_al_pbx():
    ent = Falso(base=False)

    def no(orden):
        raise AssertionError("no debería llamarse")
    ent.pbx = no
    assert "--sin-base" in _linea(_correr(ent)[1], "PBX con")


def test_un_check_sin_validar_marca_su_guia():
    ent = Falso()
    ent.sin_validar.add(("invoke.evento", "evento_tipo_check"))
    codigo, texto = _correr(ent)
    assert codigo == 1
    assert "FALTA" in _linea(texto, "C90 a C99")
    assert "restricción evento_tipo_check de invoke.evento validada" in texto
    assert "falta el VALIDATE CONSTRAINT de la guía" in texto
    assert "FALTA" not in _linea(texto, "C81 a C89")


def test_un_check_que_no_existe_es_la_migracion_sin_aplicar():
    ent = Falso()
    ent.restricciones_faltan.add(("invoke.evento", "evento_tipo_check"))
    codigo, texto = _correr(ent)
    assert codigo == 1
    assert "la restricción no existe: falta la migración" in texto


def test_sin_base_no_consulta_la_restriccion():
    ent = Falso(base=False)

    def no(tabla, restriccion):
        raise AssertionError("no debería llamarse")
    ent.validada = no
    assert "--sin-base" in _linea(_correr(ent)[1], "evento_tipo_check")


def test_un_error_al_consultar_la_restriccion_no_es_falta():
    ent = Falso()
    ent.validada = lambda tabla, restriccion: (_ for _ in ()).throw(RuntimeError("la consulta en la VM pbx falló: timeout"))
    codigo, texto = _correr(ent)
    assert codigo == 2
    assert "?" in _linea(texto, "C90 a C99") and "timeout" in texto


def test_cada_marca_del_pbx_esta_en_su_configuracion():
    # Asterisk la muestra sin los espacios después de «:»: se compara sin espacios contra infra/asterisk.
    conf = "".join(f.read_text() for f in (RAIZ / "infra" / "asterisk").glob("*.conf")).replace(" ", "")
    for g, c in _controles(vd.Pbx):
        assert c.marca.replace(" ", "") in conf, f"{g.archivo}: «{c.marca}» no está en infra/asterisk"
        assert re.fullmatch(r"[a-z ]+", c.orden), f"{g.archivo}: la orden va tal cual a la CLI de Asterisk"


# ─────────────────────────── el entorno real, sin salir de la máquina ───────────────────────────

class Grabador(vd.Entorno):
    def __init__(self, respuestas):
        super().__init__("invoke-prueba", "southamerica-east1", "southamerica-east1-a")
        self.respuestas = respuestas
        self.llamadas = []

    def correr(self, *args, entrada=None, timeout=120):
        self.llamadas.append((args, entrada))
        for clave, (codigo, salida) in self.respuestas.items():
            if clave in args:
                return subprocess.CompletedProcess(args, codigo, salida, "error simulado")
        return subprocess.CompletedProcess(args, 1, "", "sin respuesta")


def test_la_clave_de_la_base_viaja_por_la_entrada_y_no_en_los_argumentos():
    ent = Grabador({"describe": (0, "10.1.2.3\n"), "access": (0, "clave-secreta"),
                    "ssh": (0, "0001_esquema.sql\n0002_x.sql\n")})
    assert ent.migraciones_aplicadas() == {"0001_esquema.sql", "0002_x.sql"}
    args, entrada = ent.llamadas[-1]
    assert "ssh" in args and "--tunnel-through-iap" in args
    assert entrada == "clave-secreta\n"
    assert all("clave-secreta" not in a for a in args)
    comando = args[args.index("--command") + 1]
    assert "10.1.2.3" in comando and "invoke_meta.migracion" in comando


@pytest.mark.parametrize("salida,esperado", [("t\n", True), ("f\n", False), ("", None)])
def test_la_restriccion_se_consulta_en_la_vm_por_su_nombre(salida, esperado):
    ent = Grabador({"describe": (0, "10.1.2.3\n"), "access": (0, "clave-secreta"), "ssh": (0, salida)})
    assert ent.validada("invoke.evento", "evento_tipo_check") is esperado
    args, entrada = ent.llamadas[-1]
    assert entrada == "clave-secreta\n" and all("clave-secreta" not in a for a in args)
    comando = args[args.index("--command") + 1]
    assert "pg_constraint" in comando and "convalidated" in comando
    assert "invoke.evento" in comando and "evento_tipo_check" in comando


@pytest.mark.parametrize("tabla,restriccion", [("evento", "evento_tipo_check"), ("invoke.evento", "x'; DROP TABLE y; --"),
                                               ('invoke."Evento"', "c"), ("invoke.evento", "$(rm -rf /)")])
def test_un_nombre_raro_no_llega_a_la_consulta(tabla, restriccion):
    ent = Grabador({"describe": (0, "10.1.2.3\n"), "access": (0, "x")})
    with pytest.raises(ValueError):
        ent.validada(tabla, restriccion)
    assert ent.llamadas == []


def test_una_consulta_con_comillas_dobles_no_sale():
    ent = Grabador({"describe": (0, "10.1.2.3\n"), "access": (0, "x")})
    with pytest.raises(ValueError):
        ent.consultar_base('SELECT "x"')
    assert ent.llamadas == []


def test_la_orden_del_pbx_va_entre_comillas_por_ssh():
    ent = Grabador({"ssh": (0, " codec_prefs_outgoing_offer : prefer:configured, operation:union\n")})
    assert "prefer:configured" in ent.pbx("pjsip show endpoint trunk")
    args, entrada = ent.llamadas[-1]
    assert "--tunnel-through-iap" in args and entrada is None
    assert args[args.index("--command") + 1] == "sudo docker exec invoke-pbx asterisk -rx 'pjsip show endpoint trunk'"


def test_una_ip_rara_no_llega_al_comando_remoto():
    ent = Grabador({"describe": (0, "1.2.3.4; rm -rf /\n"), "access": (0, "x")})
    with pytest.raises(ValueError):
        ent.migraciones_aplicadas()
    assert not any("ssh" in a for a, _ in ent.llamadas)


def test_la_etiqueta_sale_de_la_imagen():
    ent = Grabador({"services": (0, "southamerica-east1-docker.pkg.dev/p/invoke/pacer:8658be2\n")})
    assert ent.imagen("pacer", False) == "8658be2"
    assert ent.imagen("pacer", False) == "8658be2"
    assert len(ent.llamadas) == 1, "se consulta una vez por servicio"
    ent2 = Grabador({})
    ent2.correr = lambda *args, entrada=None, timeout=120: subprocess.CompletedProcess(
        args, 1, "", "ERROR: (gcloud.run.jobs.describe) NOT_FOUND: Resource 'descargas' was not found")
    assert ent2.imagen("descargas", True) is None


def test_sin_variables_de_entorno_no_hace_nada(monkeypatch, capsys):
    for v in ("PROYECTO", "REGION", "ZONA"):
        monkeypatch.delenv(v, raising=False)
    assert vd.main([]) == 2
    assert "source ~/invoke-despliegue.env" in capsys.readouterr().err


def test_gcloud_sin_sesion_no_es_falta():
    """Un error de gcloud que no es «no existe» (sin sesión, sin permiso) no puede dar un pendiente falso."""
    ent = Grabador({})

    def correr(*args, entrada=None, timeout=120):
        return subprocess.CompletedProcess(args, 1, "", "ERROR: (gcloud.run.services.describe) UNAUTHENTICATED: x")
    ent.correr = correr
    with pytest.raises(RuntimeError, match="UNAUTHENTICATED"):
        ent.imagen("ari", False)
    with pytest.raises(RuntimeError, match="UNAUTHENTICATED"):
        ent.existe("secreto", "ANTHROPIC_API_KEY")
    r = vd.comprobar(vd.Imagen("ari", "0" * 40), ent, {})
    assert r.estado == vd.ERROR and "UNAUTHENTICATED" in r.detalle


@pytest.mark.parametrize("error", [
    "ERROR: (gcloud.run.services.describe) Cannot find service [ari] in region [southamerica-east1].",
    "ERROR: (gcloud.secrets.describe) NOT_FOUND: Secret [projects/1/secrets/X] not found or has no versions.",
    "ERROR: (gcloud.storage.buckets.describe) gs://x-descargas not found: 404.",
])
def test_gcloud_no_existe_es_falta(error):
    ent = Grabador({})
    ent.correr = lambda *args, entrada=None, timeout=120: subprocess.CompletedProcess(args, 1, "", error)
    assert ent.imagen("ari", False) is None
    assert ent.existe("bucket", "x-descargas") is False


def test_sin_sesion_de_gcloud_no_sigue(monkeypatch, capsys):
    monkeypatch.setenv("PROYECTO", "invoke-prueba")
    monkeypatch.setenv("REGION", "southamerica-east1")
    monkeypatch.setenv("ZONA", "southamerica-east1-a")
    monkeypatch.setattr(vd.Entorno, "sesion", lambda self: "No credentialed accounts.")
    monkeypatch.setattr(vd, "verificar", lambda *a, **k: pytest.fail("no debería verificar"))
    assert vd.main([]) == 2
    assert "gcloud auth login" in capsys.readouterr().err
