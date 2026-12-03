if __package__:
    from . import crud as crud
else:
    import crud as crud


def validar_objetivo(datos):

    permitidos = {
        "titulo",
        "descripcion",
        "materia_id",
        "meta",
        "progreso",
        "unidad",
        "fecha_limite"
    }

    if not isinstance(datos, dict):
        raise ValueError("Formato invalido")

    if set(datos) - permitidos:
        raise ValueError("Existen campos no permitidos")

    titulo = crud.validar_texto(
        datos.get("titulo", ""), "Titulo", 150
    )

    descripcion = crud.validar_texto(
        datos.get("descripcion", ""),
        "Descripcion",
        1000,
        obligatorio=False
    )

    materia_id = crud.validar_texto(
        datos.get("materia_id", ""),
        "Materia",
        100
    )

    meta = crud.validar_entero(
        datos.get("meta"), "Meta", 1, 1000000
    )

    progreso = crud.validar_entero(
        datos.get("progreso", 0),
        "Progreso",
        0,
        meta
    )

    unidad = datos.get("unidad", "minutos")

    if unidad not in (
        "minutos", "horas", "tareas", "temas", "sesiones"
    ):
        raise ValueError("Unidad invalida")

    fecha_limite = crud.validar_fecha(
        datos.get("fecha_limite", "")
    )

    porcentaje = progreso * 100 // meta

    if progreso == meta:
        estado = "completado"
    elif progreso > 0:
        estado = "en_progreso"
    else:
        estado = "pendiente"

    return {
        "titulo": titulo,
        "descripcion": descripcion,
        "materia_id": materia_id,
        "meta": meta,
        "progreso": progreso,
        "unidad": unidad,
        "fecha_limite": fecha_limite,
        "porcentaje": porcentaje,
        "estado": estado
    }


def lambda_handler(event, context):

    return crud.procesar_crud(
        event=event,
        variable_tabla="TABLA_OBJETIVOS",
        campo_id="objetivo_id",
        nombre_coleccion="objetivos",
        validar=validar_objetivo
    )