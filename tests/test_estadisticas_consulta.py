import json
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch
from backend.estadisticas_consulta import consultar

AHORA = datetime(2026, 11, 25, 8, tzinfo=timezone.utc)
EVENTO = {"httpMethod": "GET", "requestContext": {"authorizer": {"claims": {"sub": "propio"}}}, "queryStringParameters": {"usuario_id": "ajeno"}}
ITEM = {"usuario_id": "propio", "revision": "privada", "estadisticas": {"fecha_corte": "2026-11-25", "minutos_totales": Decimal(180)}, "logros": {"primera_sesion": "fecha"}, "actualizado_en": "fecha"}


def test_consulta_usa_claim_y_serializa():
    tabla = MagicMock()
    tabla.get_item.return_value = {"Item": ITEM}
    r = consultar(EVENTO, [], tabla, AHORA)
    assert r["statusCode"] == 200
    assert r["headers"]["Access-Control-Allow-Origin"] == "*"
    assert json.loads(r["body"]) == {"estadisticas": {"fecha_corte": "2026-11-25", "minutos_totales": 180}, "logros": ITEM["logros"], "actualizado_en": "fecha"}
    tabla.get_item.assert_called_once_with(Key={"usuario_id": "propio"}, ConsistentRead=True)
    tabla.put_item.assert_not_called()


def test_sin_autenticacion():
    tabla = MagicMock()
    assert consultar({}, [], tabla)["statusCode"] == 401
    tabla.get_item.assert_not_called()


def test_metodo_no_permitido():
    tabla = MagicMock()
    assert consultar({**EVENTO, "httpMethod": "POST"}, [], tabla)["statusCode"] == 405
    tabla.get_item.assert_not_called()


def test_inicializar():
    tabla = MagicMock()
    tabla.get_item.return_value = {}
    with patch("backend.estadisticas_consulta.actualizar", return_value=ITEM) as a:
        assert consultar(EVENTO, [], tabla, AHORA)["statusCode"] == 200
        a.assert_called_once_with("propio", [], tabla, AHORA)


def test_refrescar_dia():
    tabla = MagicMock()
    tabla.get_item.return_value = {"Item": {**ITEM, "estadisticas": {"fecha_corte": "2026-11-24"}}}
    with patch("backend.estadisticas_consulta.actualizar", return_value=ITEM) as a:
        assert consultar(EVENTO, [], tabla, AHORA)["statusCode"] == 200
        a.assert_called_once()


def test_error_no_expuesto():
    tabla = MagicMock()
    tabla.get_item.side_effect = RuntimeError("detalle interno")
    r = consultar(EVENTO, [], tabla, AHORA)
    assert r["statusCode"] == 500 and "detalle interno" not in r["body"]
