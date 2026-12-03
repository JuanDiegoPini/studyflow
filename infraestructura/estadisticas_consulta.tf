resource "aws_cloudwatch_log_group" "estadisticas_consulta" {
  name              = "/aws/lambda/studyflow-estadisticas-consulta"
  retention_in_days = 7
}
resource "aws_iam_role" "estadisticas_consulta" {
  name = "studyflow-estadisticas-consulta-role"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}
resource "aws_iam_role_policy" "estadisticas_consulta" {
  name = "studyflow-estadisticas-consulta-permisos"
  role = aws_iam_role.estadisticas_consulta.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.estadisticas_consulta.arn}:*" },
      { Effect = "Allow", Action = ["dynamodb:Query"], Resource = [for nombre in ["tareas", "objetivos", "sesiones"] : aws_dynamodb_table.studyflow[nombre].arn] },
      { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem"], Resource = aws_dynamodb_table.estadisticas.arn }
    ]
  })
}
data "archive_file" "estadisticas_consulta" {
  type = "zip"
  source {
    content  = file("${path.module}/../backend/estadisticas_consulta.py")
    filename = "estadisticas_consulta.py"
  }
  source {
    content  = file("${path.module}/../backend/estadisticas_eventos.py")
    filename = "estadisticas_eventos.py"
  }
  output_path = "${path.module}/.terraform/studyflow-estadisticas-consulta.zip"
}
resource "aws_lambda_function" "estadisticas_consulta" {
  function_name    = "studyflow-estadisticas-consulta"
  role             = aws_iam_role.estadisticas_consulta.arn
  handler          = "estadisticas_consulta.lambda_handler"
  runtime          = "python3.11"
  filename         = data.archive_file.estadisticas_consulta.output_path
  source_code_hash = data.archive_file.estadisticas_consulta.output_base64sha256
  memory_size      = 256
  timeout          = 25
  environment {
    variables = {
      TABLA_TAREAS       = aws_dynamodb_table.studyflow["tareas"].name
      TABLA_OBJETIVOS    = aws_dynamodb_table.studyflow["objetivos"].name
      TABLA_SESIONES     = aws_dynamodb_table.studyflow["sesiones"].name
      TABLA_ESTADISTICAS = aws_dynamodb_table.estadisticas.name
    }
  }
  depends_on = [aws_iam_role_policy.estadisticas_consulta]
}
resource "aws_api_gateway_resource" "estadisticas" {
  rest_api_id = aws_api_gateway_rest_api.studyflow.id
  parent_id   = aws_api_gateway_rest_api.studyflow.root_resource_id
  path_part   = "estadisticas"
}
resource "aws_api_gateway_method" "estadisticas" {
  rest_api_id   = aws_api_gateway_rest_api.studyflow.id
  resource_id   = aws_api_gateway_resource.estadisticas.id
  http_method   = "GET"
  authorization = "COGNITO_USER_POOLS"
  authorizer_id = aws_api_gateway_authorizer.cognito.id
}
resource "aws_api_gateway_integration" "estadisticas" {
  rest_api_id             = aws_api_gateway_rest_api.studyflow.id
  resource_id             = aws_api_gateway_resource.estadisticas.id
  http_method             = aws_api_gateway_method.estadisticas.http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.estadisticas_consulta.invoke_arn
}
resource "aws_lambda_permission" "api_estadisticas" {
  statement_id  = "AllowAPIGateway-estadisticas"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.estadisticas_consulta.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.studyflow.execution_arn}/dev/GET/estadisticas"
}
