import json
from datetime import date, datetime, timezone
from unittest.mock import MagicMock

from botocore.exceptions import ClientError
from backend.estadisticas_eventos import actualizar, calcular, consultar, procesar

HOY = date(2026, 11, 25)
AHORA = datetime(2026, 11, 25, 8, tzinfo=timezone.utc)
TAREAS = [{"materia_id": "m", "estado": "completada"}] * 3
OBJETIVOS = [{"materia_id": "m", "estado": "completado"}]
SESIONES = [{"materia_id": "m", "fecha": f"2026-11-{dia}", "duracion_minutos": 100} for dia in (23, 24, 25)]


def fuentes():
    tablas = [MagicMock() for _ in range(3)]
    for tabla, items in zip(tablas, (TAREAS, OBJETIVOS, SESIONES)):
        tabla.query.return_value = {"Items": items}
    return tablas


def registro(id="1", body=None):
    return {"messageId": id, "body": body if body is not None else json.dumps({"version": 1, "tabla": "studyflow-tareas", "usuario_id": "u", "evento_id": "e", "tipo": "TAREA_CREADA"})}


def test_calculo_y_logros():
    m, l = calcular(TAREAS, OBJETIVOS, SESIONES, HOY)
    assert m["minutos_totales"] == 300 and m["mejor_racha"] == 3
    assert m["porcentaje_tareas"] == 100 and m["porcentaje_objetivos"] == 100
    assert m["por_materia"][0]["minutos"] == 300
    assert len(l) == 5 and m["ultimos_7_dias"][-1]["minutos"] == 100


def test_usuario_sin_registros():
    m, l = calcular([], [], [], HOY)
    assert not l and m["porcentaje_tareas"] == 0 and m["minutos_totales"] == 0
    assert len(m["ultimos_7_dias"]) == 7


def test_recalcular_edicion_eliminacion():
    m, l = calcular(TAREAS[:1], [], SESIONES[:1], HOY)
    assert m["minutos_totales"] == 100 and m["total_tareas"] == 1
    assert l == ["primera_sesion"]


def test_paginacion():
    t = MagicMock()
    t.query.side_effect = [{"Items": [1], "LastEvaluatedKey": {"usuario_id": "u"}}, {"Items": [2]}]
    assert consultar(t, "u") == [1, 2]
    assert t.query.call_args.kwargs["ConsistentRead"] is True
    assert t.query.call_args.kwargs["ExclusiveStartKey"] == {"usuario_id": "u"}


def test_repeticion_no_duplica_logros_ni_minutos():
    d = MagicMock()
    d.get_item.return_value = {}
    a = actualizar("u", fuentes(), d, AHORA)
    d.get_item.return_value = {"Item": a}
    b = actualizar("u", fuentes(), d, AHORA)
    assert a["estadisticas"] == b["estadisticas"] and a["logros"] == b["logros"]
    assert d.put_item.call_args.kwargs["ExpressionAttributeValues"] == {":r": a["revision"]}


def test_conservar_logro_tras_eliminar():
    d = MagicMock()
    d.get_item.return_value = {"Item": {"revision": "r", "logros": {"cinco_horas": "fecha-original"}}}
    ts = fuentes()
    ts[2].query.return_value = {"Items": []}
    a = actualizar("u", ts, d, AHORA)
    assert a["estadisticas"]["minutos_totales"] == 0
    assert a["logros"]["cinco_horas"] == "fecha-original"


def test_conflicto_reintenta_consultas():
    d = MagicMock()
    d.get_item.side_effect = [{}, {"Item": {"revision": "otro", "logros": {}}}]
    d.put_item.side_effect = [ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem"), {}]
    ts = fuentes()
    actualizar("u", ts, d, AHORA)
    assert all(t.query.call_count == 2 for t in ts)


def test_fallo_parcial():
    d = MagicMock()
    d.get_item.return_value = {}
    r = procesar({"Records": [registro(), registro("2", "no-json")]}, fuentes(), d, AHORA)
    assert r == {"batchItemFailures": [{"itemIdentifier": "2"}]}
    assert d.put_item.call_count == 1
