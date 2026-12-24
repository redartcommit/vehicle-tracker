# ---------- Live push: browsers listen to IoT Core directly ----------
# The ingest Lambda re-publishes each reading on live/<vehicle_id> (see ingest.tf for its permission).
# This file is the gatekeeper: the Lambda IoT Core asks when a browser connects, "who is this and what may they hear?"

module "live_auth" {
  source          = "./modules/lambda"
  project         = local.project
  name            = "live-auth"
  handler         = "app.handlers.live_auth.handler"
  bundle          = data.archive_file.lambda
  timeout_seconds = 5 # IoT Core won't wait longer than this for an answer
  memory_mb       = 512

  environment = merge(local.tables, local.dashboard_sign_in, { # Claude doesn't listen live
    IOT_ARN = local.iot_arn
  })

  permissions = [
    { # which vehicles does this person own? Nothing else
      actions   = ["dynamodb:Query"]
      resources = ["${aws_dynamodb_table.vehicles.arn}/index/by_owner"]
    },
  ]

  called_by = { id = "AllowIoTAuthorizer", service = "iot", source_arn = aws_iot_authorizer.live.arn }
}

# The authorizer: IoT Core's name for "run this Lambda to decide". The browser asks for it by name when it connects.
# Signing is off because the token it checks is already signed by Cognito.
resource "aws_iot_authorizer" "live" {
  name                    = "sammy-live"
  authorizer_function_arn = module.live_auth.arn
  signing_disabled        = true
  status                  = "ACTIVE"
}

output "live_authorizer" {
  value = aws_iot_authorizer.live.name # the dashboard names this when it connects
}
