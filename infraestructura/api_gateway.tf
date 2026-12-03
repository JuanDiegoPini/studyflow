resource "aws_api_gateway_rest_api" "studyflow" {
  name        = "studyflow-api"
  description = "API REST de StudyFlow"

  endpoint_configuration {
    types = ["REGIONAL"]
  }
}

# Autenticacion mediante Cognito

resource "aws_api_gateway_authorizer" "cognito" {
  name          = "studyflow-cognito"
  rest_api_id   = aws_api_gateway_rest_api.studyflow.id
  type          = "COGNITO_USER_POOLS"
  provider_arns = [aws_cognito_user_pool.studyflow.arn]

  identity_source = "method.request.header.Authorization"

  identity_validation_expression = "^${aws_cognito_user_pool_client.studyflow_web.id}$"
}

# Ruta /materias

resource "aws_api_gateway_resource" "materias" {
  rest_api_id = aws_api_gateway_rest_api.studyflow.id
  parent_id   = aws_api_gateway_rest_api.studyflow.root_resource_id
  path_part   = "materias"
}

# Ruta /materias/{materia_id}

resource "aws_api_gateway_resource" "materia_id" {
  rest_api_id = aws_api_gateway_rest_api.studyflow.id
  parent_id   = aws_api_gateway_resource.materias.id
  path_part   = "{materia_id}"
}

# Definicion de endpoints

locals {
  rutas_materias = {
    listar = {
      metodo  = "GET"
      recurso = aws_api_gateway_resource.materias.id
      path    = "materias"
    }

    crear = {
      metodo  = "POST"
      recurso = aws_api_gateway_resource.materias.id
      path    = "materias"
    }

    consultar = {
      metodo  = "GET"
      recurso = aws_api_gateway_resource.materia_id.id
      path    = "materias/*"
    }

    actualizar = {
      metodo  = "PUT"
      recurso = aws_api_gateway_resource.materia_id.id
      path    = "materias/*"
    }

    eliminar = {
      metodo  = "DELETE"
      recurso = aws_api_gateway_resource.materia_id.id
      path    = "materias/*"
    }
  }
}

resource "aws_api_gateway_method" "materias" {
  for_each = local.rutas_materias

  rest_api_id = aws_api_gateway_rest_api.studyflow.id
  resource_id = each.value.recurso
  http_method = each.value.metodo

  authorization = "COGNITO_USER_POOLS"
  authorizer_id = aws_api_gateway_authorizer.cognito.id
}

resource "aws_api_gateway_integration" "materias" {
  for_each = local.rutas_materias

  rest_api_id = aws_api_gateway_rest_api.studyflow.id
  resource_id = each.value.recurso

  http_method = aws_api_gateway_method.materias[each.key].http_method

  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.materias.invoke_arn
}

# Permitir que API Gateway ejecute Lambda

resource "aws_lambda_permission" "api_materias" {
  for_each = local.rutas_materias

  statement_id  = "AllowAPIGateway-${each.key}"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.materias.function_name
  principal     = "apigateway.amazonaws.com"

  source_arn = "${aws_api_gateway_rest_api.studyflow.execution_arn}/dev/${each.value.metodo}/${each.value.path}"
}

# Desplegar API

resource "aws_api_gateway_deployment" "studyflow" {
  rest_api_id = aws_api_gateway_rest_api.studyflow.id

  triggers = {
    redeployment = sha1(join("", [
      file("${path.module}/api_gateway.tf"),
      file("${path.module}/modulos_academicos.tf"),
      file("${path.module}/cors.tf"),
      file("${path.module}/estadisticas_consulta.tf")
    ]))
  }

  depends_on = [
    aws_api_gateway_integration.materias,
    aws_lambda_permission.api_materias,
    aws_api_gateway_integration.academicos,
    aws_lambda_permission.academicos,
    aws_api_gateway_integration_response.cors,
    aws_api_gateway_gateway_response.cors,
    aws_api_gateway_integration.estadisticas,
    aws_lambda_permission.api_estadisticas
  ]

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_api_gateway_stage" "dev" {
  deployment_id = aws_api_gateway_deployment.studyflow.id
  rest_api_id   = aws_api_gateway_rest_api.studyflow.id
  stage_name    = "dev"
}

output "api_url" {
  value = aws_api_gateway_stage.dev.invoke_url
}