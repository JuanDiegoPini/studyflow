import pytest

from unittest.mock import MagicMock
from botocore.exceptions import ClientError

from backend import crud as crud


def test_bloquear_materia_con_tareas():

    materias = MagicMock()
    tareas = MagicMock()

    materias.get_item.return_value = {
        "Item": {"materia_id": "m1"}
    }

    tareas.query.return_value = {
        "Count": 1
    }

    with pytest.raises(crud.ErrorIntegridad) as error:

        crud.eliminar_materia_segura(
            materias,
            {"tareas": tareas},
            "u1",
            "m1"
        )

    assert error.value.status == 409

    materias.delete_item.assert_not_called()


def test_eliminar_materia_sin_registros():

    materias = MagicMock()
    tareas = MagicMock()

    materias.get_item.return_value = {
        "Item": {"materia_id": "m1"}
    }

    tareas.query.return_value = {
        "Count": 0
    }

    crud.eliminar_materia_segura(
        materias,
        {"tareas": tareas},
        "u1",
        "m1"
    )

    materias.delete_item.assert_called_once()


def test_bloquear_cambio_concurrente():

    materias = MagicMock()

    materias.get_item.return_value = {
        "Item": {
            "materia_id": "m1",
            "revision_relaciones": "version-anterior"
        }
    }

    materias.delete_item.side_effect = ClientError(
        {
            "Error": {
                "Code": "ConditionalCheckFailedException"
            }
        },
        "DeleteItem"
    )

    with pytest.raises(crud.ErrorIntegridad) as error:

        crud.eliminar_materia_segura(
            materias, {}, "u1", "m1"
        )

    assert error.value.status == 409


def test_materia_inexistente():

    materias = MagicMock()

    materias.get_item.return_value = {}

    with pytest.raises(crud.ErrorIntegridad) as error:

        crud.eliminar_materia_segura(
            materias, {}, "u1", "m1"
        )

    assert error.value.status == 404


def test_guardar_relacion_transaccional(monkeypatch):

    cliente = MagicMock()
    materias = MagicMock()
    tareas = MagicMock()

    materias.name = "studyflow-materias"
    tareas.name = "studyflow-tareas"

    monkeypatch.setattr(
        crud.boto3, "client",
        lambda servicio: cliente
    )

    registro = {
        "usuario_id": "u1",
        "materia_id": "m1",
        "tarea_id": "t1",
        "titulo": "Parcial"
    }

    resultado = crud.guardar_relacion(
        tareas,
        materias,
        registro,
        "tarea_id",
        True
    )

    assert resultado == registro

    cliente.transact_write_items.assert_called_once()

    operaciones = (
        cliente.transact_write_items
        .call_args.kwargs["TransactItems"]
    )

    assert len(operaciones) == 2

    assert operaciones[0]["Update"]["TableName"] == (
        "studyflow-materias"
    )

    assert operaciones[1]["Put"]["TableName"] == (
        "studyflow-tareas"
    )


def test_handler_materias_bloquea_eliminacion(monkeypatch):
    from backend import materias as modulo
    tabla = MagicMock()
    relacionadas = {"tareas": MagicMock()}
    monkeypatch.setattr(modulo, "obtener_tabla", lambda: tabla)
    monkeypatch.setattr(modulo, "obtener_tablas_relacionadas", lambda: relacionadas)
    eliminar = MagicMock(side_effect=crud.ErrorIntegridad(409, "Tiene tareas"))
    monkeypatch.setattr(crud, "eliminar_materia_segura", eliminar)
    evento = {
        "httpMethod": "DELETE",
        "pathParameters": {"materia_id": "m1"},
        "requestContext": {"authorizer": {"claims": {"sub": "u1"}}}
    }
    assert modulo.lambda_handler(evento, None)["statusCode"] == 409
    eliminar.assert_called_once_with(tabla, relacionadas, "u1", "m1")
    tabla.delete_item.assert_not_called()


def test_actualizar_relacion_transaccional(monkeypatch):
    cliente = MagicMock()
    tabla, materias = MagicMock(), MagicMock()
    tabla.name = "studyflow-tareas"
    materias.name = "studyflow-materias"
    tabla.get_item.return_value = {"Item": {
        "usuario_id": "u1", "tarea_id": "t1", "materia_id": "m1",
        "fecha_creacion": "original", "titulo": "Anterior"
    }}
    monkeypatch.setattr(crud.boto3, "client", lambda servicio: cliente)
    resultado = crud.guardar_relacion(tabla, materias, {
        "usuario_id": "u1", "tarea_id": "t1", "materia_id": "m2",
        "titulo": "Nuevo"
    }, "tarea_id", False)
    assert resultado["fecha_creacion"] == "original"
    assert resultado["titulo"] == "Nuevo"
    operaciones = cliente.transact_write_items.call_args.kwargs["TransactItems"]
    assert operaciones[0]["Update"]["Key"]["materia_id"] == {"S": "m2"}
    assert operaciones[1]["Put"]["ConditionExpression"] == "attribute_exists(usuario_id)"


def test_guardar_relacion_materia_eliminada(monkeypatch):
    cliente = MagicMock()
    tabla, materias = MagicMock(), MagicMock()
    tabla.name = "studyflow-tareas"
    materias.name = "studyflow-materias"
    cliente.transact_write_items.side_effect = ClientError({
        "Error": {"Code": "TransactionCanceledException"},
        "CancellationReasons": [{"Code": "ConditionalCheckFailed"}, {"Code": "None"}]
    }, "TransactWriteItems")
    monkeypatch.setattr(crud.boto3, "client", lambda servicio: cliente)
    with pytest.raises(crud.ErrorIntegridad) as error:
        crud.guardar_relacion(tabla, materias, {
            "usuario_id": "u1", "tarea_id": "t1", "materia_id": "m1"
        }, "tarea_id", True)
    assert error.value.status == 404
