"""Exportación a Excel de las vistas del tablero (decisión abierta del encargo, P-22).

Cada libro baja lo mismo que muestra la vista, con los mismos números: se arma
desde el diccionario que ya devolvió invoke.servicios.tablero, sin volver a contar
nada. Una hoja por bloque de la vista, más una «Ficha» con el estudio, el período
y el momento del corte.

Las tasas respetan la regla de los 30 casos igual que la pantalla: con base
suficiente, la celda es un número con formato de porcentaje (sirve para pegar y
calcular); con menos, es el texto «x de y». Al lado van siempre numerador y
denominador.
"""
from __future__ import annotations

import datetime as dt
import io
from zoneinfo import ZoneInfo

TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FRANJA_FUERA = "fuera_de_franja"

def _es_tasa(v) -> bool:
    return isinstance(v, dict) and "texto" in v and "porcentaje" in v


class _Libro:
    def __init__(self, zona: str):
        from openpyxl import Workbook

        self.wb = Workbook()
        self.wb.remove(self.wb.active)
        self.zona = ZoneInfo(zona)

    def _celda(self, v):
        """(valor, formato) de una celda. Las fechas con zona pasan a la hora local del estudio."""
        if _es_tasa(v):
            if v["porcentaje"] and v["valor"] is not None:
                return v["valor"], "0.0%"
            return v["texto"], None
        if isinstance(v, dt.datetime):
            if v.tzinfo is not None:
                v = v.astimezone(self.zona).replace(tzinfo=None)
            return v, "yyyy-mm-dd hh:mm"
        if isinstance(v, dt.date):
            return v, "yyyy-mm-dd"
        if isinstance(v, dt.timedelta):        # C99: duraciones que se suman en Excel (una celda es un día)
            return v.total_seconds() / 86400, "[h]:mm:ss"
        if hasattr(v, "is_finite"):           # Decimal
            return float(v), None
        return v, None

    def hoja(self, titulo: str, columnas: list[str], filas: list[list], *, antes: list[list] = (),
             formatos: dict[str, str] | None = None) -> None:
        """Una hoja con el encabezado en negrita sobre naranja y las filas debajo, congelada bajo el encabezado.

        C104 (R104.5): `antes`, filas que van arriba del encabezado (la leyenda de la liquidación en A1, en negrita, y el
        mes y su estado); el encabezado baja y lo congelado también. `formatos`, el formato de número de cada columna
        por su título (montos en «#,##0.00», porcentajes en «0.00», horas en «[h]:mm»), que pisa el que elige la celda.
        Sin ninguno de los dos, la hoja es la misma de siempre."""
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter

        ws = self.wb.create_sheet(titulo[:31])
        for i, fila in enumerate(antes):
            ws.append([self._celda(v)[0] for v in fila])
            if i == 0:
                ws.cell(row=1, column=1).font = Font(bold=True)
        cab = len(antes) + 1
        ws.append(columnas)
        for c in ws[cab]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="E96436")
        por_columna = {i: (formatos or {}).get(t) for i, t in enumerate(columnas)}
        anchos = [len(str(c)) for c in columnas]
        # La fila se lleva a mano: ws.max_row recorre todas las celdas de la hoja y, preguntado por cada celda con
        # formato, volvía cuadrático el libro (3.000 filas del detalle de la liquidación, casi 40 s).
        n = cab
        for fila in filas:
            valores = [self._celda(v) for v in fila]
            ws.append([v for v, _ in valores])
            n += 1
            for i, (v, fmt) in enumerate(valores):
                fmt = (por_columna.get(i) if isinstance(v, (int, float)) and not isinstance(v, bool) else None) or fmt
                if fmt:
                    ws.cell(row=n, column=i + 1).number_format = fmt
                if i < len(anchos):
                    anchos[i] = max(anchos[i], min(60, len(str(v)) if v is not None else 0))
        for i, a in enumerate(anchos):
            ws.column_dimensions[get_column_letter(i + 1)].width = max(10, a + 2)
        ws.freeze_panes = f"A{cab + 1}"

    def ficha(self, vista: str, est: dict | None, periodo: str, corte, notas: list[str]) -> None:
        filas = [["Vista", vista]]
        if est:
            filas += [["Estudio", f"{est['codigo']} · {est['nombre']}"], ["Modo de discado", est["modo_discado"]]]
        filas += [["Período", periodo], ["Cifras al", corte]]
        filas += [["Nota", n] for n in notas]
        self.hoja("Ficha", ["Campo", "Valor"], filas)

    def bytes(self) -> bytes:
        out = io.BytesIO()
        self.wb.save(out)
        return out.getvalue()


NOTA_GENERAL = ("Cifras del tablero de operativos, calculadas sobre los hechos registrados con las mismas "
                "funciones que los reportes. Con menos de 30 casos en la base, la tasa se escribe «x de y».")


def _franja(nombre: str) -> str:
    return "Fuera de franja" if nombre == FRANJA_FUERA else nombre


def _base(t: dict) -> list:
    return [t["numerador"], t["denominador"]]


def _periodo(p: dict) -> str:
    return str(p["desde"]) if p["desde"] == p["hasta"] else f"{p['desde']} a {p['hasta']}"


def _dur(segundos) -> dt.timedelta | None:
    return None if segundos is None else dt.timedelta(seconds=int(segundos))


def _nombre(est: dict, vista: str, p: dict | None) -> str:
    sufijo = "" if p is None else (f"-{p['desde']}" if p["desde"] == p["hasta"] else f"-{p['desde']}_{p['hasta']}")
    return f"tablero-{est['codigo']}-{vista}{sufijo}.xlsx"


# ───────────────────────────── por vista ─────────────────────────────

def operativo(d: dict, ahora: dt.datetime) -> tuple[bytes, str]:
    est, c, auto = d["estudio"], d["completas"], d["estudio"]["discador_automatico"]
    libro = _Libro(est["zona_horaria"])
    libro.ficha("Operativo", est, _periodo(d["periodo"]), ahora,
                [NOTA_GENERAL, d["abandono"]["nota"],
                 "Descartadas: llamadas que el discador soltó sin encuestador; no son intentos ni abandonos.",
                 "Fallas de red: llamadas no atendidas que terminaron por una falla de la red del operador "
                 "(causas Q.850 34, 38, 41 y 42).",
                 c["proyeccion"]["advertencia"]])
    pr = c["proyeccion"]
    resumen = [
        ["Completas acumuladas", c["acumuladas"]], ["Objetivo de completas", c["objetivo"]],
        ["Completas en el período", c["en_periodo"]], ["Completas de origen fuera de marco en el período", c["fuera_marco_en_periodo"]],
        ["Días de campo del operativo", d["dias_campo"]],
        ["Proyección", pr["estado"]], ["Fecha estimada de cierre", pr["fecha_estimada"]],
        ["Ritmo (completas por día de campo)", pr["ritmo"]], ["Días de campo usados para el ritmo", pr["dias_ritmo"]],
        ["Descartadas", d["descartadas"]], ["Fallas de red", d["fallas_red"]], ["Contactabilidad", d["contactabilidad"]],
    ]
    if auto:
        ab = d["abandono"]["total"]
        resumen += [["Abandono real", ab["real"]], ["Abandono reportado", ab["reportada"]],
                    ["Objetivo de abandono", {"valor": d["abandono"]["objetivo"], "texto": "", "porcentaje": True}],
                    ["AMD: detectadas como máquina", d["amd"]["detectadas"]], ["AMD: falsos positivos (32)", d["amd"]["falsos_positivos"]],
                    ["AMD: tasa de falsos positivos", d["amd"]["tasa_falsos_positivos"]]]
    ina = d.get("inactividad")
    if ina:      # C99, R99.9: tiempo y tramos, no una tasa
        resumen += [["Tiempo asignado a encuestadores", _dur(ina["asignado_s"])], ["Tiempo inactivo", _dur(ina["inactivo_s"])],
                    ["Tramos inactivos", ina["tramos"]]]
    resumen += [["Frescos entregados", d["reparto"]["efectivo"]], ["Frescos", d["reparto"]["frescos"]],
                ["Reintentos", d["reparto"]["reintentos"]],
                ["Proporción de frescos configurada", {"valor": d["reparto"]["configurada"], "texto": "", "porcentaje": True}]]
    libro.hoja("Resumen", ["Indicador", "Valor"], resumen)

    cab_ab = ["Abandono real", "Abandonadas", "Abandono reportado", "Conectadas", "Falsos positivos AMD"] if auto else []

    def fila_ab(x: dict) -> list:
        return [x["abandono"]["real"], x["abandonadas"], x["abandono"]["reportada"], x["conectadas"], x["fp_amd"]] if auto else []

    libro.hoja("Por día",
               ["Día", "Llamadas", "Intentos", "Contactos humanos", "Contactabilidad", *cab_ab, "Descartadas",
                "Fallas de red", "Completas", "Acumuladas", "Frescos", "Reintentos"],
               [[s["dia"], s["llamadas"], s["intentos"], s["contactos_humanos"], s["contactabilidad"], *fila_ab(s),
                 s["descartadas"], s["fallas_red"], s["completas"], s["acumuladas"], s["frescos"], s["reintentos"]]
                for s in d["serie"]])
    libro.hoja("Por franja",
               ["Franja", "Llamadas", "Intentos", "Contactos humanos", "Contactabilidad", *cab_ab, "Descartadas",
                "Completas", "Frescos", "Reintentos"],
               [[_franja(f["franja"]), f["llamadas"], f["intentos"], f["contactos_humanos"], f["contactabilidad"], *fila_ab(f),
                 f["descartadas"], f["completas"], f["frescos"], f["reintentos"]] for f in d["por_franja"]])
    if auto:
        n = d["n"]
        libro.hoja("N vigente", ["Cuándo", "N anterior", "N", "Quién", "Motivo"],
                   [[n["desde"], None, n["inicial"], "vigente al empezar el período", ""]] +
                   [[e["t"], e["n_anterior"], e["n"], e["origen"], e["motivo"]] for e in n["escalones"]])
        libro.hoja("Abandono por día y franja", ["Día", "Franja", "Abandono real", "Numerador", "Denominador"],
                   [[g["dia"], _franja(g["franja"]), g["abandono"]["real"], *_base(g["abandono"]["real"])] for g in d["abandono"]["grilla"]])
    return libro.bytes(), _nombre(est, "operativo", d["periodo"])


def _nota_neta(n: dict | None) -> str:
    """C94, R94.6: la duración neta media por caso del estudio, en la ficha del libro de la sala (segundos, como el hueco)."""
    if not n or n.get("media_s") is None:
        return "Duración neta media por caso del estudio: sin casos trabajados en el período."
    return (f"Duración neta media por caso del estudio: {n['media_s']} s, sobre {n['casos']} casos trabajados "
            "(tiempo asignado menos inactividad; la escucha del supervisor no suma).")


def sala(d: dict, ahora: dt.datetime) -> tuple[bytes, str]:
    est, q = d["estudio"], d["calidad"]
    libro = _Libro(est["zona_horaria"])
    libro.ficha("Sala", est, _periodo(d["periodo"]), ahora,
                [NOTA_GENERAL, "Cooperación y completas por hora se leen juntas: una sola empuja a la sala en la dirección equivocada.",
                 f"Red degradada: pérdida mayor a {q['umbral_perdida_pct']} % o jitter mayor a {q['umbral_jitter_ms']} ms.",
                 _nota_neta(d.get("duracion_neta"))])
    libro.hoja("Productividad",
               ["Encuestador", "Horas de sesión", "Horas en llamada", "Ocupación", "Intentos", "Contactos", "Completas",
                "Interrumpidas", "Rechazos", "Agendadas", "Cooperación", "Completas por hora", "Casos fuera de marco creados",
                "Casos trabajados", "Duración neta media (s)"],
               [[f["nombre"], f["horas_sesion"], f["horas_en_llamada"],
                 None if f["ocupacion"] is None else {"valor": f["ocupacion"], "texto": "", "porcentaje": True},
                 f["intentos"], f["contactos"], f["completas"], f["interrumpidas"], f["rechazos"], f["agendadas"],
                 f["cooperacion"], f["completas_por_hora"], f["fuera_marco_creados"],
                 f.get("casos_trabajados"), f.get("duracion_neta_media_s")] for f in d["productividad"]])
    filas_q = [[f["nombre"], f["muestras"], f["degradadas"], f["por_turn"], f["transcodifica"]] for f in q["por_encuestador"]]
    if filas_q:
        t = q["total"]
        filas_q.append(["Total", t["muestras"], t["degradadas"], t["por_turn"], t["transcodifica"]])
    libro.hoja("Calidad de audio", ["Encuestador", "Muestras", "Red degradada", "Por TURN", "En Opus (transcodifica)"], filas_q)
    libro.hoja("Parciales", ["Caso", "Encuestador", "Cuándo", "Motivo", "Respuestas"],
               [[p.get("identificador") or p["caso_id"], p["encuestador"], p["ocurrido_en"], p["motivo"], p["respuestas"]]
                for p in d["parciales"]])
    libro.hoja("Fuera de marco", ["Encuestador", "Creados", "Completas", "Conversión", "Se desvía de la sala"],
               [[f["nombre"], f["creados"], f["completas"], f["conversion"],
                 "sí" if f.get("desviado") else "no"] for f in d["fuera_de_marco"]])
    pu = d["puesto"]
    libro.hoja("Del caso a la llamada", ["Quién originó la llamada", "Llamadas", "Mediana (s)", "Percentil 90 (s)"],
               [[_QUIEN[h["disparo"]], h["llamadas"], h["mediana_s"], h["p90_s"]] for h in pu["hueco"]])
    libro.hoja("Devueltos a la cola", ["Encuestador", "Casos devueltos"],
               [[f["nombre"], f["salteos"]] for f in pu["salteos"]] +
               ([["Total", pu["salteos_total"]]] if pu["salteos"] else []) +
               [["Liberados solos por no tener número discable (no cuentan)", pu["liberados_por_sistema"]]])
    libro.hoja("Interrumpidas por motivo", ["Motivo", "Casos", "Proporción"],
               [[f["motivo"], f["casos"], f["proporcion"]] for f in pu["interrumpidas"]])
    # C99, R99.9: el tiempo asignado y lo inactivo de cada encuestador en el período, del reloj compartido.
    ina = d.get("inactividad")
    if ina:
        t = ina["total"]
        libro.hoja("Inactividad", ["Encuestador", "Tiempo logueado", "Tiempo asignado", "Tiempo inactivo", "Tramos inactivos"],
                   [[f["nombre"], _dur(f["logueado_s"]), _dur(f["asignado_s"]), _dur(f["inactivo_s"]), f["tramos"]]
                    for f in ina["por_encuestador"]] +
                   ([["Total", _dur(t["logueado_s"]), _dur(t["asignado_s"]), _dur(t["inactivo_s"]), t["tramos"]]]
                    if ina["por_encuestador"] else []))
    # C60, R60.8: las correcciones del período, por el encuestador del intento corregido.
    co = d.get("correcciones") or []
    libro.hoja("Correcciones", ["Encuestador", "Intentos corregidos", "Pasaron a completa", "Dejaron de ser completa"],
               [[f["nombre"], f["correcciones"], f["a_completa"], f["de_completa"]] for f in co] +
               ([["Total", sum(f["correcciones"] for f in co), sum(f["a_completa"] for f in co),
                  sum(f["de_completa"] for f in co)]] if co else []))
    return libro.bytes(), _nombre(est, "sala", d["periodo"])


_QUIEN = {"automatico": "Salió sola (disparo automático)", "encuestador": "La originó el encuestador"}


def muestra(d: dict) -> tuple[bytes, str]:
    est = d["estudio"]
    libro = _Libro(est["zona_horaria"])
    notas = [NOTA_GENERAL] + [n for n in (d["aviso_prueba"], d["advertencia_comparabilidad"], d["aviso_corte"]) if n]
    libro.ficha("Muestra y cuotas", est, "corte parcial", d["hasta"], notas)
    libro.hoja("Resumen", ["Indicador", "Valor"],
               [["Tamaño del marco", d["tamano_marco"]], ["Casos trabajados", d["casos_trabajados"]],
                ["Completas entregadas", d["completas_entregadas"]], ["Completas de origen fuera de marco", d["completas_fuera_de_marco"]]])
    libro.hoja("Cuotas", ["Cuota", "Activa", "Objetivo", "Logradas", "Logradas fuera de marco", "Avance"],
               [[q["nombre"], "sí" if q["activa"] else "no", q["objetivo"], q["logradas"], q["logradas_fuera_marco"],
                 None if not q["objetivo"] else {"valor": q["logradas"] / q["objetivo"], "texto": "", "porcentaje": True}]
                for q in d["cuotas"]])
    libro.hoja("Tasas", ["Tasa", "Valor", "Numerador", "Denominador"],
               [[t["nombre"], t, *_base(t)] for t in d["tasas"].values()])
    libro.hoja("Disposiciones finales", ["Disposición", "Código", "Casos"],
               [[f["etiqueta"], f["codigo"], f["casos"]] for f in d["disposiciones_finales"]])
    a = d["agotamiento"]
    libro.hoja("Agotamiento", ["Indicador", "Valor"],
               [["Casos en proceso", a["en_proceso"]], ["Sin ningún intento", a["sin_intentos"]], ["Casos resueltos", a["resueltos"]],
                ["Completas", a["completas"]], ["Completas por caso resuelto", a["rendimiento"]],
                ["Completas esperadas del pool", a["completas_esperadas"]], ["Faltan para el objetivo", a["faltan"]],
                ["¿Alcanza?", None if a["alcanza"] is None else ("sí" if a["alcanza"] else "no")],
                ["Supuesto", "Los casos en proceso rinden como los ya resueltos."]])
    g = d["agendas"]
    libro.hoja("Agendas hard", ["Indicador", "Valor", "Numerador", "Denominador"],
               [["Agendas con la ventana terminada", g["agendas"], None, None],
                ["Agendas marcadas hard", g["parte_hard"], *_base(g["parte_hard"])],
                ["Hard llamadas dentro de su ventana", g["cumplimiento_hard"], *_base(g["cumplimiento_hard"])]])
    f = d["fuera_de_marco"]
    libro.hoja("Fuera de marco por origen", ["Origen", "Casos", "Completas"],
               [[o["origen"], o["casos"], o["completas"]] for o in f["por_origen"]])
    libro.hoja("Composición por estrato", ["Estrato", "Completas", "Completas fuera de marco", "Proporción", "Supera el umbral"],
               [[x["estrato"], x["completas"], x["completas_fuera_marco"],
                 {"valor": float(x["proporcion"]), "texto": "", "porcentaje": True}, "sí" if x["en_alerta"] else "no"]
                for x in f["alertas_por_estrato"]])
    # C93, R93.12: los reemplazos, solo si el estudio usa suplentes.
    s = d.get("suplentes")
    if s:
        libro.hoja("Suplentes", ["Indicador", "Valor"],
                   [["Modo", _MODOS_SUPLENTES.get(s["modo"], s["modo"])], ["Reemplazos pedidos", s["pedidos"]],
                    ["Cubiertos", s["cubiertos"]], ["No cubiertos", s["no_cubiertos"]],
                    ["Casos en las guías de suplentes", s["reserva"]], ["Suplentes sin usar", s["reserva_sin_usar"]]]
                   + ([["Aviso", s["aviso"]]] if s["aviso"] else []))
    return libro.bytes(), _nombre(est, "muestra", None)


_MODOS_SUPLENTES = {"uno_a_uno": "Uno a uno", "cuota": "Por cuota", "libre": "Libre"}


def resumen(filas: list[dict], ahora: dt.datetime, zona: str) -> tuple[bytes, str]:
    libro = _Libro(zona)
    libro.ficha("Resumen", None, "operativos abiertos", ahora,
                [NOTA_GENERAL, "Cada estudio tiene su marco: las tasas no se comparan entre filas."])
    libro.hoja("Operativos", ["Código", "Estudio", "Estado", "Modo de discado", "Días de campo", "Completas", "Objetivo",
                              "Avance", "Tasa de respuesta", "Abandono real", "Fecha estimada", "Proyección", "Correcciones",
                              "Tiempo inactivo", "Tramos inactivos"],
               [[f["codigo"], f["nombre"], f["estado"], f["modo_discado"], f["dias_campo"], f["completas"], f["objetivo"],
                 f["avance"], f["tasa_respuesta"], f["abandono_real"], f["fecha_estimada"], f["proyeccion"],
                 f.get("correcciones", 0), _dur(f.get("inactivo_s")), f.get("tramos_inactivos")] for f in filas])
    hoy = ahora.astimezone(ZoneInfo(zona)).date()
    return libro.bytes(), f"tablero-resumen-{hoy}.xlsx"


def inactividad(d: dict) -> tuple[bytes, str]:
    """C99, R99.10: el informe de inactividad (invoke.servicios.inactividad.informe), con los mismos números que el
    json y el CSV: una ficha y una hoja con una fila por encuestador y día, las duraciones en [h]:mm:ss."""
    f = d["filtro"]
    libro = _Libro(d["zona"])
    periodo = str(f["desde"]) if f["desde"] == f["hasta"] else f"{f['desde']} a {f['hasta']}"
    libro.hoja("Ficha", ["Campo", "Valor"],
               [["Vista", "Inactividad por encuestador y día"], ["Período", periodo],
                ["Estudios", ", ".join(f["estudios_codigos"]) or "todos"], ["Zona horaria", d["zona"]],
                ["Cifras al", d["corte"]]] + [["Nota", n] for n in d["notas"]])
    t = d["totales"]
    # C107, R107.4: las columnas las decide el informe (una por tipo de pausa con tiempo en el período y las horas
    # trabajadas, después de las de C99).
    cols = [c["campo"] for c in d["columnas"]]

    def celda(x: dict, c: str):
        return _dur(x.get(c)) if c.endswith("_s") else x.get(c)

    total = {**t, "encuestador": "Total"}
    libro.hoja("Inactividad por día", [c["titulo"] for c in d["columnas"]],
               [[celda(x, c) for c in cols] for x in d["filas"]] +
               ([[celda(total, c) for c in cols]] if d["filas"] else []))
    return libro.bytes(), d["nombre"]["xlsx"]


def mis_numeros(d: dict, nombre: str, ahora: dt.datetime, zona: str) -> tuple[bytes, str]:
    """C54, R54.6: «Mis números» del encuestador, con el mismo patrón que las vistas del tablero."""
    libro = _Libro(zona)
    libro.ficha("Mis números", None, _periodo(d), ahora,
                [f"Encuestador: {nombre}", "Cada estudio cuenta sus días en su zona horaria.",
                 "Completas, horas de sesión y completas por hora van juntas: ninguna sola evalúa a un encuestador."])
    filas = [[f["codigo"], f["nombre"], f["completas"], f["horas_sesion"], f["completas_por_hora"]] for f in d["estudios"]]
    t = d["total"]
    filas.append(["", "Total", t["completas"], t["horas_sesion"], t["completas_por_hora"]])
    libro.hoja("Rendimiento", ["Código", "Estudio", "Completas", "Horas de sesión", "Completas por hora"], filas)
    libro.hoja("Resultado de la línea", ["Código", "Disposición", "Las puse yo", "Las puso el sistema", "Total"],
               [[f["codigo"], f["etiqueta"], f["encuestador"], f["sistema"], f["total"]] for f in d["telefono"]])
    libro.hoja("Resultado de la encuesta", ["Código", "Disposición", "Llamadas"],
               [[f["codigo"], f["etiqueta"], f["total"]] for f in d["encuesta"]])
    sufijo = d["desde"] if d["desde"] == d["hasta"] else f"{d['desde']}_{d['hasta']}"
    return libro.bytes(), f"mis-numeros-{sufijo}.xlsx"
