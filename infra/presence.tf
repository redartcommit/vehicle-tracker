# ---------- Tracker status: is the board itself online? ----------
# IoT Core announces every connect and disconnect. This Lambda saves the change on the tracker's row
# and pushes it to any dashboard watching that vehicle.

module "presence" {
  source          = "./modules/lambda"
  project         = local.project
  name            = "presence"
  handler         = "app.handlers.presence.handler"
  bundle          = data.archive_file.lambda
  timeout_seconds = 10
  memory_mb       = 256
  environment     = merge(local.tables, local.live_updates)

  permissions = [
    { # save online or offline on the tracker's row
      actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem"]
      resources = [aws_dynamodb_table.devices.arn]
    },
    { # which tracker is in this vehicle?
      actions   = ["dynamodb:GetItem"]
      resources = [aws_dynamodb_table.vehicles.arn]
    },
    { # tell dashboards watching that vehicle
      actions   = ["iot:Publish"]
      resources = ["${local.iot_arn}:topic/live/*"]
    },
  ]

  called_by = { id = "AllowPresenceRule", service = "iot", source_arn = aws_iot_topic_rule.presence.arn }
}

# Every connect and disconnect, except browsers: dashboards connect under names that start with "web-".
resource "aws_iot_topic_rule" "presence" {
  name        = "sammy_presence"
  enabled     = true
  sql         = "SELECT * FROM '$aws/events/presence/#' WHERE NOT startswith(clientId, 'web-')"
  sql_version = "2016-03-23"

  lambda {
    function_arn = module.presence.arn
  }
}
