# ---------- Tracker status: is the board itself online? ----------
# IoT Core announces every connect and disconnect. This Lambda saves the change on the tracker's row
# and pushes it to any dashboard watching that car.

module "presence" {
  source      = "./modules/lambda"
  project     = local.project
  name        = "presence"
  handler     = "app.presence.handler"
  bundle      = data.archive_file.lambda
  timeout     = 10
  memory      = 256
  environment = merge(local.tables, local.live_push)

  permissions = [
    { # save online or offline on the tracker's row
      actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem"]
      resources = [aws_dynamodb_table.devices.arn]
    },
    { # which tracker is in this car?
      actions   = ["dynamodb:GetItem"]
      resources = [aws_dynamodb_table.vehicles.arn]
    },
    { # tell dashboards watching that car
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
