import json
import os
import uuid
import logging

from datetime import date, datetime, timezone

import boto3

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

if __package__:
    from . import crud as crud
else:
    import crud as crud


logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def obtener_tablas():
    db = boto3.resource("dynamodb")

    return (
        db.Table(os.environ["TABLA_TAREAS"]),
        db.Table(os.environ["TABLA_MATERIAS"])
    )


def responder(status, datos):
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
            "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS"
        },
        "body": json.dumps(datos, ensure_ascii=False)
    }


def validar_tarea(datos):

    if not isinstance(datos, dict):
        raise ValueError("Formato invalido")

    permitidos = {
        "titulo",
        "descripcion",
        "materia_id",
        "fecha_entrega",
        "tipo",
        "prioridad",
        "estado"
    }

    if set(datos) - permitidos:
        raise ValueError("Existen campos no permitidos")

    titulo = datos.get("titulo", "")
    descripcion = datos.get("descripcion", "")
    materia_id = datos.get("materia_id", "")
    fecha_entrega = datos.get("fecha_entrega", "")
    tipo = datos.get("tipo", "actividad")
    prioridad = datos.get("prioridad", "media")
    estado = datos.get("estado", "pendiente")

    if not isinstance(titulo, str) or not titulo.strip():
        raise ValueError("El titulo es obligatorio")

    if len(titulo.strip()) > 150:
        raise ValueError("Titulo demasiado largo")

    if not isinstance(descripcion, str) or len(descripcion) > 1000:
        raise ValueError("Descripcion invalida")

    if not isinstance(materia_id, str) or not materia_id.strip():
        raise ValueError("La materia es obligatoria")

    try:
        fecha = date.fromisoformat(fecha_entrega)

        if fecha.isoformat() != fecha_entrega:
            raise ValueError()

    except (ValueError, TypeError):
        raise ValueError("La fecha debe tener formato YYYY-MM-DD")

    if tipo not in ("parcial", "trabajo", "actividad"):
        raise ValueError("Tipo de tarea invalido")

    if prioridad not in ("alta", "media", "baja"):
        raise ValueError("Prioridad invalida")

    if estado not in ("pendiente", "en_progreso", "completada"):
        raise ValueError("Estado invalido")

    return {
        "titulo": titulo.strip(),
        "descripcion": descripcion.strip(),
        "materia_id": materia_id,
        "fecha_entrega": fecha_entrega,
        "tipo": tipo,
        "prioridad": prioridad,
        "estado": estado
    }


def lambda_handler(event, context):

    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("claims", {})
    )

    usuario_id = claims.get("sub")

    if not usuario_id:
        return responder(401, {
            "mensaje": "Usuario no autenticado"
        })

    metodo = event.get("httpMethod")
    parametros = event.get("pathParameters") or {}
    tarea_id = parametros.get("tarea_id")

    try:

        tareas, materias = obtener_tablas()

        # CONSULTAR TODAS LAS TAREAS

        if metodo == "GET" and not tarea_id:

            registros = []

            consulta = {
                "KeyConditionExpression":
                    Key("usuario_id").eq(usuario_id)
            }

            while True:

                resultado = tareas.query(**consulta)

                registros.extend(resultado.get("Items", []))

                ultima_clave = resultado.get("LastEvaluatedKey")

                if not ultima_clave:
                    break

                consulta["ExclusiveStartKey"] = ultima_clave

            registros.sort(
                key=lambda tarea: tarea["fecha_entrega"]
            )

            return responder(200, {
                "tareas": registros
            })

        # CONSULTAR UNA TAREA

        if metodo == "GET" and tarea_id:

            resultado = tareas.get_item(
                Key={
                    "usuario_id": usuario_id,
                    "tarea_id": tarea_id
                }
            )

            tarea = resultado.get("Item")

            if not tarea:
                return responder(404, {
                    "mensaje": "Tarea no encontrada"
                })

            return responder(200, tarea)

        # VALIDAR DATOS Y MATERIA ASOCIADA

        if (
            (metodo == "POST" and not tarea_id)
            or (metodo == "PUT" and tarea_id)
        ):

            datos = validar_tarea(
                json.loads(event.get("body") or "{}")
            )

            materia = materias.get_item(
                Key={
                    "usuario_id": usuario_id,
                    "materia_id": datos["materia_id"]
                },
                ConsistentRead=True
            )

            if not materia.get("Item"):
                return responder(404, {
                    "mensaje": "Materia no encontrada"
                })

        # CREAR TAREA

        if metodo == "POST" and not tarea_id:

            tarea = {
                "usuario_id": usuario_id,
                "tarea_id": str(uuid.uuid4()),
                "fecha_creacion": datetime.now(
                    timezone.utc
                ).isoformat(),
                **datos
            }

            tarea = crud.guardar_relacion(
                tareas, materias, tarea, "tarea_id", True
            )

            return responder(201, tarea)

        # ACTUALIZAR TAREA

        if metodo == "PUT" and tarea_id:

            tarea = crud.guardar_relacion(
                tareas, materias,
                {"usuario_id": usuario_id, "tarea_id": tarea_id, **datos},
                "tarea_id", False
            )

            return responder(200, tarea)

        # ELIMINAR TAREA

        if metodo == "DELETE" and tarea_id:

            tareas.delete_item(
                Key={
                    "usuario_id": usuario_id,
                    "tarea_id": tarea_id
                },
                ConditionExpression=(
                    "attribute_exists(usuario_id)"
                )
            )

            return responder(200, {
                "mensaje": "Tarea eliminada correctamente"
            })

        return responder(405, {
            "mensaje": "Operacion no permitida"
        })

    except crud.ErrorIntegridad as error:

        return responder(error.status, {"mensaje": str(error)})

    except ValueError as error:

        return responder(400, {
            "mensaje": str(error)
        })

    except ClientError as error:

        codigo = error.response["Error"]["Code"]

        print(
            f"[ERROR DynamoDB] "
            f"Operacion: {error.operation_name} | "
            f"Codigo: {codigo}"
        )

        if codigo == "ConditionalCheckFailedException":

            if metodo == "POST":
                return responder(409, {
                    "mensaje": "Conflicto al crear tarea"
                })

            return responder(404, {
                "mensaje": "Tarea no encontrada"
            })

        logger.error("Error DynamoDB: %s", codigo)

        return responder(500, {
            "mensaje": "Error interno del servidor"
        })