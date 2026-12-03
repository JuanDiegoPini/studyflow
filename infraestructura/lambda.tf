data "archive_file" "materias" {
  type = "zip"
  source {
    content  = file("${path.module}/../backend/materias.py")
    filename = "materias.py"
  }
  source {
    content  = file("${path.module}/../backend/crud.py")
    filename = "crud.py"
  }
  output_path = "${path.module}/.terraform/materias.zip"
}

resource "aws_lambda_function" "materias" {
  function_name = "studyflow-materias"
  description   = "Gestion de materias de StudyFlow"

  role    = aws_iam_role.materias.arn
  runtime = "python3.11"
  handler = "materias.lambda_handler"

  filename         = data.archive_file.materias.output_path
  source_code_hash = data.archive_file.materias.output_base64sha256

  memory_size = 128
  timeout     = 15

  environment {
    variables = {
      TABLA_MATERIAS  = aws_dynamodb_table.studyflow["materias"].name
      TABLA_TAREAS    = aws_dynamodb_table.studyflow["tareas"].name
      TABLA_OBJETIVOS = aws_dynamodb_table.studyflow["objetivos"].name
      TABLA_SESIONES  = aws_dynamodb_table.studyflow["sesiones"].name
    }
  }

  depends_on = [
    aws_iam_role_policy.materias,
    aws_cloudwatch_log_group.materias
  ]
}