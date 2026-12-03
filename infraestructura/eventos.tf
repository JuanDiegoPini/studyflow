# Canales de procesamiento asincrono

locals {
  canales_eventos = toset([
    "notificaciones",
    "estadisticas"
  ])
}

# Topico SNS principal

resource "aws_sns_topic" "eventos" {
  name = "studyflow-eventos"
}

# Colas de mensajes fallidos (DLQ)

resource "aws_sqs_queue" "eventos_dlq" {
  for_each = local.canales_eventos

  name                      = "studyflow-${each.key}-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

# Colas principales

resource "aws_sqs_queue" "eventos" {
  for_each = local.canales_eventos

  name                       = "studyflow-${each.key}"
  visibility_timeout_seconds = 180
  message_retention_seconds  = 345600
  receive_wait_time_seconds  = 20
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.eventos_dlq[each.key].arn
    maxReceiveCount     = 5
  })
}

# Permitir que SNS envie mensajes a SQS

resource "aws_sqs_queue_policy" "eventos" {
  for_each = local.canales_eventos

  queue_url = aws_sqs_queue.eventos[each.key].id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Sid    = "AllowStudyFlowSNS"
        Effect = "Allow"

        Principal = {
          Service = "sns.amazonaws.com"
        }

        Action   = "sqs:SendMessage"
        Resource = aws_sqs_queue.eventos[each.key].arn

        Condition = {
          ArnEquals = {
            "aws:SourceArn" = aws_sns_topic.eventos.arn
          }
        }
      }
    ]
  })
}

# Suscripciones SNS -> SQS (Fan-out)

resource "aws_sns_topic_subscription" "eventos" {
  for_each = local.canales_eventos

  topic_arn = aws_sns_topic.eventos.arn
  protocol  = "sqs"
  endpoint  = aws_sqs_queue.eventos[each.key].arn

  raw_message_delivery = true

  depends_on = [
    aws_sqs_queue_policy.eventos
  ]
}

# Salidas

output "sns_eventos_arn" {
  value = aws_sns_topic.eventos.arn
}

output "sqs_eventos_urls" {
  value = {
    for nombre, cola in aws_sqs_queue.eventos :
    nombre => cola.url
  }
}

output "sqs_dlq_urls" {
  value = {
    for nombre, cola in aws_sqs_queue.eventos_dlq :
    nombre => cola.url
  }
}