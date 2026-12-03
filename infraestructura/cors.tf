locals {
  recursos_cors = merge(
    {
      materias     = aws_api_gateway_resource.materias.id
      materias_id  = aws_api_gateway_resource.materia_id.id
      estadisticas = aws_api_gateway_resource.estadisticas.id
    },
    {
      for nombre, recurso in aws_api_gateway_resource.academicos :
      nombre => recurso.id
    },
    {
      for nombre, recurso in aws_api_gateway_resource.academicos_id :
      "${nombre}_id" => recurso.id
    }
  )
}

resource "aws_api_gateway_method" "cors" {
  for_each = local.recursos_cors

  rest_api_id   = aws_api_gateway_rest_api.studyflow.id
  resource_id   = each.value
  http_method   = "OPTIONS"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "cors" {
  for_each = local.recursos_cors

  rest_api_id = aws_api_gateway_rest_api.studyflow.id
  resource_id = each.value
  http_method = aws_api_gateway_method.cors[each.key].http_method

  type                 = "MOCK"
  passthrough_behavior = "NEVER"

  request_templates = {
    "application/json" = "{\"statusCode\": 200}"
  }
}

resource "aws_api_gateway_method_response" "cors" {
  for_each = local.recursos_cors

  rest_api_id = aws_api_gateway_rest_api.studyflow.id
  resource_id = each.value
  http_method = aws_api_gateway_method.cors[each.key].http_method
  status_code = "200"

  response_parameters = {
    "method.response.header.Access-Control-Allow-Origin"  = true
    "method.response.header.Access-Control-Allow-Headers" = true
    "method.response.header.Access-Control-Allow-Methods" = true
  }
}

resource "aws_api_gateway_integration_response" "cors" {
  for_each = local.recursos_cors

  rest_api_id = aws_api_gateway_rest_api.studyflow.id
  resource_id = each.value
  http_method = aws_api_gateway_integration.cors[each.key].http_method
  status_code = aws_api_gateway_method_response.cors[each.key].status_code

  response_parameters = {
    "method.response.header.Access-Control-Allow-Origin"  = "'*'"
    "method.response.header.Access-Control-Allow-Headers" = "'Content-Type,Authorization'"
    "method.response.header.Access-Control-Allow-Methods" = "'GET,POST,PUT,DELETE,OPTIONS'"
  }
}

resource "aws_api_gateway_gateway_response" "cors" {
  for_each = toset(["DEFAULT_4XX", "DEFAULT_5XX"])

  rest_api_id   = aws_api_gateway_rest_api.studyflow.id
  response_type = each.key

  response_parameters = {
    "gatewayresponse.header.Access-Control-Allow-Origin"  = "'*'"
    "gatewayresponse.header.Access-Control-Allow-Headers" = "'Content-Type,Authorization'"
    "gatewayresponse.header.Access-Control-Allow-Methods" = "'GET,POST,PUT,DELETE,OPTIONS'"
  }

  response_templates = {
    "application/json" = "{\"message\":$context.error.messageString}"
  }
}