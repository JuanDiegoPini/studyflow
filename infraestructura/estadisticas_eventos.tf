resource "aws_dynamodb_table" "estadisticas" {
  name         = "studyflow-estadisticas"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "usuario_id"
  attribute {
    name = "usuario_id"
    type = "S"
  }
}

resource "aws_cloudwatch_log_group" "estadisticas_eventos" {
  name              = "/aws/lambda/studyflow-estadisticas-eventos"
  retention_in_days = 7
}

resource "aws_iam_role" "estadisticas_eventos" {
  name = "studyflow-estadisticas-eventos-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "estadisticas_eventos" {
  name = "studyflow-estadisticas-eventos-permisos"
  role = aws_iam_role.estadisticas_eventos.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.estadisticas_eventos.arn}:*"
      },
      {
        Effect   = "Allow"
        Action   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
        Resource = aws_sqs_queue.eventos["estadisticas"].arn
      },
      {
        Effect   = "Allow"
        Action   = ["dynamodb:Query"]
        Resource = [for nombre in ["tareas", "objetivos", "sesiones"] : aws_dynamodb_table.studyflow[nombre].arn]
      },
      {
        Effect   = "Allow"
        Action   = ["dynamodb:GetItem", "dynamodb:PutItem"]
        Resource = aws_dynamodb_table.estadisticas.arn
      }
    ]
  })
}

data "archive_file" "estadisticas_eventos" {
  type        = "zip"
  source_file = "${path.module}/../backend/estadisticas_eventos.py"
  output_path = "${path.module}/.terraform/studyflow-estadisticas-eventos.zip"
}

resource "aws_lambda_function" "estadisticas_eventos" {
  function_name    = "studyflow-estadisticas-eventos"
  role             = aws_iam_role.estadisticas_eventos.arn
  handler          = "estadisticas_eventos.lambda_handler"
  runtime          = "python3.11"
  filename         = data.archive_file.estadisticas_eventos.output_path
  source_code_hash = data.archive_file.estadisticas_eventos.output_base64sha256
  memory_size      = 256
  timeout          = 30
  environment {
    variables = {
      TABLA_TAREAS       = aws_dynamodb_table.studyflow["tareas"].name
      TABLA_OBJETIVOS    = aws_dynamodb_table.studyflow["objetivos"].name
      TABLA_SESIONES     = aws_dynamodb_table.studyflow["sesiones"].name
      TABLA_ESTADISTICAS = aws_dynamodb_table.estadisticas.name
    }
  }
  depends_on = [aws_iam_role_policy.estadisticas_eventos]
}

resource "aws_lambda_event_source_mapping" "estadisticas_eventos" {
  event_source_arn        = aws_sqs_queue.eventos["estadisticas"].arn
  function_name           = aws_lambda_function.estadisticas_eventos.arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]
  scaling_config {
    maximum_concurrency = 2
  }
  depends_on = [aws_iam_role_policy.estadisticas_eventos]
}
