import json
import os
import uuid
import logging


from decimal import Decimal
from datetime import date, datetime, timezone

import boto3

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
from boto3.dynamodb.types import TypeSerializer
from boto3.dynamodb.conditions import Attr


logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def convertir_decimal(valor):

    if isinstance(valor, Decimal):
        return int(valor) if valor % 1 == 0 else float(valor)

    raise TypeError("Tipo de dato no serializable")


def responder(status, datos):

    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
            "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS"
        },
        "body": json.dumps(
            datos,
            ensure_ascii=False,
            default=convertir_decimal
        )
    }


def obtener_tablas(variable_tabla):

    db = boto3.resource("dynamodb")

    return (
        db.Table(os.environ[variable_tabla]),
        db.Table(os.environ["TABLA_MATERIAS"])
    )


def consultar_registros(tabla, usuario_id):

    registros = []

    consulta = {
        "KeyConditionExpression":
            Key("usuario_id").eq(usuario_id)
    }

    while True:

        resultado = tabla.query(**consulta)

        registros.extend(resultado.get("Items", []))

        ultima_clave = resultado.get("LastEvaluatedKey")

        if not ultima_clave:
            break

        consulta["ExclusiveStartKey"] = ultima_clave

    return registros


def validar_texto(valor, campo, maximo, obligatorio=True):

    if not isinstance(valor, str):
        raise ValueError(f"{campo} invalido")

    valor = valor.strip()

    if obligatorio and not valor:
        raise ValueError(f"{campo} es obligatorio")

    if len(valor) > maximo:
        raise ValueError(f"{campo} demasiado largo")

    return valor


def validar_entero(valor, campo, minimo, maximo):

    if type(valor) is not int:
        raise ValueError(f"{campo} debe ser un entero")

    if not minimo <= valor <= maximo:
        raise ValueError(f"{campo} fuera del rango permitido")

    return valor


def validar_fecha(valor):

    try:

        fecha = date.fromisoformat(valor)

        if fecha.isoformat() != valor:
            raise ValueError()

        return valor

    except (ValueError, TypeError):
        raise ValueError("Fecha invalida. Utiliza YYYY-MM-DD")


def procesar_crud(
    event,
    variable_tabla,
    campo_id,
    nombre_coleccion,
    validar
):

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

    registro_id = parametros.get(campo_id)

    clave = {
        "usuario_id": usuario_id,
        campo_id: registro_id
    }

    try:

        tabla, materias = obtener_tablas(variable_tabla)

        # CONSULTAR TODOS LOS REGISTROS

        if metodo == "GET" and not registro_id:

            registros = consultar_registros(tabla, usuario_id)

            return responder(200, {
                nombre_coleccion: registros
            })

        # CONSULTAR UN REGISTRO

        if metodo == "GET" and registro_id:

            resultado = tabla.get_item(Key=clave)

            if not resultado.get("Item"):
                return responder(404, {
                    "mensaje": "Registro no encontrado"
                })

            return responder(200, resultado["Item"])

        # VALIDAR CREACION Y ACTUALIZACION

        if (
            (metodo == "POST" and not registro_id)
            or (metodo == "PUT" and registro_id)
        ):

            datos = validar(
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

        # CREAR REGISTRO

        if metodo == "POST" and not registro_id:

            registro = {
                "usuario_id": usuario_id,
                campo_id: str(uuid.uuid4()),
                "fecha_creacion": datetime.now(
                    timezone.utc
                ).isoformat(),
                **datos
            }

            registro = guardar_relacion(
                tabla, materias, registro, campo_id, True
            )

            return responder(201, registro)

        # ACTUALIZAR REGISTRO

        if metodo == "PUT" and registro_id:

            registro = guardar_relacion(
                tabla, materias,
                {"usuario_id": usuario_id, campo_id: registro_id, **datos},
                campo_id, False
            )

            return responder(200, registro)

        # ELIMINAR REGISTRO

        if metodo == "DELETE" and registro_id:

            tabla.delete_item(
                Key=clave,
                ConditionExpression=(
                    "attribute_exists(usuario_id)"
                )
            )

            return responder(200, {
                "mensaje": "Registro eliminado correctamente"
            })

        return responder(405, {
            "mensaje": "Operacion no permitida"
        })

    except ErrorIntegridad as error:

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
                    "mensaje": "Conflicto al crear registro"
                })

            return responder(404, {
                "mensaje": "Registro no encontrado"
            })

        logger.error("Error DynamoDB: %s", codigo)

        return responder(500, {
            "mensaje": "Error interno del servidor"
        })

class ErrorIntegridad(Exception):

    def __init__(self, status, mensaje):
        super().__init__(mensaje)
        self.status = status


def serializar_dynamo(datos):

    serializador = TypeSerializer()

    return {
        clave: serializador.serialize(valor)
        for clave, valor in datos.items()
    }


def guardar_relacion(tabla, materias, registro, campo_id, crear):

    clave = {
        "usuario_id": registro["usuario_id"],
        campo_id: registro[campo_id]
    }

    if crear:

        condicion = "attribute_not_exists(usuario_id)"

    else:

        anterior = tabla.get_item(
            Key=clave,
            ConsistentRead=True
        ).get("Item")

        if not anterior:
            raise ErrorIntegridad(404, "Registro no encontrado")

        registro = {
            **anterior,
            **registro
        }

        condicion = "attribute_exists(usuario_id)"

    cliente = boto3.client("dynamodb")

    try:

        cliente.transact_write_items(
            TransactItems=[
                {
                    "Update": {
                        "TableName": materias.name,
                        "Key": serializar_dynamo({
                            "usuario_id": registro["usuario_id"],
                            "materia_id": registro["materia_id"]
                        }),
                        "UpdateExpression": (
                            "SET revision_relaciones = :revision"
                        ),
                        "ConditionExpression": (
                            "attribute_exists(usuario_id)"
                        ),
                        "ExpressionAttributeValues": {
                            ":revision": {
                                "S": str(uuid.uuid4())
                            }
                        }
                    }
                },
                {
                    "Put": {
                        "TableName": tabla.name,
                        "Item": serializar_dynamo(registro),
                        "ConditionExpression": condicion
                    }
                }
            ]
        )

        return registro

    except ClientError as error:

        codigo = error.response["Error"]["Code"]

        print(
            f"[ERROR DynamoDB] "
            f"Operacion: {error.operation_name} | "
            f"Codigo: {codigo}"
        )

        if codigo == "TransactionCanceledException":

            motivos = error.response.get(
                "CancellationReasons", []
            )

            if motivos:

                if motivos[0].get("Code") == "ConditionalCheckFailed":
                    raise ErrorIntegridad(
                        404, "Materia no encontrada"
                    )

                if (
                    len(motivos) > 1
                    and motivos[1].get("Code") == "ConditionalCheckFailed"
                ):
                    raise ErrorIntegridad(
                        409 if crear else 404,
                        "Conflicto de registro" if crear
                        else "Registro no encontrado"
                    )

                if any(
                    motivo.get("Code") == "TransactionConflict"
                    for motivo in motivos
                ):
                    raise ErrorIntegridad(
                        409, "Operacion concurrente. Intenta nuevamente"
                    )

            else:
                raise ErrorIntegridad(
                    409, "No se pudo completar la transaccion"
                )

        if codigo == "TransactionConflictException":
            raise ErrorIntegridad(
                409, "Operacion concurrente. Intenta nuevamente"
            )

        raise


def eliminar_materia_segura(tabla, relacionadas, usuario_id, materia_id):

    clave = {
        "usuario_id": usuario_id,
        "materia_id": materia_id
    }

    materia = tabla.get_item(
        Key=clave,
        ConsistentRead=True
    ).get("Item")

    if not materia:
        raise ErrorIntegridad(404, "Materia no encontrada")

    for nombre, relacionada in relacionadas.items():

        consulta = {
            "KeyConditionExpression":
                Key("usuario_id").eq(usuario_id),

            "FilterExpression":
                Attr("materia_id").eq(materia_id),

            "ConsistentRead": True,

            "Select": "COUNT"
        }

        while True:

            resultado = relacionada.query(**consulta)

            if resultado.get("Count", 0) > 0:

                raise ErrorIntegridad(
                    409,
                    f"No puedes eliminar la materia: tiene {nombre} asociados"
                )

            ultima_clave = resultado.get("LastEvaluatedKey")

            if not ultima_clave:
                break

            consulta["ExclusiveStartKey"] = ultima_clave

    parametros = {
        "Key": clave
    }

    if "revision_relaciones" in materia:

        parametros["ConditionExpression"] = (
            "attribute_exists(usuario_id) "
            "AND revision_relaciones = :revision"
        )

        parametros["ExpressionAttributeValues"] = {
            ":revision": materia["revision_relaciones"]
        }

    else:

        parametros["ConditionExpression"] = (
            "attribute_exists(usuario_id) "
            "AND attribute_not_exists(revision_relaciones)"
        )

    try:

        tabla.delete_item(**parametros)

    except ClientError as error:

        if (
            error.response["Error"]["Code"]
            == "ConditionalCheckFailedException"
        ):

            raise ErrorIntegridad(
                409,
                "La materia cambio durante la operacion. Intenta nuevamente"
            )

        raise