import json
import os
import logging
import uuid
import re

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

if __package__:
    from . import crud as crud
else:
    import crud as crud

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def obtener_tabla():
    dynamodb = boto3.resource("dynamodb")
    return dynamodb.Table(os.environ["TABLA_MATERIAS"])


def obtener_tablas_relacionadas():
    db = boto3.resource("dynamodb")
    return {
        nombre: db.Table(os.environ["TABLA_" + nombre.upper()])
        for nombre in ("tareas", "objetivos", "sesiones")
    }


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


def validar_materia(datos):
    if not isinstance(datos, dict):
        raise ValueError("Formato de datos invalido")

    permitidos = {"nombre", "descripcion", "color"}

    if set(datos) - permitidos:
        raise ValueError("Existen campos no permitidos")

    nombre = datos.get("nombre", "")
    descripcion = datos.get("descripcion", "")
    color = datos.get("color", "#2563EB")

    if not isinstance(nombre, str) or not nombre.strip():
        raise ValueError("El nombre es obligatorio")

    if len(nombre.strip()) > 100:
        raise ValueError("El nombre es demasiado largo")

    if not isinstance(descripcion, str) or len(descripcion) > 500:
        raise ValueError("Descripcion invalida")

    if not isinstance(color, str) or not re.fullmatch(
        r"#[0-9a-fA-F]{6}", color
    ):
        raise ValueError("Color invalido")

    return {
        "nombre": nombre.strip(),
        "descripcion": descripcion.strip(),
        "color": color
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

    materia_id = parametros.get("materia_id")

    try:

        tabla = obtener_tabla()

        # CONSULTAR TODAS LAS MATERIAS
        if metodo == "GET" and not materia_id:

            materias = []

            consulta = {
                "KeyConditionExpression": Key(
                    "usuario_id"
                ).eq(usuario_id)
            }

            while True:
                resultado = tabla.query(**consulta)

                materias.extend(resultado.get("Items", []))

                ultima_clave = resultado.get("LastEvaluatedKey")

                if not ultima_clave:
                    break

                consulta["ExclusiveStartKey"] = ultima_clave

            return responder(200, {
                "materias": materias
            })

        # CONSULTAR UNA MATERIA
        if metodo == "GET" and materia_id:

            resultado = tabla.get_item(
                Key={
                    "usuario_id": usuario_id,
                    "materia_id": materia_id
                }
            )

            materia = resultado.get("Item")

            if not materia:
                return responder(404, {
                    "mensaje": "Materia no encontrada"
                })

            return responder(200, materia)

        # CREAR MATERIA
        if metodo == "POST" and not materia_id:

            datos = validar_materia(
                json.loads(event.get("body") or "{}")
            )

            materia = {
                "usuario_id": usuario_id,
                "materia_id": str(uuid.uuid4()),
                **datos
            }

            tabla.put_item(
                Item=materia,
                ConditionExpression="attribute_not_exists(usuario_id)"
            )

            return responder(201, materia)

        # EDITAR MATERIA
        if metodo == "PUT" and materia_id:

            datos = validar_materia(
                json.loads(event.get("body") or "{}")
            )

            resultado = tabla.update_item(
                Key={
                    "usuario_id": usuario_id,
                    "materia_id": materia_id
                },
                UpdateExpression=(
                    "SET nombre = :n, descripcion = :d, color = :c"
                ),
                ExpressionAttributeValues={
                    ":n": datos["nombre"],
                    ":d": datos["descripcion"],
                    ":c": datos["color"]
                },
                ConditionExpression="attribute_exists(usuario_id)",
                ReturnValues="ALL_NEW"
            )

            return responder(200, resultado["Attributes"])

        # ELIMINAR MATERIA
        if metodo == "DELETE" and materia_id:

            crud.eliminar_materia_segura(
                tabla, obtener_tablas_relacionadas(), usuario_id, materia_id
            )

            return responder(200, {
                "mensaje": "Materia eliminada correctamente"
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

        if codigo == "ConditionalCheckFailedException":

            if metodo == "POST":
                return responder(409, {
                    "mensaje": "Conflicto al crear materia"
                })

            return responder(404, {
                "mensaje": "Materia no encontrada"
            })

        logger.error("Error DynamoDB: %s", codigo)

        return responder(500, {
            "mensaje": "Error interno del servidor"
        })