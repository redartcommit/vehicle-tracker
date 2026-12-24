# ---------- MCP server (remote) ----------

locals {
  api_host = replace(aws_apigatewayv2_api.http.api_endpoint, "https://", "")
  mcp_url  = "${aws_apigatewayv2_stage.default.invoke_url}mcp"
}

data "archive_file" "mcp" {
  type        = "zip"
  source_dir  = "${path.module}/../build/mcp-lambda"
  output_path = "${path.module}/../build/mcp-lambda.zip"
}

module "mcp" {
  source          = "./modules/lambda"
  project         = local.project
  name            = "mcp"
  runtime         = "python3.14"
  handler         = "run.sh" # Lambda Web Adapter starts this script
  layers          = ["arn:aws:lambda:us-east-1:753240598075:layer:LambdaAdapterLayerArm64:30"]
  bundle          = data.archive_file.mcp
  timeout_seconds = 30
  memory_mb       = 512

  environment = {
    AWS_LAMBDA_EXEC_WRAPPER          = "/opt/bootstrap" # hands the request to the adapter
    AWS_LWA_PORT                     = "8080"
    AWS_LWA_READINESS_CHECK_PROTOCOL = "tcp" # "ready" = port open; "/" would 401 without a token
    API_URL                          = aws_apigatewayv2_stage.default.invoke_url
    MCP_URL                          = local.mcp_url
    COGNITO_ISSUER                   = local.cognito_issuer
    COGNITO_CLIENT_ID                = aws_cognito_user_pool_client.app["claude"].id
    ALLOWED_HOSTS                    = "${local.api_host},${local.api_host}:*"
    DASHBOARD_URL                    = var.dashboard_url
  }

  called_by = { id = "AllowAPIGatewayMCP", service = "apigateway", source_arn = local.any_route }
}

output "mcp_url" {
  value = local.mcp_url
}
