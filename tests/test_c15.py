"""C15: los filtros de los listados. La lógica del filtro corre en el navegador y se prueba en
tests/js/filtro.test.mjs; acá, lo que el servidor tuvo que sumar para que un listado se pueda filtrar
por lo que el pedido dice (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md, C15)."""
import uuid

from invoke import db
from invoke.servicios import supervision


def test_la_revision_de_amd_trae_el_identificador_del_caso(cur, esc):
    # «Revisión de AMD — busca en: identificador del caso». El listado solo traía el caso_id.
    e = esc.estudio()
    caso = esc.caso(e, identificador="CASO-00042")
    ll = str(uuid.uuid4())
    db.evento(cur, "llamada_originada", estudio_id=e["id"], caso_id=caso["id"], llamada_id=ll,
              datos={"numero": "099123456", "modo": e["modo_discado"], "tipo": "encuesta"})
    db.evento(cur, "grabacion", estudio_id=e["id"], caso_id=caso["id"], llamada_id=ll, datos={"archivo": f"llamada-{ll}"})
    db.evento(cur, "disposicion_telefono", estudio_id=e["id"], caso_id=caso["id"], llamada_id=ll, datos={"codigo": 31})
    filas = supervision.revision_amd(cur, e["id"])
    assert [str(f["llamada_id"]) for f in filas] == [ll]
    assert filas[0]["identificador"] == "CASO-00042"
