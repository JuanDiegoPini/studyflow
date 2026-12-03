import json
import pytest

from unittest.mock import MagicMock

from backend import objetivos, sesiones, crud


@pytest.fixture(params=["objetivos", "sesiones"])
def configuracion(request, monkeypatch):

    tabla = MagicMock()
    materias = MagicMock()

    materias.get_item.return_value = {
        "Item": {
            "materia_id": "materia-001"
        }
    }

    monkeypatch.setattr(
        crud,
        "obtener_tablas",
        lambda variable: (tabla, materias)
    )

    guardar = MagicMock(side_effect=lambda tabla, materias, registro, campo_id, crear: registro)
    monkeypatch.setattr(crud, "guardar_relacion", guardar)

    if request.param == "objetivos":

        modulo = objetivos

        campo_id = "objetivo_id"

        datos = {
            "materia_id": "materia-001",
            "titulo": "Estudiar ingles",
            "meta": 600,
            "progreso": 120,
            "unidad": "minutos",
            "fecha_limite": "2026-12-15"
        }

    else:

        modulo = sesiones

        campo_id = "sesion_id"

        datos = {
            "materia_id": "materia-001",
            "fecha": "2026-11-24",
            "duracion_minutos": 90,
            "descripcion": "Repaso de ingles"
        }

    return {
        "guardar": guardar,
        "modulo": modulo,
        "tabla": tabla,
        "materias": materias,
        "campo_id": campo_id,
        "datos": datos,
        "coleccion": request.param
    }


def evento(config, metodo, datos=None, registro_id=None):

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
            {config["campo_id"]: registro_id}
            if registro_id else None
        ),
        "body": json.dumps(datos or {})
    }


def test_no_autenticado(configuracion):

    resultado = configuracion["modulo"].lambda_handler(
        {}, None
    )

    assert resultado["statusCode"] == 401


def test_crear_registro(configuracion):

    c = configuracion

    resultado = c["modulo"].lambda_handler(
        evento(c, "POST", c["datos"]), None
    )

    assert resultado["statusCode"] == 201

    cuerpo = json.loads(resultado["body"])

    assert cuerpo["usuario_id"] == "estudiante-prueba"

    assert c["campo_id"] in cuerpo

    c["guardar"].assert_called_once()
    args = c["guardar"].call_args.args
    assert args[0] is c["tabla"]
    assert args[1] is c["materias"]
    assert args[2]["usuario_id"] == "estudiante-prueba"
    assert args[2]["materia_id"] == "materia-001"
    assert args[3:] == (c["campo_id"], True)
    c["tabla"].put_item.assert_not_called()


def test_datos_invalidos(configuracion):

    c = configuracion

    datos = c["datos"].copy()

    if c["coleccion"] == "objetivos":
        datos["meta"] = 0
    else:
        datos["duracion_minutos"] = -30

    resultado = c["modulo"].lambda_handler(
        evento(c, "POST", datos), None
    )

    assert resultado["statusCode"] == 400

    c["tabla"].put_item.assert_not_called()
    c["guardar"].assert_not_called()


def test_materia_inexistente(configuracion):

    c = configuracion

    c["materias"].get_item.return_value = {}

    resultado = c["modulo"].lambda_handler(
        evento(c, "POST", c["datos"]), None
    )

    assert resultado["statusCode"] == 404

    c["tabla"].put_item.assert_not_called()
    c["guardar"].assert_not_called()


def test_manipulacion_usuario(configuracion):

    c = configuracion

    datos = c["datos"].copy()

    datos["usuario_id"] = "otro-estudiante"

    resultado = c["modulo"].lambda_handler(
        evento(c, "POST", datos), None
    )

    assert resultado["statusCode"] == 400

    c["tabla"].put_item.assert_not_called()
    c["guardar"].assert_not_called()


def test_consultar_registros(configuracion):

    c = configuracion

    c["tabla"].query.return_value = {
        "Items": [c["datos"]]
    }

    resultado = c["modulo"].lambda_handler(
        evento(c, "GET"), None
    )

    assert resultado["statusCode"] == 200

    cuerpo = json.loads(resultado["body"])

    assert len(cuerpo[c["coleccion"]]) == 1


def test_actualizar_registro(configuracion):

    c = configuracion

    resultado = c["modulo"].lambda_handler(
        evento(c, "PUT", c["datos"], "registro-001"),
        None
    )

    assert resultado["statusCode"] == 200

    c["guardar"].assert_called_once()
    args = c["guardar"].call_args.args
    assert args[0] is c["tabla"]
    assert args[1] is c["materias"]
    assert args[2]["usuario_id"] == "estudiante-prueba"
    assert args[2][c["campo_id"]] == "registro-001"
    assert args[3:] == (c["campo_id"], False)
    c["tabla"].update_item.assert_not_called()


def test_eliminar_registro(configuracion):

    c = configuracion

    resultado = c["modulo"].lambda_handler(
        evento(c, "DELETE", registro_id="registro-001"),
        None
    )

    assert resultado["statusCode"] == 200

    c["tabla"].delete_item.assert_called_once()

    clave = c["tabla"].delete_item.call_args.kwargs["Key"]

    assert clave["usuario_id"] == "estudiante-prueba"