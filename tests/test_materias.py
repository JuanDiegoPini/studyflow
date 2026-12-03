import json
from unittest.mock import MagicMock

from backend import materias


def crear_evento(metodo, datos=None, materia_id=None):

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
            {"materia_id": materia_id}
            if materia_id else None
        ),
        "body": json.dumps(datos or {})
    }


def test_usuario_no_autenticado():

    resultado = materias.lambda_handler({}, None)

    assert resultado["statusCode"] == 401


def test_crear_materia(monkeypatch):

    tabla = MagicMock()

    monkeypatch.setattr(
        materias, "obtener_tabla", lambda: tabla
    )

    evento = crear_evento("POST", {
        "nombre": "Matematicas",
        "descripcion": "Calculo diferencial"
    })

    resultado = materias.lambda_handler(evento, None)

    assert resultado["statusCode"] == 201

    datos = json.loads(resultado["body"])

    assert datos["nombre"] == "Matematicas"
    assert datos["usuario_id"] == "estudiante-prueba"

    tabla.put_item.assert_called_once()


def test_materia_sin_nombre(monkeypatch):

    tabla = MagicMock()

    monkeypatch.setattr(
        materias, "obtener_tabla", lambda: tabla
    )

    resultado = materias.lambda_handler(
        crear_evento("POST", {"nombre": ""}),
        None
    )

    assert resultado["statusCode"] == 400

    tabla.put_item.assert_not_called()


def test_consultar_materias(monkeypatch):

    tabla = MagicMock()

    tabla.query.return_value = {
        "Items": [
            {"nombre": "Matematicas"}
        ]
    }

    monkeypatch.setattr(
        materias, "obtener_tabla", lambda: tabla
    )

    resultado = materias.lambda_handler(
        crear_evento("GET"), None
    )

    assert resultado["statusCode"] == 200

    assert len(json.loads(
        resultado["body"]
    )["materias"]) == 1


def test_manipulacion_usuario(monkeypatch):

    tabla = MagicMock()

    monkeypatch.setattr(
        materias, "obtener_tabla", lambda: tabla
    )

    resultado = materias.lambda_handler(
        crear_evento("POST", {
            "nombre": "Ingles",
            "usuario_id": "otro-estudiante"
        }),
        None
    )

    assert resultado["statusCode"] == 400

    tabla.put_item.assert_not_called()