locals {
  tablas = {
    materias  = "materia_id"
    tareas    = "tarea_id"
    objetivos = "objetivo_id"
    sesiones  = "sesion_id"
  }
}

resource "aws_dynamodb_table" "studyflow" {

  for_each = local.tablas

  name         = "studyflow-${each.key}"
  billing_mode = "PAY_PER_REQUEST"

  hash_key  = "usuario_id"
  range_key = each.value

  attribute {
    name = "usuario_id"
    type = "S"
  }

  attribute {
    name = each.value
    type = "S"
  }

  stream_enabled = contains(
    ["tareas", "objetivos", "sesiones"],
    each.key
  )

  stream_view_type = contains(
    ["tareas", "objetivos", "sesiones"],
    each.key
  ) ? "NEW_AND_OLD_IMAGES" : null
}