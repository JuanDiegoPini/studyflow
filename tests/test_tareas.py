import json

from unittest.mock import MagicMock
from backend import tareas


def crear_evento(metodo, datos=None, tarea_id=None):

    return {
        "httpMethod": metodo,
        "requestContext": {
            "authorizer": {
                "claims": {
                    "sub": "estudiante-prueba"
                }
            }
        },
        "pathParameters": (
            {"tarea_id": tarea_id}
            if tarea_id else None
        ),
        "body": json.dumps(datos or {})
    }


def datos_tarea():

    return {
        "titulo": "Parcial de matematicas",
        "materia_id": "materia-001",
        "fecha_entrega": "2026-11-28",
        "tipo": "parcial",
        "prioridad": "alta"
    }


def preparar_tablas(monkeypatch):

    tabla_tareas = MagicMock()
    tabla_materias = MagicMock()

    tabla_materias.get_item.return_value = {
        "Item": {
            "materia_id": "materia-001"
        }
    }

    monkeypatch.setattr(
        tareas,
        "obtener_tablas",
        lambda: (tabla_tareas, tabla_materias)
    )

    guardar = MagicMock(side_effect=lambda tabla, materias, registro, campo_id, crear: registro)
    monkeypatch.setattr(tareas.crud, "guardar_relacion", guardar)
    tabla_tareas.guardar_mock = guardar

    return tabla_tareas, tabla_materias


def test_usuario_no_autenticado():

    resultado = tareas.lambda_handler({}, None)

    assert resultado["statusCode"] == 401


def test_crear_tarea(monkeypatch):

    tabla, materias = preparar_tablas(monkeypatch)

    resultado = tareas.lambda_handler(
        crear_evento("POST", datos_tarea()),
        None
    )

    assert resultado["statusCode"] == 201

    tabla.guardar_mock.assert_called_once()
    args = tabla.guardar_mock.call_args.args
    assert args[0] is tabla
    assert args[1] is materias
    assert args[2]["usuario_id"] == "estudiante-prueba"
    assert args[2]["materia_id"] == "materia-001"
    assert args[3:] == ("tarea_id", True)
    tabla.put_item.assert_not_called()

    materias.get_item.assert_called_once_with(
        Key={
            "usuario_id": "estudiante-prueba",
            "materia_id": "materia-001"
        },
        ConsistentRead=True
    )


def test_materia_no_existe(monkeypatch):

    tabla, materias = preparar_tablas(monkeypatch)

    materias.get_item.return_value = {}

    resultado = tareas.lambda_handler(
        crear_evento("POST", datos_tarea()),
        None
    )

    assert resultado["statusCode"] == 404

    tabla.put_item.assert_not_called()
    tabla.guardar_mock.assert_not_called()


def test_fecha_invalida(monkeypatch):

    tabla, _ = preparar_tablas(monkeypatch)

    datos = datos_tarea()
    datos["fecha_entrega"] = "fecha-invalida"

    resultado = tareas.lambda_handler(
        crear_evento("POST", datos),
        None
    )

    assert resultado["statusCode"] == 400

    tabla.put_item.assert_not_called()
    tabla.guardar_mock.assert_not_called()


def test_consultar_tareas(monkeypatch):

    tabla, _ = preparar_tablas(monkeypatch)

    tabla.query.return_value = {
        "Items": [datos_tarea()]
    }

    resultado = tareas.lambda_handler(
        crear_evento("GET"),
        None
    )

    assert resultado["statusCode"] == 200

    assert len(
        json.loads(resultado["body"])["tareas"]
    ) == 1


def test_prioridad_invalida(monkeypatch):

    tabla, _ = preparar_tablas(monkeypatch)

    datos = datos_tarea()
    datos["prioridad"] = "incorrecta"

    resultado = tareas.lambda_handler(
        crear_evento("POST", datos),
        None
    )

    assert resultado["statusCode"] == 400

    tabla.put_item.assert_not_called()
    tabla.guardar_mock.assert_not_called()


def test_manipulacion_usuario(monkeypatch):

    tabla, _ = preparar_tablas(monkeypatch)

    datos = datos_tarea()
    datos["usuario_id"] = "otro-estudiante"

    resultado = tareas.lambda_handler(
        crear_evento("POST", datos),
        None
    )

    assert resultado["statusCode"] == 400

    tabla.put_item.assert_not_called()
    tabla.guardar_mock.assert_not_called()