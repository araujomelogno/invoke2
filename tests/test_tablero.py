"""Tablero propio de operativos (specs/INVOKE 2 — Tablero propio de operativos (Fase 2).md).

Criterios de aceptación que se verifican acá:
  * cada número del tablero coincide exactamente con el de la función de reporte o de la
    consola para el mismo período;
  * el rollup reconstruido desde cero da lo mismo que la consulta directa sobre el log, y
    la actualización incremental (con una reclasificación de AMD que llega días después)
    da lo mismo que la reconstrucción;
  * la aplicación no puede escribir el rollup;
  * abandono real y reportado juntos, descartadas aparte;
  * N escalonado, con el motivo de cada pacer_ajuste;
  * cooperación y completas por hora en la misma fila, con la regla de los 30 casos;
  * el encuestador recibe 403;
  * con 1.500 casos y 30 días de campo, cada vista carga en menos de 3 segundos.

El operativo se siembra con eventos fechados en días anteriores (ocurrido_en y
registrado_en en el pasado), como los habría dejado el campo.
"""
from __future__ import annotations

import datetime as dt
import json
import random
import time
import uuid
from zoneinfo import ZoneInfo

import psycopg
import pytest

from invoke import api, db
from invoke.dominio import formulas
from invoke.dominio import tablero as calc
from invoke.enrutador import Peticion
from invoke.servicios import cuotas, inactividad, reportes, supervision, tablero, tablero_excel

pytestmark = pytest.mark.usefixtures("dsn_base")

TZ = ZoneInfo("America/Montevideo")
FRANJAS = (("manana", "09:00", "13:00"), ("tarde", "13:00", "21:00"))


# ───────────────────────────── siembra ─────────────────────────────

class Campo:
    """Escribe eventos con fecha, como los deja una jornada de campo."""

    def __init__(self, cur, esc, estudio, encuestadores):
        self.cur, self.esc, self.e, self.enc = cur, esc, estudio, encuestadores

    def ev(self, tipo, t, **k):
        """Un evento ocurrido y registrado en t (pasado)."""
        k.setdefault("estudio_id", self.e["id"])
        cols = {"tipo": tipo, "ocurrido_en": t, "registrado_en": max(t, k.pop("registrado_en", t)), **k}
        if "datos" in cols:
            cols["datos"] = db.Jsonb(cols["datos"])
        self.cur.execute(f"INSERT INTO invoke.evento ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) RETURNING id",
                         tuple(cols.values()))
        return self.cur.fetchone()["id"]

    def llamada(self, caso, t, resultado, quien=None, poblacion="reintento"):
        """Una llamada de encuesta del pacer y su desenlace."""
        lid = str(uuid.uuid4())
        quien = quien or self.enc[0]
        self.ev("llamada_originada", t, caso_id=caso["id"], llamada_id=lid,
                datos={"tipo": "encuesta", "numero": caso["numero"], "modo": "power", "telefono_id": caso["telefono_id"],
                       "poblacion": poblacion})
        t1 = t + dt.timedelta(seconds=20)
        if resultado == "descartada":
            self.ev("llamada_descartada", t1, caso_id=caso["id"], llamada_id=lid, datos={"motivo": "sin encuestadores disponibles"})
            return lid
        if resultado in ("completa", "rechazo", "interrumpida", "agenda"):
            self.ev("llamada_conectada", t1, caso_id=caso["id"], llamada_id=lid, participante_id=quien.participante_id)
            self.ev("llamada_finalizada", t1 + dt.timedelta(minutes=8), caso_id=caso["id"], llamada_id=lid,
                    participante_id=quien.participante_id, datos={"causa": 16})
            self.ev("disposicion_telefono", t1 + dt.timedelta(minutes=8, seconds=5), caso_id=caso["id"], llamada_id=lid,
                    participante_id=quien.participante_id, datos={"codigo": 4})
            cod = {"completa": 3, "rechazo": 4, "interrumpida": 7, "agenda": 5}[resultado]
            datos = {"codigo": cod, "origen": "encuestador"}
            if cod == 7:
                datos["motivo"] = "cortó a la mitad"
            if cod == 5:
                datos["agenda_desde"] = (t + dt.timedelta(days=1)).isoformat()
                datos["clase"] = "soft"
            self.ev("disposicion_encuesta", t1 + dt.timedelta(minutes=8, seconds=10), caso_id=caso["id"], llamada_id=lid,
                    participante_id=quien.participante_id, datos=datos)
            return lid
        codigo = {"no_contesta": 6, "abandonada": 30, "maquina": 31, "ocupado": 3}[resultado]
        if resultado == "abandonada":
            self.ev("llamada_atendida", t1, caso_id=caso["id"], llamada_id=lid)
        self.ev("llamada_finalizada", t1 + dt.timedelta(seconds=10), caso_id=caso["id"], llamada_id=lid, datos={"causa": 16})
        self.ev("disposicion_telefono", t1 + dt.timedelta(seconds=11), caso_id=caso["id"], llamada_id=lid,
                datos={"codigo": codigo})
        return lid

    def sesion(self, quien, desde, hasta):
        sid = str(uuid.uuid4())
        self.ev("sesion_iniciada", desde, participante_id=quien.participante_id, datos={"sesion_id": sid})
        self.ev("sesion_finalizada", hasta, participante_id=quien.participante_id, datos={"sesion_id": sid})


def local(dia: dt.date, hh: int, mm: int = 0) -> dt.datetime:
    return dt.datetime(dia.year, dia.month, dia.day, hh, mm, tzinfo=TZ)


@pytest.fixture
def operativo(cur, esc):
    """Un estudio power de siete días: mañana, tarde y algo fuera de franja; hoy, a medias."""
    random.seed(11)
    e = esc.estudio(franjas=FRANJAS, modo_discado="power", objetivo_completas=40, proporcion_frescos=0.5,
                    tope_intentos_caso=20)
    a, b = esc.usuario("Ana"), esc.usuario("Beto")
    campo = Campo(cur, esc, e, [a, b])
    ahora = dt.datetime.now(TZ)
    hoy = ahora.date()
    casos = [esc.caso(e) for _ in range(120)]
    # El estudio y la muestra existen desde antes del primer día de campo (la ficha corta por creado_en).
    cur.execute("RESET ROLE")
    cur.execute("UPDATE invoke.estudio SET creado_en = %s WHERE id = %s", (local(hoy - dt.timedelta(days=8), 8), e["id"]))
    cur.execute("UPDATE invoke.caso SET creado_en = %s WHERE estudio_id = %s", (local(hoy - dt.timedelta(days=8), 8), e["id"]))
    cur.execute("SET ROLE invoke_app")
    e["creado_en"] = local(hoy - dt.timedelta(days=8), 8)
    pendientes = list(casos)
    llamadas: dict[str, list] = {"maquina": []}
    resultados = (["completa"] * 4 + ["rechazo"] * 2 + ["interrumpida"] + ["no_contesta"] * 6 + ["abandonada"] * 2
                  + ["maquina"] * 2 + ["descartada"] * 2 + ["ocupado"])
    n = 1.5
    for k in range(6, 0, -1):
        dia = hoy - dt.timedelta(days=k)
        if dia.weekday() == 6:      # el domingo no hay campo: la proyección cuenta días de campo, no de calendario
            continue
        campo.sesion(a, local(dia, 9), local(dia, 20))
        campo.sesion(b, local(dia, 13), local(dia, 22, 30))
        cur.execute("INSERT INTO invoke.calidad_red (participante_id, tomada_en, perdida_pct, jitter_ms, relay, codec) "
                    "VALUES (%s, %s, 1, 10, false, 'PCMU'), (%s, %s, 5, 12, true, 'opus'), (%s, %s, 0.5, 40, false, 'PCMA')",
                    (a.participante_id, local(dia, 10), b.participante_id, local(dia, 15), b.participante_id, local(dia, 16)))
        for minuto, hh in enumerate([9, 10, 11, 12, 13, 15, 17, 19, 20, 21, 22]):
            for j in range(3):
                if not pendientes:
                    break
                caso = pendientes.pop(0)
                r = random.choice(resultados)
                t = local(dia, hh, 5 + minuto + 10 * j)
                lid = campo.llamada(caso, t, r, quien=[a, b][j % 2], poblacion=random.choice(["fresco", "reintento"]))
                if r == "maquina":
                    llamadas["maquina"].append((caso, lid, dia))
                # Vuelve a la cola solo si el caso sigue abierto: un reintentable puede cerrarlo por tope (de
                # intentos, de disposición o de franjas), y un caso cerrado no se vuelve a llamar. Sin esto, la
                # siembra dependía del día de la semana: si hoy es domingo no se saltea ningún día, hay un día de
                # campo más y un caso cerrado por tope se volvía a llamar (CheckViolation en caso_estado_check).
                if r in ("no_contesta", "maquina", "abandonada", "descartada", "ocupado") and not _cerrado(cur, caso):
                    pendientes.append(caso)
        campo.ev("pacer_ajuste", local(dia, 10, 30), datos={"n_anterior": n, "n_nuevo": n + 0.25, "origen": "pacer",
                                                            "motivo": f"contacto observado bajo el día {dia}"})
        n += 0.25
        campo.ev("pacer_ajuste", local(dia, 18), datos={"n_anterior": n, "n_nuevo": n - 0.5, "origen": "supervisor",
                                                        "motivo": "ajuste manual desde la consola"})
        n -= 0.5
    # Hoy, a medias: llamadas de la última hora, pero siempre de hoy. Pasada la medianoche (antes de las 00:50 en
    # Montevideo) la última hora empieza ayer: las llamadas se reparten entre las 00:00 y ahora, para que hoy no
    # quede vacío (el test del Excel espera un día con poca base).
    inicio = max(ahora - dt.timedelta(minutes=50), local(hoy, 0))
    paso = min(dt.timedelta(minutes=5), (ahora - inicio) / 6)
    for j in range(6):
        caso = pendientes.pop(0)
        campo.llamada(caso, inicio + paso * j, random.choice(resultados), quien=[a, b][j % 2])
    return {"estudio": e, "campo": campo, "hoy": hoy, "encuestadores": (a, b), "llamadas": llamadas, "casos": casos}


def _cerrado(cur, caso) -> bool:
    return db.uno(cur, "SELECT estado FROM invoke.caso_estado WHERE caso_id = %s", (caso["id"],))["estado"] == "cerrado"


def _limites(cur, e, d0, d1):
    return db.uno(cur, "SELECT (%s::date::timestamp AT TIME ZONE %s) AS t0, ((%s::date + 1)::timestamp AT TIME ZONE %s) AS t1",
                  (d0, e["zona_horaria"], d1, e["zona_horaria"]))


def _rollup(cur, eid):
    return sorted((tuple(r.values()) for r in db.todos(
        cur, "SELECT * FROM invoke.tablero_dia WHERE estudio_id = %s ORDER BY dia, franja", (eid,))))


def _reconstruido(cur, eid):
    cur.execute("SAVEPOINT r")
    cur.execute("RESET ROLE")
    cur.execute("SELECT invoke.reconstruir_tablero(%s)", (eid,))
    filas = _rollup(cur, eid)
    cur.execute("ROLLBACK TO SAVEPOINT r")
    cur.execute("SET ROLE invoke_app")
    return filas


# ───────────────────────────── el rollup y el log ─────────────────────────────

def test_rollup_igual_al_log_y_a_la_reconstruccion(cur, operativo):
    e, campo, hoy = operativo["estudio"], operativo["campo"], operativo["hoy"]
    cur.execute("SELECT invoke.tablero_actualizar(%s)", (e["id"],))
    primero = _rollup(cur, e["id"])
    assert primero, "el rollup quedó vacío"
    # Igual a la consulta directa sobre el log para todo el rango.
    desde = min(r[1] for r in primero)
    directo = sorted(tuple(r.values()) for r in db.todos(
        cur, "SELECT * FROM invoke.tablero_calcular(%s, %s, %s)", (e["id"], desde, hoy)))
    assert primero == directo

    # Llegan hechos nuevos: una reclasificación de AMD de una llamada de hace días, una
    # promoción de parcial y llamadas de hoy. La actualización incremental tiene que dar
    # lo mismo que reconstruir desde cero.
    caso, lid, dia = operativo["llamadas"]["maquina"][0]
    cur.execute("SELECT 1 FROM invoke.evento WHERE llamada_id = %s AND tipo = 'reclasificacion_amd'", (lid,))
    assert cur.fetchone() is None
    db.evento(cur, "reclasificacion_amd", estudio_id=e["id"], caso_id=caso["id"], llamada_id=lid, autor="sup",
              datos={"de": 31, "a": 32})
    parcial = db.uno(cur, "SELECT caso_id FROM invoke.caso_ultima_disp_enc u JOIN invoke.caso c ON c.id = u.caso_id "
                          "WHERE c.estudio_id = %s AND u.codigo = 7 LIMIT 1", (e["id"],))
    assert parcial, "la siembra no dejó ninguna interrumpida"
    supervision.promover_parcial(cur, type("U", (), {"uid": "sup"})(), parcial["caso_id"], "la terminó por teléfono")
    a = operativo["encuestadores"][0]
    campo.llamada(campo.esc.caso(e), dt.datetime.now(TZ) - dt.timedelta(minutes=1), "completa", quien=a)

    cur.execute("SELECT invoke.tablero_actualizar(%s)", (e["id"],))
    incremental = _rollup(cur, e["id"])
    assert incremental != primero
    assert incremental == _reconstruido(cur, e["id"])
    dia_viejo = [r for r in incremental if r[1] == dia]
    assert sum(r[6] for r in dia_viejo) >= 1          # fp_amd del día de la llamada, no del día de la reclasificación


def test_la_aplicacion_no_escribe_el_rollup(cur, operativo):
    e = operativo["estudio"]
    cur.execute("SELECT invoke.tablero_actualizar(%s)", (e["id"],))
    for sql in ("UPDATE invoke.tablero_dia SET completas = 999 WHERE estudio_id = %s",
                "DELETE FROM invoke.tablero_dia WHERE estudio_id = %s",
                "INSERT INTO invoke.tablero_dia SELECT * FROM invoke.tablero_calcular(%s, current_date, current_date)",
                "UPDATE invoke.tablero_marca SET ultimo_evento = 0 WHERE estudio_id = %s"):
        cur.execute("SAVEPOINT a")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute(sql, (e["id"],))
        cur.execute("ROLLBACK TO SAVEPOINT a")
    cur.execute("SAVEPOINT a")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        cur.execute("SELECT invoke.reconstruir_tablero(%s)", (e["id"],))
    cur.execute("ROLLBACK TO SAVEPOINT a")


# ───────────────────────────── vista Operativo ─────────────────────────────

def test_operativo_coincide_con_los_reportes(cur, operativo):
    e, hoy = operativo["estudio"], operativo["hoy"]
    d0 = hoy - dt.timedelta(days=6)
    r = tablero.operativo(cur, e["id"], d0.isoformat(), hoy.isoformat())
    lim = _limites(cur, e, d0, hoy)

    # Abandono del período: igual a tasa_abandono con los mismos instantes.
    ab = db.uno(cur, "SELECT * FROM invoke.tasa_abandono(%s, %s, %s)", (e["id"], lim["t0"], lim["t1"]))
    esperado = formulas.tasas_abandono(ab["abandonadas"], ab["conectadas"], ab["fp_amd"])
    assert r["abandono"]["total"]["real"] == esperado["abandono_real"].como_dict()
    assert r["abandono"]["total"]["reportada"] == esperado["abandono_reportada"].como_dict()
    assert ab["abandonadas"] > 0 and ab["amd_maquina"] > 0

    # Y día por día.
    for s in r["serie"]:
        l = _limites(cur, e, s["dia"], s["dia"])
        ab = db.uno(cur, "SELECT * FROM invoke.tasa_abandono(%s, %s, %s)", (e["id"], l["t0"], l["t1"]))
        assert (s["abandonadas"], s["conectadas"], s["fp_amd"], s["amd_maquina"]) == \
               (ab["abandonadas"], ab["conectadas"], ab["fp_amd"], ab["amd_maquina"]), s["dia"]
        # Descartadas: la cuenta de la consola (eventos llamada_descartada) con la ventana del día.
        n = db.uno(cur, """SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s AND tipo = 'llamada_descartada'
                           AND ocurrido_en >= %s AND ocurrido_en < %s""", (e["id"], l["t0"], l["t1"]))["n"]
        assert s["descartadas"] == n, s["dia"]
    assert r["descartadas"] > 0
    # Descartadas y abandonos van separados: ninguna descartada es un intento.
    assert all(s["descartadas"] <= s["llamadas"] - s["intentos"] for s in r["serie"])

    # Contactabilidad por franja: tasa_contacto_observada desde el inicio del período (hasta hoy).
    for f in r["por_franja"]:
        if f["franja"] == tablero.FUERA_DE_FRANJA:
            continue
        tc = db.uno(cur, "SELECT * FROM invoke.tasa_contacto_observada(%s, %s, %s)", (e["id"], f["franja"], lim["t0"]))
        assert (f["intentos"], f["contactos_humanos"]) == (tc["intentos"], tc["contactos_humanos"]), f["franja"]
    tc = db.uno(cur, "SELECT * FROM invoke.tasa_contacto_observada(%s, NULL, %s)", (e["id"], lim["t0"]))
    assert r["contactabilidad"]["numerador"] == tc["contactos_humanos"] and r["contactabilidad"]["denominador"] == tc["intentos"]
    assert any(f["franja"] == tablero.FUERA_DE_FRANJA for f in r["por_franja"])

    # Reparto de frescos: reparto_frescos desde el inicio del período.
    rf = db.uno(cur, "SELECT * FROM invoke.reparto_frescos(%s, %s)", (e["id"], lim["t0"]))
    assert (r["reparto"]["frescos"], r["reparto"]["reintentos"]) == (rf["frescos"], rf["reintentos"])

    # Completas acumuladas: las de la ficha técnica parcial al mismo instante.
    ficha = reportes.ficha_tecnica(cur, e["id"], "parcial")
    assert r["serie"][-1]["acumuladas"] == ficha["completas_entregadas"] > 0
    assert r["completas"]["acumuladas"] == ficha["completas_entregadas"]
    for s in r["serie"][:-1]:
        f = reportes.ficha_tecnica(cur, e["id"], "parcial", _limites(cur, e, s["dia"], s["dia"])["t1"].isoformat())
        assert s["acumuladas"] == f["completas_entregadas"], s["dia"]


def test_operativo_periodo_parcial_arranca_del_acumulado(cur, operativo):
    e, hoy = operativo["estudio"], operativo["hoy"]
    completo = tablero.operativo(cur, e["id"])
    d0 = hoy - dt.timedelta(days=2)
    parte = tablero.operativo(cur, e["id"], d0.isoformat(), hoy.isoformat())
    assert [s["dia"] for s in parte["serie"]] == [hoy - dt.timedelta(days=k) for k in (2, 1, 0)]
    previo = next(s for s in completo["serie"] if s["dia"] == d0 - dt.timedelta(days=1))
    assert parte["serie"][0]["acumuladas"] == previo["acumuladas"] + parte["serie"][0]["completas"]
    assert parte["serie"][-1]["acumuladas"] == completo["serie"][-1]["acumuladas"]


def test_n_vigente_escalonado_con_motivo(cur, operativo):
    e, hoy = operativo["estudio"], operativo["hoy"]
    d0 = hoy - dt.timedelta(days=3)
    r = tablero.operativo(cur, e["id"], d0.isoformat(), hoy.isoformat())
    n = r["n"]
    ajustes = db.todos(cur, """SELECT ocurrido_en, datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'pacer_ajuste'
                               ORDER BY ocurrido_en, id""", (e["id"],))
    antes = [a for a in ajustes if a["ocurrido_en"] < n["desde"]]
    dentro = [a for a in ajustes if a["ocurrido_en"] >= n["desde"]]
    # El escalón inicial es el N que regía al empezar el período, no uno interpolado.
    assert n["inicial"] == float(antes[-1]["datos"]["n_nuevo"])
    assert [x["n"] for x in n["escalones"]] == [float(a["datos"]["n_nuevo"]) for a in dentro]
    assert all(x["motivo"] for x in n["escalones"])
    assert {x["origen"] for x in n["escalones"]} == {"pacer", "supervisor"}


def test_proyeccion_cuenta_dias_de_campo():
    hoy = dt.date(2026, 12, 9)   # miércoles: los últimos cinco días de campo son jue, vie, sáb, lun y mar
    dias = [{"dia": hoy - dt.timedelta(days=k), "llamadas": 0 if (hoy - dt.timedelta(days=k)).weekday() == 6 else 50,
             "completas": 4} for k in range(10, -1, -1)]
    p = calc.proyeccion_cierre(dias, acumuladas=36, objetivo=60, hoy=hoy)
    assert p["estado"] == "estimada" and p["ritmo"] == 4.0 and p["dias_ritmo"] == 5
    assert p["faltan"] == 24 and p["dias_campo_restantes"] == 6
    # Cinco días de campo en seis de calendario (hay un domingo): cadencia 1,25; seis días de campo ≈ 7,5 → 8.
    assert p["fecha_estimada"] == dt.date(2026, 12, 8) + dt.timedelta(days=8)
    assert calc.proyeccion_cierre(dias, 60, 60, hoy)["estado"] == "alcanzado"
    assert calc.proyeccion_cierre(dias, 10, None, hoy)["estado"] == "sin_objetivo"
    assert calc.proyeccion_cierre([{"dia": hoy, "llamadas": 9, "completas": 3}], 3, 60, hoy)["estado"] == "sin_ritmo"


# ───────────────────────────── vista Sala ─────────────────────────────

def test_sala_coincide_con_productividad(cur, operativo):
    e, hoy = operativo["estudio"], operativo["hoy"]
    d0 = hoy - dt.timedelta(days=6)
    r = tablero.sala(cur, e["id"], d0.isoformat(), hoy.isoformat())
    lim = _limites(cur, e, d0, hoy)
    esperado = reportes.productividad(cur, e["id"], lim["t0"].isoformat(), lim["t1"].isoformat())
    assert [{k: v for k, v in f.items() if k != "completas_por_hora_texto"} for f in r["productividad"]] == esperado
    for f in r["productividad"]:
        # Cooperación y completas por hora, siempre en la misma fila.
        assert "cooperacion" in f and "completas_por_hora" in f
        coop = f["cooperacion"]
        if coop["denominador"] < 30:
            assert coop["texto"] == f"{coop['numerador']} de {coop['denominador']}" or coop["denominador"] == 0
            assert coop["porcentaje"] is False
    cal = r["calidad"]
    assert cal["total"]["muestras"] > 0
    assert cal["total"]["degradadas"]["numerador"] == 2 * cal["total"]["muestras"] // 3
    assert cal["total"]["por_turn"]["numerador"] == cal["total"]["muestras"] // 3
    assert cal["total"]["transcodifica"]["numerador"] == cal["total"]["muestras"] // 3
    assert [p["caso_id"] for p in r["parciales"]] == [p["caso_id"] for p in supervision.parciales(cur, e["id"])]


# ───────────────────────────── vista Muestra y cuotas ─────────────────────────────

def test_muestra_coincide_con_la_ficha_y_las_cuotas(cur, operativo):
    e = operativo["estudio"]
    cuotas.crear(cur, e["id"], {"nombre": "Mujeres", "condicion": {"op": "==", "args": [{"var": "SEXO"}, "2"]}, "objetivo": 20})
    r = tablero.muestra(cur, e["id"])
    ficha = reportes.ficha_tecnica(cur, e["id"], "parcial", r["hasta"].isoformat())
    assert r["tasas"] == ficha["tasas"]
    assert {d["codigo"]: d["casos"] for d in r["disposiciones_finales"]} == ficha["distribucion_disposiciones_finales"]
    assert r["completas_entregadas"] == ficha["completas_entregadas"]
    assert r["cuotas"] == cuotas.avance(cur, e["id"])
    assert all(d["etiqueta"] and not d["etiqueta"].startswith("tel_") for d in r["disposiciones_finales"])
    ag = r["agotamiento"]
    k = db.uno(cur, "SELECT count(*) FILTER (WHERE simbolo = 'EP') AS ep, count(*) AS n FROM invoke.clasificar_casos(%s, 'parcial')",
               (e["id"],))
    assert ag["en_proceso"] == k["ep"] and ag["en_proceso"] + ag["resueltos"] == k["n"]
    # Con la regla de los 30 casos: las tasas traen su denominador y su texto.
    for t in r["tasas"].values():
        assert "denominador" in t and "texto" in t


def test_agotamiento_del_pool():
    a = calc.agotamiento_pool({"en_proceso": 100, "sin_intentos": 40, "resueltos": 200, "completas": 50}, objetivo=80)
    assert a["completas_esperadas"] == 25 and a["faltan"] == 30 and a["alcanza"] is False
    a = calc.agotamiento_pool({"en_proceso": 200, "sin_intentos": 40, "resueltos": 200, "completas": 50}, objetivo=80)
    assert a["alcanza"] is True
    a = calc.agotamiento_pool({"en_proceso": 10, "sin_intentos": 10, "resueltos": 0, "completas": 0}, objetivo=80)
    assert a["completas_esperadas"] is None and a["alcanza"] is None


# ───────────────────────────── vista Resumen ─────────────────────────────

def test_resumen_una_fila_por_operativo_sin_nombres(cur, operativo, esc):
    e = operativo["estudio"]
    prueba = esc.estudio(es_estudio=False)
    filas = tablero.resumen(cur)
    fila = next(f for f in filas if f["id"] == e["id"])
    assert prueba["id"] not in [f["id"] for f in filas]
    ficha = reportes.ficha_tecnica(cur, e["id"], "parcial")
    assert fila["completas"] == ficha["completas_entregadas"]
    assert fila["tasa_respuesta"]["numerador"] == ficha["tasa_respuesta"]["numerador"]
    assert fila["tasa_respuesta"]["denominador"] == ficha["tasa_respuesta"]["denominador"]
    assert fila["abandono_real"] == ficha["abandono"]["abandono_real"]
    assert fila["dias_campo"] >= 5
    texto = json.dumps(filas, default=str)
    for u in operativo["encuestadores"]:
        assert u.nombre not in texto and "Ana" not in texto and "Beto" not in texto


# ───────────────────────────── exportación a Excel ─────────────────────────────

def _libro(contenido: bytes):
    import io

    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(contenido))


def _filas(ws) -> list[dict]:
    """Las filas de una hoja como diccionarios por encabezado."""
    filas = list(ws.iter_rows(values_only=True))
    return [dict(zip(filas[0], f)) for f in filas[1:]]


def _celda_tasa(t: dict):
    """Lo que tiene que haber en la celda de una tasa: el valor si da para porcentaje; si no, «x de y»."""
    return t["valor"] if t["porcentaje"] and t["valor"] is not None else t["texto"]


def test_excel_operativo_lleva_los_numeros_de_la_vista(cur, operativo):
    e, hoy = operativo["estudio"], operativo["hoy"]
    d = tablero.operativo(cur, e["id"], (hoy - dt.timedelta(days=6)).isoformat(), hoy.isoformat())
    contenido, nombre = tablero_excel.operativo(d, dt.datetime.now(TZ))
    assert nombre == f"tablero-{e['codigo']}-operativo-{hoy - dt.timedelta(days=6)}_{hoy}.xlsx"
    wb = _libro(contenido)
    assert wb.sheetnames == ["Ficha", "Resumen", "Por día", "Por franja", "N vigente", "Abandono por día y franja"]
    dias = _filas(wb["Por día"])
    assert len(dias) == len(d["serie"])
    for x, s in zip(dias, d["serie"]):
        assert x["Día"].date() == s["dia"]
        assert (x["Llamadas"], x["Intentos"], x["Descartadas"], x["Completas"], x["Acumuladas"]) == \
               (s["llamadas"], s["intentos"], s["descartadas"], s["completas"], s["acumuladas"])
        assert x["Abandono real"] == _celda_tasa(s["abandono"]["real"])
        assert x["Abandono reportado"] == _celda_tasa(s["abandono"]["reportada"])
        assert x["Contactabilidad"] == _celda_tasa(s["contactabilidad"])
    # La regla de los 30 casos: hay celdas «x de y» (días con poca base) y porcentajes con formato.
    ws = wb["Por día"]
    col = [c.value for c in ws[1]].index("Contactabilidad") + 1
    celdas = [ws.cell(row=i, column=col) for i in range(2, ws.max_row + 1)]
    assert any(isinstance(c.value, str) and " de " in c.value for c in celdas)
    franjas = _filas(wb["Por franja"])
    assert [f["Franja"] for f in franjas] == [("Fuera de franja" if f["franja"] == tablero.FUERA_DE_FRANJA else f["franja"])
                                             for f in d["por_franja"]]
    pct = [ws_c for ws_c in wb["Por franja"].iter_rows(min_row=2) for ws_c in ws_c if isinstance(ws_c.value, float)]
    assert pct and all(c.number_format == "0.0%" for c in pct)
    n = _filas(wb["N vigente"])
    assert [r["Motivo"] for r in n[1:]] == [x["motivo"] for x in d["n"]["escalones"]]
    assert n[0]["N"] == d["n"]["inicial"]
    resumen = {r["Indicador"]: r["Valor"] for r in _filas(wb["Resumen"])}
    assert resumen["Completas acumuladas"] == d["completas"]["acumuladas"]
    assert resumen["Descartadas"] == d["descartadas"]
    assert resumen["Abandono real"] == _celda_tasa(d["abandono"]["total"]["real"])


def test_excel_sala_muestra_y_resumen(cur, operativo):
    e, hoy = operativo["estudio"], operativo["hoy"]
    ahora = dt.datetime.now(TZ)
    d = tablero.sala(cur, e["id"], (hoy - dt.timedelta(days=6)).isoformat(), hoy.isoformat())
    wb = _libro(tablero_excel.sala(d, ahora)[0])
    prod = _filas(wb["Productividad"])
    assert [(r["Encuestador"], r["Completas"], r["Cooperación"], r["Completas por hora"]) for r in prod] == \
           [(f["nombre"], f["completas"], _celda_tasa(f["cooperacion"]), f["completas_por_hora"]) for f in d["productividad"]]
    assert _filas(wb["Calidad de audio"])[-1]["Muestras"] == d["calidad"]["total"]["muestras"]
    assert len(_filas(wb["Parciales"])) == len(d["parciales"])
    # Las horas quedan en la zona del estudio, sin zona (Excel no las admite).
    for r in _filas(wb["Parciales"]):
        assert r["Cuándo"].tzinfo is None

    m = tablero.muestra(cur, e["id"])
    wb = _libro(tablero_excel.muestra(m)[0])
    resumen = {r["Indicador"]: r["Valor"] for r in _filas(wb["Resumen"])}
    assert resumen["Completas entregadas"] == m["completas_entregadas"]
    assert [(r["Tasa"], r["Valor"], r["Numerador"], r["Denominador"]) for r in _filas(wb["Tasas"])] == \
           [(t["nombre"], _celda_tasa(t), t["numerador"], t["denominador"]) for t in m["tasas"].values()]
    assert sum(r["Casos"] for r in _filas(wb["Disposiciones finales"])) == sum(f["casos"] for f in m["disposiciones_finales"])

    filas = tablero.resumen(cur)
    contenido, nombre = tablero_excel.resumen(filas, ahora, "America/Montevideo")
    assert nombre == f"tablero-resumen-{ahora.date()}.xlsx"
    ops = _filas(_libro(contenido)["Operativos"])
    fila = next(r for r in ops if r["Código"] == e["codigo"])
    assert fila["Completas"] == next(f for f in filas if f["id"] == e["id"])["completas"]
    assert "Ana" not in json.dumps(ops, default=str) and "Beto" not in json.dumps(ops, default=str)


# ───────────────────────────── roles ─────────────────────────────

def pedir(ruta, uid, query=None):
    r = api.despachar(Peticion("GET", ruta, query or {}, b"", {"X-Dev-Uid": uid}))
    return r.estado, json.loads(r.cuerpo)


@pytest.mark.parametrize("rol,permitidas", [
    ("encuestador", set()),
    ("supervisor", {"sala"}),
    ("investigador", {"muestra"}),
    ("administrador", {"operativo", "sala", "muestra", "resumen"}),
])
def test_cada_vista_para_su_audiencia(conn, esc, monkeypatch, rol, permitidas):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio()
    u = esc.usuario("Quien", roles=(rol,))
    rutas = {"operativo": f"/api/estudios/{e['id']}/tablero/operativo", "sala": f"/api/estudios/{e['id']}/tablero/sala",
             "muestra": f"/api/estudios/{e['id']}/tablero/muestra", "resumen": "/api/tablero/resumen"}
    for vista, ruta in rutas.items():
        estado, cuerpo = pedir(ruta, u.uid)
        if vista in permitidas:
            assert estado == 200, (vista, cuerpo)
        else:
            assert estado == 403, (vista, cuerpo)
        # La exportación a Excel es la misma ruta: mismos roles.
        r = api.despachar(Peticion("GET", ruta, {"formato": "xlsx"}, b"", {"X-Dev-Uid": u.uid}))
        if vista in permitidas:
            assert r.estado == 200 and r.tipo == tablero_excel.TIPO_XLSX, vista
            assert r.cabeceras["Content-Disposition"].startswith('attachment; filename="tablero-')
            assert _libro(r.cuerpo).sheetnames[0] == "Ficha"
        else:
            assert r.estado == 403, vista


def test_periodo_invalido_es_400(conn, esc, monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio()
    adm = esc.usuario("Adm", roles=("administrador",))
    ruta = f"/api/estudios/{e['id']}/tablero/operativo"
    assert pedir(ruta, adm.uid, {"desde": "ayer"})[0] == 400
    assert pedir(ruta, adm.uid, {"desde": "2026-12-07", "hasta": "2026-12-01"})[0] == 400
    assert pedir("/api/estudios/999999/tablero/operativo", adm.uid)[0] == 404
    assert pedir(ruta, adm.uid, {"formato": "pdf"})[0] == 400


# ───────────────────────────── desempeño ─────────────────────────────

def _sql(cur, texto, params):
    """Varias sentencias con los mismos parámetros, una por una (psycopg no las acepta juntas)."""
    for sentencia in (x.strip() for x in texto.split(";\n")):
        if sentencia:
            cur.execute(sentencia, params)

def test_cada_vista_carga_en_menos_de_3_segundos(cur, esc):
    """1.500 casos trabajados y 30 días de campo, con el rollup frío (primera apertura)."""
    e = esc.estudio(franjas=FRANJAS, modo_discado="power", objetivo_completas=600)
    a, b = esc.usuario("Ana"), esc.usuario("Beto")
    cur.execute("RESET ROLE")   # la siembra masiva va por SQL, en orden cronológico, con los triggers de siempre
    _sql(cur, """
        INSERT INTO invoke.caso (estudio_id, guia_id, propiedades) SELECT %(e)s, %(g)s, '{}' FROM generate_series(1, 1500);
        INSERT INTO invoke.telefono (caso_id, estudio_id, numero)
          SELECT id, estudio_id, '09' || lpad(id::text, 7, '0') FROM invoke.caso WHERE estudio_id = %(e)s;
    """, {"e": e["id"], "g": e["guia_id"]})
    hoy = dt.datetime.now(TZ).date()
    # Cada caso: 3 llamadas en días crecientes (intento i el día c%10 + 10·(i-1)); la tercera contesta en
    # un tercio de los casos, esas atendidas en fila cada 12 minutos (un encuestador, un caso a la vez).
    _sql(cur, """
        CREATE TEMP TABLE plan AS
        WITH base AS (
          SELECT c.id AS caso_id, i AS intento, gen_random_uuid() AS llamada_id,
                 ((c.id %% 10) + 10 * (i - 1))::int AS d,
                 CASE WHEN i = 3 AND c.id %% 3 = 0 THEN 'contesta' WHEN (c.id + i) %% 11 = 0 THEN 'abandonada'
                      WHEN (c.id + i) %% 13 = 0 THEN 'descartada' WHEN (c.id + i) %% 17 = 0 THEN 'maquina'
                      ELSE 'no_contesta' END AS resultado
          FROM invoke.caso c CROSS JOIN generate_series(1, 3) i WHERE c.estudio_id = %(e)s
        )
        SELECT b.*, ((%(hoy)s::date - 30 + d)::timestamp
                     + CASE WHEN resultado = 'contesta'
                            THEN interval '9 h' + interval '12 min' * (row_number() OVER (PARTITION BY d, resultado = 'contesta' ORDER BY caso_id) - 1)
                            ELSE interval '9 h' + interval '1 min' * ((caso_id * 7 + intento) %% 660) END)
                    AT TIME ZONE 'America/Montevideo' AS t
        FROM base b;
        CREATE TEMP TABLE siembra AS
          SELECT 1 AS o, 'llamada_originada' AS tipo, t, caso_id, llamada_id, NULL::bigint AS participante_id,
                 jsonb_build_object('tipo', 'encuesta', 'modo', 'power', 'poblacion', CASE WHEN intento = 1 THEN 'fresco' ELSE 'reintento' END) AS datos
          FROM plan
          UNION ALL SELECT 2, 'llamada_conectada', t + interval '20 s', caso_id, llamada_id, %(a)s, '{}' FROM plan WHERE resultado = 'contesta'
          UNION ALL SELECT 2, 'llamada_descartada', t + interval '15 s', caso_id, llamada_id, NULL, '{}' FROM plan WHERE resultado = 'descartada'
          UNION ALL SELECT 3, 'llamada_finalizada', t + interval '5 min', caso_id, llamada_id,
                           CASE WHEN resultado = 'contesta' THEN %(a)s END, '{"causa": 16}' FROM plan WHERE resultado <> 'descartada'
          UNION ALL SELECT 4, 'disposicion_telefono', t + interval '6 min', caso_id, llamada_id, CASE WHEN resultado = 'contesta' THEN %(a)s END,
                           jsonb_build_object('codigo', CASE resultado WHEN 'contesta' THEN 4 WHEN 'abandonada' THEN 30
                                                                       WHEN 'maquina' THEN 31 ELSE 6 END)
          FROM plan WHERE resultado <> 'descartada'
          UNION ALL SELECT 5, 'disposicion_encuesta', t + interval '7 min', caso_id, llamada_id, %(a)s,
                           jsonb_build_object('codigo', CASE WHEN caso_id %% 2 = 0 THEN 3 ELSE 4 END, 'origen', 'encuestador')
          FROM plan WHERE resultado = 'contesta'
          UNION ALL SELECT 0, tipo, t, NULL, NULL, p, jsonb_build_object('sesion_id', s::text)
          FROM (SELECT gen_random_uuid() AS s, d, p FROM generate_series(0, 29) d CROSS JOIN unnest(ARRAY[%(a)s, %(b)s]::bigint[]) p) x
          CROSS JOIN LATERAL (VALUES ('sesion_iniciada', ((%(hoy)s::date - 30 + d)::timestamp + interval '8 h 59 min') AT TIME ZONE 'America/Montevideo'),
                                     ('sesion_finalizada', ((%(hoy)s::date - 30 + d)::timestamp + interval '21 h') AT TIME ZONE 'America/Montevideo')) v(tipo, t);
        INSERT INTO invoke.evento (tipo, ocurrido_en, registrado_en, estudio_id, caso_id, llamada_id, participante_id, datos)
          SELECT tipo, t, t, %(e)s, caso_id, llamada_id, participante_id, datos FROM siembra ORDER BY t, o
    """, {"e": e["id"], "hoy": hoy, "a": a.participante_id, "b": b.participante_id})
    # Un operativo de 30 días tiene estadísticas (autovacuum); una carga masiva recién hecha, no.
    cur.execute("ANALYZE")
    cur.execute("SET ROLE invoke_app")
    eventos = db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s", (e["id"],))["n"]
    assert eventos > 10000
    tiempos = {}
    for vista, fn in (("operativo", lambda: tablero.operativo(cur, e["id"])),
                      ("operativo (de nuevo)", lambda: tablero.operativo(cur, e["id"])),
                      ("sala", lambda: tablero.sala(cur, e["id"])),
                      ("muestra", lambda: tablero.muestra(cur, e["id"])),
                      ("resumen", lambda: tablero.resumen(cur)),
                      # C99, R99.10: el informe de inactividad de todos los estudios, en los 30 días.
                      ("informe de inactividad", lambda: inactividad.informe(
                          cur, {"desde": str(hoy - dt.timedelta(days=30)), "hasta": str(hoy)})["filas"])):
        t = time.perf_counter()
        r = fn()
        tiempos[vista] = time.perf_counter() - t
        assert r
    print("tiempos del tablero:", {k: round(v, 2) for k, v in tiempos.items()}, "eventos:", eventos)
    assert max(tiempos.values()) < 3.0, tiempos
