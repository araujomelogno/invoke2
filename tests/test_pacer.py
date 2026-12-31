"""Lazo del discador (Fases 2 y 3) y traducción de telefonía. Lógica pura."""
from invoke.dominio import pacer as pc
from invoke.dominio import telefonia as tel

POWER = pc.ParametrosEstudio("power", n_inicial=1.5, n_maximo=3.0, abandono_objetivo=0.03, ajuste_automatico=True)
PRED = pc.ParametrosEstudio("predictivo", n_inicial=1.5, n_maximo=3.0, abandono_objetivo=0.03, ajuste_automatico=True)


def obs(**k):
    base = dict(agentes_disponibles=10, llamadas_en_curso=0, tasa_contacto=0.41, intentos_observados=462,
                abandonadas_ventana=0, conectadas_ventana=100, fp_amd_ventana=0, ocio_promedio_s=30)
    base.update(k)
    return pc.Observacion(**base)


def test_power_deriva_n_de_la_tasa_de_contacto():
    d = pc.decidir(POWER, obs(), None)
    assert d.n == round(1 / 0.41, 2) and d.a_originar == int(10 * d.n)


def test_power_respeta_n_maximo_y_llamadas_en_curso():
    d = pc.decidir(POWER, obs(tasa_contacto=0.1, llamadas_en_curso=5), None)
    assert d.n == 3.0 and d.a_originar == 25


def test_power_sin_muestra_usa_n_inicial():
    d = pc.decidir(POWER, obs(intentos_observados=10), None)
    assert d.n == 1.5


def test_power_n_fijo():
    p = pc.ParametrosEstudio("power", 1.2, 3.0, 0.03, ajuste_automatico=False)
    assert pc.decidir(p, obs(), None).n == 1.2


def test_predictivo_baja_rapido_sube_lento():
    alto = pc.decidir(PRED, obs(abandonadas_ventana=8, conectadas_ventana=92), 2.0)
    assert alto.n == 1.5                                  # -25 %
    bajo = pc.decidir(PRED, obs(abandonadas_ventana=1, conectadas_ventana=99), 2.0)
    assert bajo.n == 2.05                                 # +0,05
    assert (2.0 - alto.n) > (bajo.n - 2.0) * 5


def test_predictivo_usa_abandono_real_con_falsos_positivos():
    # 2 % reportado, pero con FP del AMD supera el 3 %: tiene que bajar.
    d = pc.decidir(PRED, obs(abandonadas_ventana=2, conectadas_ventana=98, fp_amd_ventana=2), 2.0)
    assert d.n < 2.0


def test_predictivo_cae_a_power_con_pocos_agentes():
    d = pc.decidir(PRED, obs(agentes_disponibles=5), 2.5)
    assert d.modo_efectivo == "power" and "cae a power" in d.motivo


def test_modos_sin_pacer():
    assert pc.decidir(pc.ParametrosEstudio("preview", 1.5, 3, 0.03, True), obs(), None).a_originar == 0


def test_telefonia():
    assert tel.disposicion_por_fin(atendida=False, conectada=False, amd=None, causa=17, abandonada=False, con_falla_de_red=True) == tel.OCUPADO
    assert tel.disposicion_por_fin(atendida=False, conectada=False, amd=None, causa=1, abandonada=False, con_falla_de_red=True) == tel.FUERA_DE_SERVICIO
    assert tel.disposicion_por_fin(atendida=True, conectada=False, amd="MACHINE", causa=16, abandonada=False, con_falla_de_red=True) == tel.CONTESTADOR_DETECTADO
    assert tel.disposicion_por_fin(atendida=True, conectada=False, amd="HUMAN", causa=16, abandonada=True, con_falla_de_red=True) == tel.ABANDONADA
    assert tel.disposicion_por_fin(atendida=True, conectada=True, amd="HUMAN", causa=16, abandonada=False, con_falla_de_red=True) is None
    assert tel.disposicion_por_fin(atendida=False, conectada=False, amd=None, causa=None, abandonada=False, con_falla_de_red=True) == tel.NO_CONTESTA


# ─────────────── DI-135: el cambio de N se compara en centésimas, no en coma flotante ───────────────

def _como_la_base(n: float) -> float:
    """Lo que vuelve de `estudio.n_vigente` (numeric(4,2)) leído como float."""
    from decimal import Decimal
    return float(Decimal(repr(n)).quantize(Decimal("0.01")))


def test_cada_escalon_de_subida_se_escribe():
    """Antes, `abs(d.n - n_actual) >= 0.05` daba False en 108 de los 180 valores de la grilla de
    0,05 entre 1 y 10 (1,15 − 1,10 = 0,0499…): el lazo calculaba la subida y no la guardaba."""
    assert pc.SUBIDA >= pc.UMBRAL_CAMBIO
    p = pc.ParametrosEstudio("predictivo", n_inicial=1.0, n_maximo=10.0, abandono_objetivo=0.03, ajuste_automatico=True)
    for c in range(100, 995):
        n = _como_la_base(c / 100)
        nuevo, _ = pc.ajustar_predictivo(n, p, obs())
        assert nuevo == round(n + pc.SUBIDA, 2)
        assert pc.cambio_significativo(nuevo, n, p), n


def _lazo(p, n, observacion, vueltas=200):
    """El pacer de punta a punta, sin base: decide, y guarda N solo si el cambio es significativo."""
    for _ in range(vueltas):
        d = pc.decidir(p, observacion, n)
        if pc.cambio_significativo(d.n, n, p):
            n = _como_la_base(d.n)
    return n


def test_el_predictivo_sube_hasta_n_maximo_desde_cualquier_n():
    p = pc.ParametrosEstudio("predictivo", n_inicial=1.0, n_maximo=3.0, abandono_objetivo=0.03,
                             ajuste_automatico=True, min_agentes_predictivo=8)
    for c in range(100, 300):
        assert _lazo(p, _como_la_base(c / 100), obs()) == 3.0, c / 100


def test_el_predictivo_baja_hasta_n_minimo():
    p = pc.ParametrosEstudio("predictivo", n_inicial=1.0, n_maximo=3.0, abandono_objetivo=0.03,
                             ajuste_automatico=True, min_agentes_predictivo=8)
    alto = obs(abandonadas_ventana=8, conectadas_ventana=92)
    for c in range(100, 301):
        assert _lazo(p, _como_la_base(c / 100), alto) == 1.0, c / 100


def test_un_cambio_chico_no_se_escribe():
    """El umbral sigue: el N de power, que sale de la tasa de contacto, no se reescribe por centésimas."""
    assert not pc.cambio_significativo(2.43, 2.41, POWER)
    assert not pc.cambio_significativo(2.41, _como_la_base(2.41), POWER)
    assert pc.cambio_significativo(2.46, 2.41, POWER)
    assert pc.cambio_significativo(1.5, None, POWER)
    # En un extremo, aunque sea chico: si no, 2,98 nunca llegaría a 3.
    assert pc.cambio_significativo(3.0, 2.98, POWER) and pc.cambio_significativo(1.0, 1.02, POWER)
