resource "aws_iam_role" "materias" {
  name = "studyflow-lambda-materias-role"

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

resource "aws_cloudwatch_log_group" "materias" {
  name              = "/aws/lambda/studyflow-materias"
  retention_in_days = 7
}

resource "aws_iam_role_policy" "materias" {
  name = "studyflow-materias-permisos"
  role = aws_iam_role.materias.id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:Query",
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
          "dynamodb:DeleteItem"
        ]
        Resource = aws_dynamodb_table.studyflow["materias"].arn
      },
      {
        Effect = "Allow"
        Action = ["dynamodb:Query"]
        Resource = [
          for tabla in ["tareas", "objetivos", "sesiones"] :
          aws_dynamodb_table.studyflow[tabla].arn
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "${aws_cloudwatch_log_group.materias.arn}:*"
      }
    ]
  })
}