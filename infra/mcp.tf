# ---------- MCP server (remote) ----------
variable "mcp_read_key" {
  type      = string
  sensitive = true
}

variable "mcp_token_hash" {
  type      = string
  sensitive = true
}

variable "dashboard_url" {
  type    = string
  default = "http://localhost:8000"
}

locals {
  api_host = replace(aws_apigatewayv2_api.http.api_endpoint, "https://", "")
}

resource "aws_iam_role" "mcp" {
  name               = "${local.project}-mcp"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "mcp_logs" {
  role       = aws_iam_role.mcp.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "archive_file" "mcp" {
  type        = "zip"
  source_dir  = "${path.module}/../build/mcp-lambda"
  output_path = "${path.module}/../build/mcp-lambda.zip"
}

resource "aws_cloudwatch_log_group" "mcp" {
  name              = "/aws/lambda/${local.project}-mcp"
  retention_in_days = 14
}

resource "aws_lambda_function" "mcp" {
  function_name    = "${local.project}-mcp"
  role             = aws_iam_role.mcp.arn
  runtime          = "python3.14"
  architectures    = ["arm64"]
  handler          = "run.sh" # Lambda Web Adapter starts this script
  layers           = ["arn:aws:lambda:us-east-1:753240598075:layer:LambdaAdapterLayerArm64:30"]
  filename         = data.archive_file.mcp.output_path
  source_code_hash = data.archive_file.mcp.output_base64sha256
  timeout          = 30
  memory_size      = 512

  environment {
    variables = {
      AWS_LAMBDA_EXEC_WRAPPER          = "/opt/bootstrap" # hands the request to the adapter
      AWS_LWA_PORT                     = "8080"
      AWS_LWA_READINESS_CHECK_PROTOCOL = "tcp" # "ready" = port open; "/" would 401 without a token
      API_URL                          = aws_apigatewayv2_stage.default.invoke_url
      READ_KEY                         = var.mcp_read_key
      MCP_TOKEN_HASH                   = var.mcp_token_hash
      ALLOWED_HOSTS                    = "${local.api_host},${local.api_host}:*"
      DASHBOARD_URL = var.dashboard_url
    }
  }

  depends_on = [aws_cloudwatch_log_group.mcp, aws_iam_role_policy_attachment.mcp_logs]
}

resource "aws_apigatewayv2_integration" "mcp" {
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.mcp.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "mcp" {
  api_id    = aws_apigatewayv2_api.http.id
  route_key = "ANY /mcp" # more specific than $default, so /mcp goes here
  target    = "integrations/${aws_apigatewayv2_integration.mcp.id}"
}

resource "aws_lambda_permission" "mcp_apigw" {
  statement_id  = "AllowAPIGatewayMCP"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.mcp.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
}

output "mcp_url" {
  value = "${aws_apigatewayv2_stage.default.invoke_url}mcp"
}