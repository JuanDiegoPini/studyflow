variable "studyflow_ses_remitente" {
  description = "Identidad de correo previamente verificada en SES us-east-2"
  type        = string
  validation {
    condition     = can(regex("^[^@ ]+@[^@ ]+\\.[^@ ]+$", var.studyflow_ses_remitente))
    error_message = "Indique un correo de SES verificado."
  }
}

variable "studyflow_url_publica" {
  description = "URL HTTPS de CloudFront; vacia mientras el frontend sea local"
  type        = string
  default     = ""
}

locals {
  recordatorios_region  = split(":", aws_sns_topic.eventos.arn)[3]
  recordatorios_cuenta  = split(":", aws_sns_topic.eventos.arn)[4]
  recordatorios_canales = toset(["gestor", "envio"])
}

resource "aws_scheduler_schedule_group" "recordatorios" {
  name = "studyflow-recordatorios"
}

resource "aws_dynamodb_table" "recordatorios_envios" {
  name         = "studyflow-recordatorios-envios"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"
  attribute {
    name = "id"
    type = "S"
  }
}

resource "aws_sqs_queue" "recordatorios_dlq" {
  name                      = "studyflow-recordatorios-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_cloudwatch_log_group" "recordatorios" {
  for_each          = local.recordatorios_canales
  name              = "/aws/lambda/studyflow-recordatorios-${each.key}"
  retention_in_days = 7
}

resource "aws_iam_role" "recordatorios" {
  for_each = local.recordatorios_canales
  name     = "studyflow-recordatorios-${each.key}-role"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "lambda.amazonaws.com" } }]
  })
}

resource "aws_iam_role" "scheduler_recordatorios" {
  name = "studyflow-scheduler-recordatorios-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "scheduler.amazonaws.com" }
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.recordatorios_cuenta }
        ArnEquals    = { "aws:SourceArn" = aws_scheduler_schedule_group.recordatorios.arn }
      }
    }]
  })
}

resource "aws_iam_role_policy" "recordatorios_envio" {
  name = "studyflow-recordatorios-envio-permisos"
  role = aws_iam_role.recordatorios["envio"].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.recordatorios["envio"].arn}:*" },
      { Effect = "Allow", Action = ["dynamodb:GetItem"], Resource = [aws_dynamodb_table.studyflow["tareas"].arn, aws_dynamodb_table.studyflow["materias"].arn] },
      { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:DeleteItem", "dynamodb:UpdateItem"], Resource = aws_dynamodb_table.recordatorios_envios.arn },
      { Effect = "Allow", Action = ["cognito-idp:AdminGetUser"], Resource = aws_cognito_user_pool.studyflow.arn },
      { Effect = "Allow", Action = ["ses:SendEmail"], Resource = "arn:aws:ses:${local.recordatorios_region}:${local.recordatorios_cuenta}:identity/${var.studyflow_ses_remitente}", Condition = { StringEquals = { "ses:FromAddress" = var.studyflow_ses_remitente } } },
      { Effect = "Allow", Action = ["sqs:SendMessage"], Resource = aws_sqs_queue.recordatorios_dlq.arn }
    ]
  })
}

resource "aws_iam_role_policy" "recordatorios_gestor" {
  name = "studyflow-recordatorios-gestor-permisos"
  role = aws_iam_role.recordatorios["gestor"].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.recordatorios["gestor"].arn}:*" },
      { Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"], Resource = aws_sqs_queue.eventos["notificaciones"].arn },
      { Effect = "Allow", Action = ["dynamodb:GetItem"], Resource = [aws_dynamodb_table.studyflow["tareas"].arn, aws_dynamodb_table.recordatorios_envios.arn] },
      { Effect = "Allow", Action = ["scheduler:CreateSchedule", "scheduler:UpdateSchedule", "scheduler:DeleteSchedule", "scheduler:GetSchedule"], Resource = "arn:aws:scheduler:${local.recordatorios_region}:${local.recordatorios_cuenta}:schedule/${aws_scheduler_schedule_group.recordatorios.name}/sf-*" },
      { Effect = "Allow", Action = ["iam:PassRole"], Resource = aws_iam_role.scheduler_recordatorios.arn, Condition = { StringEquals = { "iam:PassedToService" = "scheduler.amazonaws.com" } } }
    ]
  })
}

data "archive_file" "recordatorios" {
  type        = "zip"
  source_file = "${path.module}/../backend/recordatorios.py"
  output_path = "${path.module}/.terraform/studyflow-recordatorios.zip"
}

resource "aws_lambda_function" "recordatorios_envio" {
  function_name    = "studyflow-recordatorios-envio"
  role             = aws_iam_role.recordatorios["envio"].arn
  handler          = "recordatorios.lambda_envio"
  runtime          = "python3.11"
  filename         = data.archive_file.recordatorios.output_path
  source_code_hash = data.archive_file.recordatorios.output_base64sha256
  memory_size      = 256
  timeout          = 30
  environment {
    variables = {
      TABLA_TAREAS   = aws_dynamodb_table.studyflow["tareas"].name
      TABLA_MATERIAS = aws_dynamodb_table.studyflow["materias"].name
      TABLA_ENVIOS   = aws_dynamodb_table.recordatorios_envios.name
      POOL           = aws_cognito_user_pool.studyflow.id
      REMITENTE      = var.studyflow_ses_remitente
      APP_URL        = var.studyflow_url_publica
    }
  }
  depends_on = [aws_iam_role_policy.recordatorios_envio]
}

resource "aws_lambda_function_event_invoke_config" "recordatorios_envio" {
  function_name                = aws_lambda_function.recordatorios_envio.function_name
  maximum_event_age_in_seconds = 3600
  maximum_retry_attempts       = 2
  destination_config {
    on_failure {
      destination = aws_sqs_queue.recordatorios_dlq.arn
    }
  }
  depends_on = [aws_iam_role_policy.recordatorios_envio]
}

resource "aws_iam_role_policy" "scheduler_recordatorios" {
  name = "studyflow-scheduler-recordatorios-permisos"
  role = aws_iam_role.scheduler_recordatorios.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["lambda:InvokeFunction"], Resource = aws_lambda_function.recordatorios_envio.arn },
      { Effect = "Allow", Action = ["sqs:SendMessage"], Resource = aws_sqs_queue.recordatorios_dlq.arn }
    ]
  })
}

resource "aws_lambda_function" "recordatorios_gestor" {
  function_name    = "studyflow-recordatorios-gestor"
  role             = aws_iam_role.recordatorios["gestor"].arn
  handler          = "recordatorios.lambda_gestor"
  runtime          = "python3.11"
  filename         = data.archive_file.recordatorios.output_path
  source_code_hash = data.archive_file.recordatorios.output_base64sha256
  memory_size      = 256
  timeout          = 30
  environment {
    variables = {
      TABLA_TAREAS       = aws_dynamodb_table.studyflow["tareas"].name
      TABLA_ENVIOS       = aws_dynamodb_table.recordatorios_envios.name
      GRUPO              = aws_scheduler_schedule_group.recordatorios.name
      ENVIO_ARN          = aws_lambda_function.recordatorios_envio.arn
      SCHEDULER_ROLE_ARN = aws_iam_role.scheduler_recordatorios.arn
      DLQ_ARN            = aws_sqs_queue.recordatorios_dlq.arn
    }
  }
  depends_on = [aws_iam_role_policy.recordatorios_gestor, aws_iam_role_policy.scheduler_recordatorios, aws_lambda_function_event_invoke_config.recordatorios_envio]
}

resource "aws_lambda_event_source_mapping" "recordatorios_gestor" {
  event_source_arn        = aws_sqs_queue.eventos["notificaciones"].arn
  function_name           = aws_lambda_function.recordatorios_gestor.arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]
  scaling_config {
    maximum_concurrency = 2
  }
  depends_on = [aws_iam_role_policy.recordatorios_gestor]
}
