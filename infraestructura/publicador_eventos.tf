locals {
  tablas_con_eventos = toset(["tareas", "objetivos", "sesiones"])
}

resource "aws_cloudwatch_log_group" "publicador_eventos" {
  name              = "/aws/lambda/studyflow-publicador-eventos"
  retention_in_days = 7
}

resource "aws_sqs_queue" "publicador_dlq" {
  name                      = "studyflow-publicador-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_iam_role" "publicador_eventos" {
  name = "studyflow-publicador-eventos-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "publicador_eventos" {
  name = "studyflow-publicador-eventos-permisos"
  role = aws_iam_role.publicador_eventos.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.publicador_eventos.arn}:*"
      },
      {
        Effect   = "Allow"
        Action   = ["dynamodb:DescribeStream", "dynamodb:GetRecords", "dynamodb:GetShardIterator", "dynamodb:ListStreams"]
        Resource = [for tabla in local.tablas_con_eventos : "${aws_dynamodb_table.studyflow[tabla].arn}/stream/*"]
      },
      {
        Effect   = "Allow"
        Action   = "sns:Publish"
        Resource = aws_sns_topic.eventos.arn
      },
      {
        Effect   = "Allow"
        Action   = "sqs:SendMessage"
        Resource = aws_sqs_queue.publicador_dlq.arn
      }
    ]
  })
}

data "archive_file" "publicador_eventos" {
  type        = "zip"
  source_file = "${path.module}/../backend/publicador_eventos.py"
  output_path = "${path.module}/.terraform/studyflow-publicador-eventos.zip"
}

resource "aws_lambda_function" "publicador_eventos" {
  function_name    = "studyflow-publicador-eventos"
  role             = aws_iam_role.publicador_eventos.arn
  handler          = "publicador_eventos.lambda_handler"
  runtime          = "python3.11"
  filename         = data.archive_file.publicador_eventos.output_path
  source_code_hash = data.archive_file.publicador_eventos.output_base64sha256
  memory_size      = 128
  timeout          = 30

  environment {
    variables = { EVENTOS_TOPIC_ARN = aws_sns_topic.eventos.arn }
  }

  depends_on = [aws_iam_role_policy.publicador_eventos]
}

resource "aws_lambda_event_source_mapping" "publicador_eventos" {
  for_each = local.tablas_con_eventos

  event_source_arn        = aws_dynamodb_table.studyflow[each.key].stream_arn
  function_name           = aws_lambda_function.publicador_eventos.arn
  starting_position       = "TRIM_HORIZON"
  batch_size              = 10
  maximum_retry_attempts  = 10
  function_response_types = ["ReportBatchItemFailures"]

  destination_config {
    on_failure {
      destination_arn = aws_sqs_queue.publicador_dlq.arn
    }
  }

  depends_on = [aws_iam_role_policy.publicador_eventos]
}
