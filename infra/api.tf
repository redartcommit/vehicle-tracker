# ---------- The API ----------

module "api" {
  source          = "./modules/lambda"
  project         = local.project
  name            = "api"
  role_name       = "lambda"
  policy_name     = "dynamo-access"
  handler         = "app.handlers.api.handler"
  bundle          = data.archive_file.lambda
  timeout_seconds = 20
  memory_mb       = 512

  environment = merge(local.tables, {
    TICKET_SECRET      = var.ticket_secret
    SKETCHFAB_TOKEN    = var.sketchfab_token
    COGNITO_ISSUER     = local.cognito_issuer
    COGNITO_CLIENT_IDS = join(",", [for app in aws_cognito_user_pool_client.app : app.id])
  })

  permissions = [ # read only: the ingest Lambda writes readings, the admin one writes owners
    {
      actions   = ["dynamodb:Query"]
      resources = [aws_dynamodb_table.telematics.arn]
    },
    {
      actions   = ["dynamodb:GetItem", "dynamodb:Query", "dynamodb:Scan"]
      resources = [aws_dynamodb_table.vehicles.arn, "${aws_dynamodb_table.vehicles.arn}/index/*"]
    },
    { # is this vehicle's tracker online?
      actions   = ["dynamodb:GetItem"]
      resources = [aws_dynamodb_table.devices.arn]
    },
  ]

  called_by = { id = "AllowAPIGateway", service = "apigateway", source_arn = local.any_route }
}

# ---------- Front door ----------
resource "aws_apigatewayv2_api" "http" {
  name          = "${local.project}-http"
  protocol_type = "HTTP"
  cors_configuration {
    allow_origins = local.dashboard_origins
    allow_methods = ["GET", "POST", "PUT"]
    allow_headers = ["authorization", "content-type"]
    max_age       = 3600
  }
}

# Which Lambda answers which address. The most specific match wins.
locals {
  routes = {
    "$default"                                      = "api" # everything else goes to FastAPI, which does its own routing
    "ANY /admin/{proxy+}"                           = "admin"
    "ANY /mcp"                                      = "mcp"
    "GET /.well-known/oauth-protected-resource/mcp" = "mcp" # open to anyone: Claude reads it before it has a token
  }
  any_route = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
}

resource "aws_apigatewayv2_integration" "lambda" {
  for_each               = { api = module.api, admin = module.admin, mcp = module.mcp }
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY"
  integration_uri        = each.value.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "to_lambda" {
  for_each  = local.routes
  api_id    = aws_apigatewayv2_api.http.id
  route_key = each.key
  target    = "integrations/${aws_apigatewayv2_integration.lambda[each.value].id}"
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

output "api_url" {
  value = aws_apigatewayv2_stage.default.invoke_url
}
