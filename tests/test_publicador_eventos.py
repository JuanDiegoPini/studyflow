import json
from unittest.mock import Mock
from backend.publicador_eventos import construir_evento, procesar


def registro(tabla="tareas", campo="tarea_id", operacion="INSERT", secuencia="1", anterior=None, nuevo=None):
    r = {
        "eventSourceARN": f"arn:aws:dynamodb:us-east-2:123456789012:table/studyflow-{tabla}/stream/2026-11-25T00:00:00.000",
        "eventID": "evento-" + secuencia,
        "eventName": operacion,
        "dynamodb": {
            "SequenceNumber": secuencia,
            "ApproximateCreationDateTime": 1795564800,
            "Keys": {"usuario_id": {"S": "usuario-prueba"}, campo: {"S": "registro-prueba"}},
        },
    }
    if anterior is not None:
        r["dynamodb"]["OldImage"] = {"estado": {"S": anterior}}
    if nuevo is not None:
        r["dynamodb"]["NewImage"] = {"estado": {"S": nuevo}}
    return r


def test_evento_estable():
    r = registro()
    e = construir_evento(r)
    assert e["tipo"] == "TAREA_CREADA"
    assert e["evento_id"] == construir_evento(r)["evento_id"]
    assert e["evento_id"] != construir_evento(registro(secuencia="2"))["evento_id"]


def test_tarea_completada():
    assert construir_evento(registro(operacion="MODIFY", anterior="pendiente", nuevo="completada"))["tipo"] == "TAREA_COMPLETADA"


def test_objetivo_completado():
    assert construir_evento(registro("objetivos", "objetivo_id", "MODIFY", anterior="en_progreso", nuevo="completado"))["tipo"] == "OBJETIVO_COMPLETADO"


def test_sesion_eliminada():
    assert construir_evento(registro("sesiones", "sesion_id", "REMOVE"))["tipo"] == "SESION_ELIMINADA"


def test_publicacion_json():
    sns = Mock()
    assert procesar({"Records": [registro()]}, sns, "arn:prueba") == {"batchItemFailures": []}
    assert json.loads(sns.publish.call_args.kwargs["Message"])["tipo"] == "TAREA_CREADA"


def test_reintento_parcial():
    sns = Mock()
    sns.publish.side_effect = [{}, RuntimeError("fallo"), {}]
    result = procesar({"Records": [registro(secuencia=str(i)) for i in range(1, 4)]}, sns, "arn:prueba")
    assert result == {"batchItemFailures": [{"itemIdentifier": "2"}]}
    assert sns.publish.call_count == 2
