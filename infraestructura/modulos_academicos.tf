locals {
  modulos_academicos = {
    tareas = {
      crud   = true
      id     = "tarea_id"
      tablas = ["tareas", "materias"]
    }

    objetivos = {
      crud   = true
      id     = "objetivo_id"
      tablas = ["objetivos", "materias"]
    }

    sesiones = {
      crud   = true
      id     = "sesion_id"
      tablas = ["sesiones", "materias"]
    }

    recomendaciones = {
      crud   = false
      id     = ""
      tablas = ["materias", "tareas", "objetivos", "sesiones"]
    }

    racha = {
      crud   = false
      id     = ""
      tablas = ["sesiones"]
    }
  }

  modulos_crud = {
    for nombre, config in local.modulos_academicos :
    nombre => config if config.crud
  }
}

# EMPAQUETADO DEL CODIGO PYTHON

data "archive_file" "academicos" {
  for_each = local.modulos_academicos

  type        = "zip"
  output_path = "${path.module}/.terraform/${each.key}.zip"

  source {
    content  = file("${path.module}/../backend/${each.key}.py")
    filename = "${each.key}.py"
  }

  source {
    content  = file("${path.module}/../backend/crud.py")
    filename = "crud.py"
  }
}

# ROLES IAM

resource "aws_iam_role" "academicos" {
  for_each = local.modulos_academicos

  name = "studyflow-lambda-${each.key}-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "lambda.amazonaws.com"
      }
      Action = "sts:AssumeRole"
    }]
  })
}

# REGISTROS DE CLOUDWATCH

resource "aws_cloudwatch_log_group" "academicos" {
  for_each = local.modulos_academicos

  name              = "/aws/lambda/studyflow-${each.key}"
  retention_in_days = 7
}

# PERMISOS IAM

resource "aws_iam_role_policy" "academicos" {
  for_each = local.modulos_academicos

  name = "studyflow-${each.key}-permisos"
  role = aws_iam_role.academicos[each.key].id

  policy = each.value.crud ? jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = [
          "${aws_cloudwatch_log_group.academicos[each.key].arn}:*"
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "dynamodb:Query",
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
          "dynamodb:DeleteItem"
        ]
        Resource = [
          aws_dynamodb_table.studyflow[each.key].arn
        ]
      },
      {
        Effect = "Allow"
        Action = ["dynamodb:GetItem"]
        Resource = [
          aws_dynamodb_table.studyflow["materias"].arn
        ]
      },
      {
        Effect = "Allow"
        Action = ["dynamodb:UpdateItem"]
        Resource = [
          aws_dynamodb_table.studyflow["materias"].arn
        ]
        Condition = {
          StringEquals = {
            "dynamodb:EnclosingOperation" = "TransactWriteItems"
          }
        }
      }
    ]
    }) : jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = [
          "${aws_cloudwatch_log_group.academicos[each.key].arn}:*"
        ]
      },
      {
        Effect = "Allow"
        Action = ["dynamodb:Query"]
        Resource = [
          for tabla in each.value.tablas :
          aws_dynamodb_table.studyflow[tabla].arn
        ]
      }
    ]
  })
}

# FUNCIONES LAMBDA

resource "aws_lambda_function" "academicos" {
  for_each = local.modulos_academicos

  function_name = "studyflow-${each.key}"
  description   = "Modulo ${each.key} de StudyFlow"

  role    = aws_iam_role.academicos[each.key].arn
  runtime = "python3.11"
  handler = "${each.key}.lambda_handler"

  filename         = data.archive_file.academicos[each.key].output_path
  source_code_hash = data.archive_file.academicos[each.key].output_base64sha256

  memory_size = 128
  timeout     = 15

  environment {
    variables = {
      for tabla in each.value.tablas :
      "TABLA_${upper(tabla)}" => aws_dynamodb_table.studyflow[tabla].name
    }
  }

  depends_on = [
    aws_iam_role_policy.academicos,
    aws_cloudwatch_log_group.academicos
  ]
}

# RUTAS PRINCIPALES

resource "aws_api_gateway_resource" "academicos" {
  for_each = local.modulos_academicos

  rest_api_id = aws_api_gateway_rest_api.studyflow.id
  parent_id   = aws_api_gateway_rest_api.studyflow.root_resource_id
  path_part   = each.key
}

# RUTAS CON IDENTIFICADOR

resource "aws_api_gateway_resource" "academicos_id" {
  for_each = local.modulos_crud

  rest_api_id = aws_api_gateway_rest_api.studyflow.id
  parent_id   = aws_api_gateway_resource.academicos[each.key].id
  path_part   = "{${each.value.id}}"
}

# DEFINICION DE ENDPOINTS

locals {
  rutas_academicas = merge(
    {
      for nombre, config in local.modulos_academicos :
      "${nombre}-listar" => {
        modulo  = nombre
        metodo  = "GET"
        recurso = aws_api_gateway_resource.academicos[nombre].id
        path    = nombre
      }
    },
    {
      for nombre, config in local.modulos_crud :
      "${nombre}-crear" => {
        modulo  = nombre
        metodo  = "POST"
        recurso = aws_api_gateway_resource.academicos[nombre].id
        path    = nombre
      }
    },
    {
      for ruta in flatten([
        for nombre, config in local.modulos_crud : [
          for metodo in ["GET", "PUT", "DELETE"] : {
            modulo  = nombre
            metodo  = metodo
            recurso = aws_api_gateway_resource.academicos_id[nombre].id
            path    = "${nombre}/*"
          }
        ]
      ]) :
      "${ruta.modulo}-${lower(ruta.metodo)}-id" => ruta
    }
  )
}

# PROTEGER ENDPOINTS MEDIANTE COGNITO

resource "aws_api_gateway_method" "academicos" {
  for_each = local.rutas_academicas

  rest_api_id = aws_api_gateway_rest_api.studyflow.id
  resource_id = each.value.recurso
  http_method = each.value.metodo

  authorization = "COGNITO_USER_POOLS"
  authorizer_id = aws_api_gateway_authorizer.cognito.id
}

# CONECTAR API GATEWAY CON LAMBDA

resource "aws_api_gateway_integration" "academicos" {
  for_each = local.rutas_academicas

  rest_api_id = aws_api_gateway_rest_api.studyflow.id
  resource_id = each.value.recurso

  http_method = aws_api_gateway_method.academicos[each.key].http_method

  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.academicos[each.value.modulo].invoke_arn
}

# PERMITIR INVOCACIONES DESDE API GATEWAY

resource "aws_lambda_permission" "academicos" {
  for_each = local.rutas_academicas

  statement_id  = "AllowAPIGateway-${each.key}"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.academicos[each.value.modulo].function_name
  principal     = "apigateway.amazonaws.com"

  source_arn = "${aws_api_gateway_rest_api.studyflow.execution_arn}/dev/${each.value.metodo}/${each.value.path}"
}

output "lambdas_academicas" {
  value = {
    for nombre, funcion in aws_lambda_function.academicos :
    nombre => funcion.function_name
  }
}