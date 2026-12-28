"""C20: descarga de grabaciones desde la sala (R20.1 a R20.8 de
specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).

La base decide qué llamadas entran y lleva la cola; el trabajo (`services/descargas`) arma los ZIP.
Acá el trabajo corre contra un almacén local en lugar de Cloud Storage.
"""
import contextlib
import csv
import datetime as dt
import io
import json
import shutil
import wave
import zipfile

import psycopg
import pytest

from invoke import api, db
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import descargas, estacion
from tests.test_c19 import _desactivar
from services.descargas import armado
from services.descargas import main as trabajo

pytestmark = pytest.mark.usefixtures("dsn_base")

RECHAZADA, INTERRUMPIDA, NO_CONTESTA = 4, 7, 6


# ─────────────────────────── ayudas ───────────────────────────

def _wav(segundos: float) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x01\x00" * int(8000 * segundos))
    return buf.getvalue()


class SinSeek(io.BytesIO):
    """Como el BlobWriter de Cloud Storage: se escribe de corrido, sin volver atrás."""

    def seekable(self):
        return False

    def seek(self, *a):
        raise io.UnsupportedOperation("seek")


class Almacen:
    """Lector y destino a la vez, en memoria: lo que hace Cloud Storage en producción."""

    bucket = "descargas-prueba"

    def __init__(self):
        self.objetos: dict[str, bytes] = {}

    def leer(self, uri):
        return self.objetos.get(uri)

    @contextlib.contextmanager
    def escribir(self, objeto):
        buf = SinSeek()
        yield buf
        self.objetos[f"gs://{self.bucket}/{objeto}"] = buf.getvalue()

    def borrar(self, objeto):
        self.objetos.pop(f"gs://{self.bucket}/{objeto}", None)

    def zip(self, parte):
        return zipfile.ZipFile(io.BytesIO(self.objetos[f"gs://{parte['bucket']}/{parte['objeto']}"]))


def _hoy(cur, e):
    return db.uno(cur, "SELECT (clock_timestamp() AT TIME ZONE %s)::date AS d", (e["zona_horaria"],))["d"].isoformat()


def _filtro(cur, e, **mas):
    return {"desde": _hoy(cur, e), "hasta": _hoy(cur, e), **mas}


def _equipo(esc):
    e = esc.estudio()
    a, b = esc.usuario("Ana"), esc.usuario("Bruno")
    sup, sup2 = esc.usuario("Sup", ("supervisor",)), esc.usuario("Otra", ("supervisor",))
    for u in (a, b):
        esc.cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s)", (e["id"], u.uid))
    return e, a, b, sup, sup2


def _llamada(esc, u, e, caso, disp_tel=4, disp_enc=None, grabada=True, subida=True, wav=None, almacen=None, tel=None):
    """Una llamada de encuesta desde el puesto; si conectó, su grabación (y su subida al bucket)."""
    if esc.estado(u)["estado"] == "desconectado" or esc.estado(u).get("estudio_id") != e["id"]:
        esc.sesion(u, e)
    if esc.caso_estado(caso["id"]) is None or esc.caso_estado(caso["id"])["asignado_a"] != u.participante_id:
        db.evento(esc.cur, "caso_asignado", caso_id=caso["id"], participante_id=u.participante_id)
    ll = esc.intento(u, {**caso, "telefono_id": tel or caso["telefono_id"]}, disp_tel, disp_enc,
                     motivo="prueba" if disp_enc in (RECHAZADA, INTERRUMPIDA) else None)
    if disp_tel == 4 and grabada:
        db.evento(esc.cur, "grabacion", estudio_id=e["id"], caso_id=caso["id"], llamada_id=ll,
                  datos={"archivo": f"/var/spool/asterisk/monitor/{ll}.wav"})
        if subida:
            datos = wav if wav is not None else _wav(2)
            uri = f"gs://grabaciones-prueba/{e['codigo']}/{ll}.wav"
            db.evento(esc.cur, "grabacion_subida", estudio_id=e["id"], caso_id=caso["id"], llamada_id=ll,
                      datos={"uri": uri, "bytes": len(datos), "md5": "x"})
            if almacen is not None:
                almacen.objetos[uri] = datos
    return ll


def _reservar(cur, caso, u):
    """C100, R100.6: después de un «No contesta» el caso espera su reintento y no se disca antes de hora; la reserva del
    supervisor no lo espera (0029), así que es la forma de volver a llamarlo enseguida."""
    db.uno(cur, "SELECT invoke.reservar_caso(%s, %s, 'sup-prueba', NULL)", (caso["id"], u.participante_id))


def _ids(cur, e, filtro):
    return [str(f["llamada_id"]) for f in db.todos(cur, "SELECT * FROM invoke.llamadas_para_descarga(%s, %s)",
                                                       (e["id"], db.Jsonb(filtro)))]


def _eventos(cur, tipo, did):
    return db.todos(cur, "SELECT * FROM invoke.evento WHERE tipo = %s AND (datos ->> 'descarga_id')::bigint = %s ORDER BY id",
                    (tipo, did))


def _http(uid, metodo, ruta, cuerpo=None):
    ruta, _, q = ruta.partition("?")
    query = dict(x.split("=", 1) for x in q.split("&")) if q else {}
    r = api.despachar(Peticion(metodo, ruta, query, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": uid}))
    return r.estado, json.loads(r.cuerpo or b"null")


def _como_postgres(cur, sql, params=None):
    cur.execute("SET ROLE postgres")
    try:
        cur.execute(sql, params)
    finally:
        cur.execute("SET ROLE invoke_app")


def _armar(cur, almacen, **kw):
    """Corre el trabajo una vez sobre la cola, como el Cloud Run Job."""
    return trabajo.vaciar_cola(almacen, almacen, **kw)


def _pedido(cur, did):
    return db.uno(cur, "SELECT * FROM invoke.descarga WHERE id = %s", (did,))


# ─────────────────────────── R20.1: el filtro ───────────────────────────

def test_r20_1_entran_solo_las_llamadas_de_encuesta_conectadas_del_estudio_y_del_rango(cur, esc):
    e, a, b, *_ = _equipo(esc)
    c1, c2 = esc.caso(e), esc.caso(e)
    conectada = _llamada(esc, a, e, c1, disp_enc=RECHAZADA)
    _llamada(esc, b, e, c2, disp_tel=NO_CONTESTA)               # no conectó: no hay grabación posible
    otro = esc.estudio()
    esc.cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s)", (otro["id"], a.uid))
    _llamada(esc, a, otro, esc.caso(otro), disp_enc=RECHAZADA)
    assert _ids(cur, e, _filtro(cur, e)) == [conectada]
    ayer = (dt.date.fromisoformat(_hoy(cur, e)) - dt.timedelta(days=1)).isoformat()
    assert _ids(cur, e, {"desde": ayer, "hasta": ayer}) == []
    assert _ids(cur, e, {"desde": ayer, "hasta": _hoy(cur, e)}) == [conectada], "el rango es inclusive"


def test_r20_1_filtra_por_disposiciones_encuestador_numeros_y_caso(cur, esc):
    e, a, b, *_ = _equipo(esc)
    c1 = esc.caso(e, telefono="099 123 456")
    c2 = esc.caso(e, telefono="098 000 111")
    ll_a = _llamada(esc, a, e, c1, disp_enc=RECHAZADA)
    ll_b = _llamada(esc, b, e, c2, disp_enc=INTERRUMPIDA)
    f = lambda **k: _ids(cur, e, _filtro(cur, e, **k))  # noqa: E731
    assert f() == [ll_a, ll_b]
    assert f(disp_enc=[INTERRUMPIDA]) == [ll_b]
    assert f(disp_tel=[4]) == [ll_a, ll_b] and f(disp_tel=[NO_CONTESTA]) == []
    assert f(encuestadores=[a.uid]) == [ll_a]
    assert f(encuestadores=[a.uid, b.uid], disp_enc=[RECHAZADA]) == [ll_a]
    for escrito in ("099123456", "+598 99 123 456", "0059899123456"):
        assert f(numero_llamado=escrito) == [ll_a], escrito
    assert f(numero_original="98000111") == [ll_b]
    assert f(caso=c2["id"]) == [ll_b]


def test_r20_1_numero_original_es_el_de_la_guia_aunque_se_haya_llamado_a_otro(cur, esc):
    e, a, *_ = _equipo(esc)
    c = esc.caso(e, telefono="099 123 456")
    _llamada(esc, a, e, c, disp_tel=NO_CONTESTA)
    _reservar(cur, c, a)
    nuevo = db.uno(cur, "SELECT invoke.agregar_telefono(%s, '091 222 333', %s) AS id", (c["id"], a.uid))["id"]
    ll = _llamada(esc, a, e, c, disp_enc=RECHAZADA, tel=nuevo)
    (fila,) = db.todos(cur, "SELECT * FROM invoke.llamadas_para_descarga(%s, %s)", (e["id"], db.Jsonb(_filtro(cur, e))))
    assert (fila["numero_llamado"], fila["numero_original"]) == ("091 222 333", "099 123 456")
    assert _ids(cur, e, _filtro(cur, e, numero_original="099123456")) == [ll]
    assert _ids(cur, e, _filtro(cur, e, numero_original="091222333")) == [], "el agregado no es el original"
    assert _ids(cur, e, _filtro(cur, e, numero_llamado="091222333")) == [ll]


def test_r20_1_las_fechas_son_obligatorias_y_se_validan(cur, esc):
    e, *_ = _equipo(esc)
    for d in ({}, {"desde": "2026-01-01"}, {"desde": "2026-13-01", "hasta": "2026-01-02"}):
        with pytest.raises(ErrorHttp) as err:
            descargas.resumen(cur, e["id"], d)
        assert err.value.estado == 400
    with pytest.raises(psycopg.errors.RaiseException, match="anterior"):
        with cur.connection.transaction():
            descargas.resumen(cur, e["id"], {"desde": "2026-02-01", "hasta": "2026-01-01"})
    with pytest.raises(psycopg.errors.RaiseException, match="obligatorio"):
        with cur.connection.transaction():
            cur.execute("SELECT * FROM invoke.llamadas_para_descarga(%s, '{}')", (e["id"],))


def test_r20_1_el_resumen_dice_cuantas_minutos_peso_y_las_que_no_tienen_grabacion(cur, esc):
    e, a, b, *_ = _equipo(esc)
    _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA, wav=_wav(60))
    _llamada(esc, b, e, esc.caso(e), disp_enc=RECHAZADA, wav=_wav(30))
    _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA, grabada=False)      # fuera del muestreo
    _llamada(esc, b, e, esc.caso(e), disp_enc=RECHAZADA, subida=False)       # todavía en el PBX
    r = descargas.resumen(cur, e["id"], _filtro(cur, e))
    assert (r["grabaciones"], r["segundos"], r["minutos"], r["sin_grabar"], r["por_subir"]) == (2, 90, 1.5, 1, 1)
    assert r["bytes"] == 90 * 16000 + 2 * 44
    mp3 = descargas.resumen(cur, e["id"], _filtro(cur, e, formato="mp3"))
    assert mp3["bytes"] == r["bytes"] // 4 and mp3["formato"] == "mp3"
    assert "muestreo_grabacion" in r and r["filtro"] == _filtro(cur, e)


# ─────────────────────────── R20.2, R20.5, R20.6: el pedido ───────────────────────────

def test_r20_1_un_pedido_sin_grabaciones_no_se_confirma(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA, grabada=False)
    with pytest.raises(psycopg.errors.RaiseException, match="no tiene grabaciones"):
        with cur.connection.transaction():
            descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.descarga")["n"] == 0


def test_r20_5_el_pedido_es_un_hecho_con_quien_que_y_cuantas(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e, encuestadores=[a.uid], formato="mp3"))
    assert (d["estado"], d["formato"], d["grabaciones"], d["pedido_por"]) == ("en_cola", "mp3", 1, sup.uid)
    (ev,) = _eventos(cur, "descarga_pedida", d["id"])
    assert ev["autor"] == sup.uid and ev["estudio_id"] == e["id"]
    assert ev["datos"]["filtro"] == _filtro(cur, e, encuestadores=[a.uid]) and ev["datos"]["grabaciones"] == 1
    assert ev["datos"]["formato"] == "mp3"


def test_r20_6_solo_supervision_y_administracion_y_cada_uno_ve_lo_suyo(cur, esc, monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e, a, b, sup, sup2 = _equipo(esc)
    _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA)
    with pytest.raises(psycopg.errors.RaiseException, match="solo la supervisión"):
        with cur.connection.transaction():
            cur.execute("SELECT invoke.pedir_descarga(%s, %s, %s, 'wav')", (e["id"], a.uid, db.Jsonb(_filtro(cur, e))))
    estado, _ = _http(a.uid, "POST", f"/api/supervision/estudios/{e['id']}/descargas/resumen", _filtro(cur, e))
    assert estado == 403
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    assert [x["id"] for x in descargas.mias(cur, sup)] == [d["id"]] and descargas.mias(cur, sup2) == []
    with pytest.raises(ErrorHttp) as err:
        descargas.de(cur, sup2, d["id"])
    assert err.value.estado == 404
    adm = esc.usuario("Adm", ("administrador",))
    assert descargas.de(cur, adm, d["id"])["id"] == d["id"]


def test_r20_6_un_supervisor_desactivado_ya_no_pide(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA)
    adm = esc.usuario("Adm", ("administrador",))
    _desactivar(cur, sup, adm)
    with pytest.raises(psycopg.errors.RaiseException, match="solo la supervisión"):
        with cur.connection.transaction():
            descargas.pedir(cur, sup, e["id"], _filtro(cur, e))


def test_la_aplicacion_no_escribe_la_cola(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with cur.connection.transaction():
            cur.execute("""INSERT INTO invoke.descarga (estudio_id, pedido_por, filtro, formato, grabaciones, bytes_estimados)
                           VALUES (%s, %s, '{}', 'wav', 1, 1)""", (e["id"], sup.uid))


# ─────────────────────────── R20.2, R20.3: el armado ───────────────────────────

def test_r20_2_el_trabajo_arma_el_zip_con_nombres_legibles_y_su_indice(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    alm = Almacen()
    c1 = esc.caso(e, identificador="H-17")
    c2 = esc.caso(e)
    ll1 = _llamada(esc, a, e, c1, disp_enc=RECHAZADA, almacen=alm)
    ll2 = _llamada(esc, b, e, c2, disp_enc=INTERRUMPIDA, almacen=alm)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    assert _armar(cur, alm) == 1
    p = _pedido(cur, d["id"])
    assert (p["estado"], p["progreso"], p["intentos"]) == ("lista", 100, 1)
    assert p["vence_en"] - p["lista_en"] == dt.timedelta(hours=24)
    (parte,) = p["partes"]
    assert parte["grabaciones"] == 2 and parte["nombre"] == f"{e['codigo']}-grabaciones-{d['id']}.zip"
    z = alm.zip(parte)
    nombres = sorted(z.namelist())
    assert nombres[-1] == "indice.csv" and len(nombres) == 3
    assert any(n.endswith(f"_H-17_Ana-{a.nombre.split()[-1]}_4-{RECHAZADA}.wav") for n in nombres), nombres
    assert z.read(next(n for n in nombres if "H-17" in n)) == alm.objetos[next(u for u in alm.objetos if ll1 in u)]
    filas = list(csv.DictReader(io.StringIO(z.read("indice.csv").decode("utf-8-sig"))))
    assert [f["llamada"] for f in filas] == [ll1, ll2]
    assert filas[0]["identificador"] == "H-17" and filas[0]["disp_enc"] == str(RECHAZADA) and filas[0]["duracion_s"] == "2"
    assert filas[1]["encuestador"] == b.nombre and filas[1]["parte"] == "1"
    (ev,) = _eventos(cur, "descarga_lista", d["id"])
    assert ev["datos"]["grabaciones"] == 2 and ev["datos"]["bytes"] == parte["bytes"]
    assert _armar(cur, alm) == 0, "la cola quedó vacía"


def test_r20_3_si_pasa_del_limite_se_parte_y_cada_parte_lleva_su_indice(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    alm = Almacen()
    lls = [_llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA, almacen=alm, wav=_wav(1)) for _ in range(5)]
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    _armar(cur, alm, limite_parte=2 * 16000 + 1000)
    p = _pedido(cur, d["id"])
    assert [x["grabaciones"] for x in p["partes"]] == [2, 2, 1]
    assert [x["nombre"] for x in p["partes"]] == [f"{e['codigo']}-grabaciones-{d['id']}-parte-{i}-de-3.zip" for i in (1, 2, 3)]
    vistas = []
    for i, parte in enumerate(p["partes"], 1):
        filas = list(csv.DictReader(io.StringIO(alm.zip(parte).read("indice.csv").decode("utf-8-sig"))))
        assert {f["parte"] for f in filas} == {str(i)}
        vistas += [f["llamada"] for f in filas]
    assert vistas == lls


def test_r20_2_la_que_ya_no_esta_en_el_bucket_se_anota_en_el_indice(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    alm = Almacen()
    ll1 = _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA, almacen=alm)
    ll2 = _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA)            # subida, pero no está en el bucket
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    _armar(cur, alm)
    p = _pedido(cur, d["id"])
    assert p["estado"] == "lista" and p["partes"][0]["grabaciones"] == 1
    filas = {f["llamada"]: f for f in csv.DictReader(io.StringIO(alm.zip(p["partes"][0]).read("indice.csv").decode("utf-8-sig")))}
    assert filas[ll1]["archivo"] and filas[ll2]["archivo"] == "" and "no se encontró" in filas[ll2]["nota"]


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="sin ffmpeg")
def test_r20_7_mp3(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    alm = Almacen()
    _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA, almacen=alm, wav=_wav(4))
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e, formato="mp3"))
    _armar(cur, alm)
    (parte,) = _pedido(cur, d["id"])["partes"]
    z = alm.zip(parte)
    (mp3,) = [n for n in z.namelist() if n.endswith(".mp3")]
    datos = z.read(mp3)
    assert datos[:3] == b"ID3" or datos[0] == 0xFF
    assert len(datos) < len(_wav(4)) / 2
    (fila,) = csv.DictReader(io.StringIO(z.read("indice.csv").decode("utf-8-sig")))
    assert fila["archivo"] == mp3 and fila["duracion_s"] == "4"


def test_r20_2_si_falla_queda_en_fallo_y_quien_lo_pidio_lo_reintenta(cur, esc):
    e, a, b, sup, sup2 = _equipo(esc)
    alm = Almacen()
    _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA)                   # nada en el bucket: falla
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    with pytest.raises(psycopg.errors.RaiseException, match="falló"):
        with cur.connection.transaction():
            descargas.reintentar(cur, sup, d["id"])
    _armar(cur, alm)
    p = _pedido(cur, d["id"])
    assert p["estado"] == "fallo" and "bucket" in p["error"]
    assert _eventos(cur, "descarga_fallida", d["id"])[0]["datos"]["error"] == p["error"]
    with pytest.raises(ErrorHttp):
        descargas.reintentar(cur, sup2, d["id"])
    r = descargas.reintentar(cur, sup, d["id"])
    assert (r["estado"], r["error"], _pedido(cur, d["id"])["intentos"]) == ("en_cola", None, 0)
    assert len(_eventos(cur, "descarga_reintentada", d["id"])) == 1


def test_r20_2_un_armado_que_se_cayo_se_retoma_y_a_la_tercera_falla(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    for intento in (1, 2, 3):
        (t,) = db.todos(cur, "SELECT * FROM invoke.tomar_descarga()")
        assert (t["id"], t["intentos"]) == (d["id"], intento)
        assert db.todos(cur, "SELECT * FROM invoke.tomar_descarga()") == [], "recién tomado: nadie más lo toma"
        _como_postgres(cur, "UPDATE invoke.descarga SET tomado_en = now() - interval '16 minutes' WHERE id = %s", (d["id"],))
        assert descargas.hay_trabado(descargas.mias(cur, sup))
    assert db.todos(cur, "SELECT * FROM invoke.tomar_descarga()") == []
    p = _pedido(cur, d["id"])
    assert p["estado"] == "fallo" and "tres veces" in p["error"]


def test_hay_trabado():
    ahora = dt.datetime.now(dt.timezone.utc)
    base = {"estado": "en_cola", "pedido_en": ahora, "tomado_en": None, "avanzado_en": None}
    assert not descargas.hay_trabado([base])
    assert descargas.hay_trabado([{**base, "pedido_en": ahora - dt.timedelta(minutes=3)}])
    armando = {**base, "estado": "armando", "tomado_en": ahora - dt.timedelta(minutes=20)}
    assert descargas.hay_trabado([armando])
    assert not descargas.hay_trabado([{**armando, "avanzado_en": ahora - dt.timedelta(minutes=1)}])
    assert not descargas.hay_trabado([{**base, "estado": "lista", "pedido_en": ahora - dt.timedelta(days=1)}])


# ─────────────────────────── R20.4, R20.5: el enlace ───────────────────────────

def test_r20_4_el_enlace_es_para_quien_lo_pidio_queda_en_el_log_y_vence_con_el_pedido(cur, esc, monkeypatch):
    e, a, b, sup, sup2 = _equipo(esc)
    alm = Almacen()
    _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA, almacen=alm)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    with pytest.raises(psycopg.errors.RaiseException, match="todavía no está listo"):
        with cur.connection.transaction():
            descargas.enlace(cur, sup, d["id"])
    _armar(cur, alm)
    firmadas = []
    from invoke.servicios import grabaciones

    monkeypatch.setattr(grabaciones, "url_firmada", lambda uri, **kw: firmadas.append((uri, kw)) or "https://firmada")
    r = descargas.enlace(cur, sup, d["id"], 1)
    (parte,) = _pedido(cur, d["id"])["partes"]
    assert r["url"] == "https://firmada" and r["nombre"] == parte["nombre"]
    uri, kw = firmadas[0]
    assert uri == f"gs://{parte['bucket']}/{parte['objeto']}" and kw["descargar_como"] == parte["nombre"]
    assert 24 * 3600 - 60 < kw["segundos"] <= 24 * 3600, "el enlace no dura más que el pedido"
    (ev,) = _eventos(cur, "descarga_enlace", d["id"])
    assert (ev["autor"], ev["datos"]["parte"], ev["datos"]["objeto"]) == (sup.uid, 1, parte["objeto"])
    with pytest.raises(ErrorHttp):
        descargas.enlace(cur, sup2, d["id"])
    with pytest.raises(psycopg.errors.RaiseException, match="no tiene la parte"):
        with cur.connection.transaction():
            descargas.enlace(cur, sup, d["id"], 2)
    _como_postgres(cur, "UPDATE invoke.descarga SET vence_en = now() - interval '1 minute' WHERE id = %s", (d["id"],))
    assert descargas.de(cur, sup, d["id"])["vencida"]
    with pytest.raises(psycopg.errors.RaiseException, match="vencido, pedilo de nuevo"):
        with cur.connection.transaction():
            descargas.enlace(cur, sup, d["id"])


def test_rutas_y_relanzar_el_trabajo(cur, esc, monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e, a, b, sup, _ = _equipo(esc)
    _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA)
    lanzados = []
    monkeypatch.setattr(descargas, "lanzar_trabajo", lambda: lanzados.append(1) or True)
    estado, op = _http(sup.uid, "GET", f"/api/supervision/estudios/{e['id']}/descargas/opciones")
    assert estado == 200 and {x["uid"] for x in op["encuestadores"]} == {a.uid, b.uid}
    assert 4 in [x["codigo"] for x in op["telefono"]] and RECHAZADA in [x["codigo"] for x in op["encuesta"]]
    estado, r = _http(sup.uid, "POST", f"/api/supervision/estudios/{e['id']}/descargas/resumen", _filtro(cur, e))
    assert estado == 200 and r["grabaciones"] == 1
    estado, d = _http(sup.uid, "POST", f"/api/supervision/estudios/{e['id']}/descargas", _filtro(cur, e))
    assert estado == 200 and d["estado"] == "en_cola" and lanzados == [1]
    estado, mias = _http(sup.uid, "GET", "/api/supervision/descargas")
    assert estado == 200 and [x["id"] for x in mias] == [d["id"]] and lanzados == [1], "recién pedido: no se relanza"
    _como_postgres(cur, "UPDATE invoke.descarga SET pedido_en = now() - interval '5 minutes' WHERE id = %s", (d["id"],))
    _http(sup.uid, "GET", "/api/supervision/descargas")
    assert lanzados == [1, 1], "trabado: mirar la lista lo relanza"
    estado, _ = _http(sup.uid, "GET", f"/api/supervision/descargas/{d['id']}/enlace?parte=x")
    assert estado == 400
    estado, err = _http(sup.uid, "POST", f"/api/supervision/estudios/{e['id']}/descargas", {"desde": "2000-01-01", "hasta": "2000-01-01"})
    assert estado == 409 and "no tiene grabaciones" in err["error"]


def test_opciones_incluye_a_quien_llamo_aunque_este_inactivo(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    ex = esc.usuario("Ex")
    esc.cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s)", (e["id"], ex.uid))
    _llamada(esc, ex, e, esc.caso(e), disp_enc=RECHAZADA)
    estacion.cerrar_sesion(cur, ex)
    cur.execute("DELETE FROM invoke.estudio_usuario WHERE usuario_uid = %s", (ex.uid,))
    adm = esc.usuario("Adm", ("administrador",))
    _desactivar(cur, ex, adm)
    (fila,) = [x for x in descargas.opciones(cur, e["id"])["encuestadores"] if x["uid"] == ex.uid]
    assert fila["activo"] is False
    assert _ids(cur, e, _filtro(cur, e, encuestadores=[ex.uid]))


# ─────────────────────────── nombres ───────────────────────────

def test_nombre_archivo_sin_tildes_sin_vacios_y_sin_repetir():
    local = dt.datetime(2026, 12, 9, 14, 3, 7)
    f = {"local": local, "caso_id": 9, "identificador": "Hogar Nº 17/b", "encuestador": "María José Núñez",
         "disp_tel": 4, "disp_enc": None}
    usados: set[str] = set()
    n1 = armado.nombre_archivo(f, "wav", usados)
    assert n1 == "2026-12-09_140307_Hogar-No-17-b_Maria-Jose-Nunez_4-sin.wav"
    assert armado.nombre_archivo(f, "wav", usados) == n1.replace(".wav", "_2.wav")
    assert armado.nombre_archivo({**f, "identificador": None, "encuestador": None}, "mp3", usados) == \
        "2026-12-09_140307_9_sin_4-sin.mp3"


def test_r20_8_el_atajo_desde_el_caso_trae_el_rango_de_sus_llamadas(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    c = esc.caso(e, identificador="H-9")
    _llamada(esc, a, e, c, disp_tel=NO_CONTESTA)
    _reservar(cur, c, a)
    ll = _llamada(esc, a, e, c, disp_enc=RECHAZADA)
    _llamada(esc, b, e, esc.caso(e), disp_enc=RECHAZADA)
    r = descargas.opciones(cur, e["id"], c["id"])["caso"]
    assert (r["caso"], r["identificador"], r["llamadas"], r["desde"], r["hasta"]) == (c["id"], "H-9", 1, _hoy(cur, e), _hoy(cur, e))
    assert _ids(cur, e, {"desde": r["desde"], "hasta": r["hasta"], "caso": r["caso"]}) == [ll]
    assert descargas.opciones(cur, e["id"])["caso"] is None
    with pytest.raises(ErrorHttp) as err:
        descargas.opciones(cur, esc.estudio()["id"], c["id"])
    assert err.value.estado == 404
