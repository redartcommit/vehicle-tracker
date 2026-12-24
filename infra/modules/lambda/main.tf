# One Lambda and everything it needs: its logs, its own role, what it may do, and who may call it.

variable "project" { type = string }
variable "name" { type = string } # the Lambda is called <project>-<name>
variable "handler" { type = string }
variable "timeout_seconds" { type = number }
variable "memory_mb" { type = number } # more memory also means more CPU

variable "bundle" {
  description = "The zipped code: an archive_file"
  type        = object({ output_path = string, output_base64sha256 = string })
}

variable "environment" {
  type = map(string)
}

variable "permissions" {
  description = "What this Lambda may do, besides writing its own logs"
  type        = list(object({ actions = list(string), resources = list(string) }))
  default     = []
}

variable "called_by" {
  description = "The one thing allowed to run this Lambda"
  type        = object({ id = string, service = string, source_arn = string })
}

variable "runtime" {
  type    = string
  default = "python3.12"
}

variable "layers" {
  type    = list(string)
  default = []
}

# AWS can't rename a role or its policy, so the two older Lambdas with other names say so here.
variable "role_name" {
  type    = string
  default = null
}

variable "policy_name" {
  type    = string
  default = null
}

locals {
  function_name = "${var.project}-${var.name}"
  role_name     = coalesce(var.role_name, var.name)
}

resource "aws_cloudwatch_log_group" "logs" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = 14
}

resource "aws_iam_role" "role" {
  name = "${var.project}-${local.role_name}"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "logs" {
  role       = aws_iam_role.role.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "access" {
  count = length(var.permissions) > 0 ? 1 : 0
  name  = coalesce(var.policy_name, "${local.role_name}-access")
  role  = aws_iam_role.role.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [for permission in var.permissions : {
      Effect   = "Allow"
      Action   = permission.actions
      Resource = permission.resources
    }]
  })
}

resource "aws_lambda_function" "function" {
  function_name    = local.function_name
  role             = aws_iam_role.role.arn
  runtime          = var.runtime
  architectures    = ["arm64"]
  handler          = var.handler
  layers           = var.layers
  filename         = var.bundle.output_path
  source_code_hash = var.bundle.output_base64sha256
  timeout          = var.timeout_seconds
  memory_size      = var.memory_mb

  environment {
    variables = var.environment
  }

  depends_on = [aws_cloudwatch_log_group.logs, aws_iam_role_policy_attachment.logs]
}

resource "aws_lambda_permission" "caller" {
  statement_id  = var.called_by.id
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.function.function_name
  principal     = "${var.called_by.service}.amazonaws.com"
  source_arn    = var.called_by.source_arn
}

output "arn" {
  value = aws_lambda_function.function.arn
}

output "invoke_arn" {
  value = aws_lambda_function.function.invoke_arn # what API Gateway calls
}
