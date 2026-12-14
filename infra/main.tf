terraform {
  required_version = ">= 1.6"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 6.0" }
    archive = { source = "hashicorp/archive", version = "~> 2.4" }
  }
}

provider "aws" {
  region = "us-east-1" # credentials come from AWS_PROFILE
}

locals {
  project = "sammy-telemetry"
}

variable "read_key_hash" {
  type      = string
  sensitive = true
}

variable "mcp_read_key_hash" {
  type      = string
  sensitive = true
}

variable "ticket_secret" {
  type      = string
  sensitive = true
}

variable "sketchfab_token" {
  type      = string
  sensitive = true
}

# ---------- Storage ----------
resource "aws_dynamodb_table" "telematics" {
  name         = "${local.project}-telematics"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "vehicle_id"
  range_key    = "ts"

  attribute {
    name = "vehicle_id"
    type = "S"
  }
  attribute {
    name = "ts"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}

# The cars. by_owner answers "which cars are mine?", by_vin answers "which car has this VIN?"
resource "aws_dynamodb_table" "vehicles" {
  name         = "${local.project}-vehicles"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "vehicle_id"

  attribute {
    name = "vehicle_id"
    type = "S"
  }
  attribute {
    name = "owner_id"
    type = "S"
  }
  attribute {
    name = "vin"
    type = "S"
  }

  global_secondary_index {
    name            = "by_owner"
    hash_key        = "owner_id"
    projection_type = "ALL"
  }
  global_secondary_index {
    name            = "by_vin"
    hash_key        = "vin"
    projection_type = "ALL"
  }
}

# The trackers: which vehicle each one is in right now.
resource "aws_dynamodb_table" "devices" {
  name         = "${local.project}-devices"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "device_id"

  attribute {
    name = "device_id"
    type = "S"
  }
}

# ---------- Permissions: what the Lambda may do ----------
data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda" {
  name               = "${local.project}-lambda"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "logs" {
  role       = aws_iam_role.lambda.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "dynamo" {
  statement {
    actions   = ["dynamodb:Query"] # the API only reads readings; the ingest Lambda writes them
    resources = [aws_dynamodb_table.telematics.arn]
  }
  statement {
    actions   = ["dynamodb:GetItem", "dynamodb:Query", "dynamodb:Scan"] # read owners; only the scripts and ingest write
    resources = [aws_dynamodb_table.vehicles.arn, "${aws_dynamodb_table.vehicles.arn}/index/*"]
  }
}

resource "aws_iam_role_policy" "dynamo" {
  name   = "dynamo-access"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.dynamo.json
}

# ---------- Compute ----------
data "archive_file" "lambda" {
  type        = "zip"
  source_dir  = "${path.module}/../build/lambda"
  output_path = "${path.module}/../build/lambda.zip"
}

resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${local.project}-api"
  retention_in_days = 14
}

resource "aws_lambda_function" "api" {
  function_name    = "${local.project}-api"
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = "app.main.handler" # the Mangum line at the bottom of main.py
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256
  timeout          = 10
  memory_size      = 256

  environment {
    variables = {
      STORE_DB        = "dynamo"
      TELEMATICS_TABLE = aws_dynamodb_table.telematics.name
      VEHICLES_TABLE  = aws_dynamodb_table.vehicles.name
      READ_KEY_HASHES = "${var.read_key_hash},${var.mcp_read_key_hash}"
      TICKET_SECRET   = var.ticket_secret
      SKETCHFAB_TOKEN = var.sketchfab_token
      COGNITO_ISSUER     = "https://${aws_cognito_user_pool.people.endpoint}"
      COGNITO_CLIENT_IDS = "${aws_cognito_user_pool_client.dashboard.id},${aws_cognito_user_pool_client.claude.id}"
    }
  }

  depends_on = [aws_cloudwatch_log_group.lambda, aws_iam_role_policy_attachment.logs]
}

# ---------- Front door ----------
resource "aws_apigatewayv2_api" "http" {
  name          = "${local.project}-http"
  protocol_type = "HTTP"
  cors_configuration {
    allow_origins = ["https://sammy-telematics.surge.sh", "http://localhost:8000"]
    allow_methods = ["GET"]
    allow_headers = ["x-api-key", "authorization"]
    max_age       = 3600
  }
}

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "all" {
  api_id    = aws_apigatewayv2_api.http.id
  route_key = "$default" # send every path to FastAPI, which does the routing
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_burst_limit = 20 # caps runaway traffic, protects the $5 budget
    throttling_rate_limit  = 10
  }
}

resource "aws_lambda_permission" "apigw" {
  statement_id  = "AllowAPIGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
}

output "api_url" {
  value = aws_apigatewayv2_stage.default.invoke_url
}


