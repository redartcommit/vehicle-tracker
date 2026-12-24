# ---------- AWS IoT Core: trackers connect with certificates and publish readings over MQTT ----------
# Shared parts live here. Each tracker's Thing and certificate are made by scripts/provision_device.py,
# so private keys never land in Terraform state.

data "aws_caller_identity" "me" {}

locals {
  iot_arn      = "arn:aws:iot:us-east-1:${data.aws_caller_identity.me.account_id}"
  live_updates = { IOT_ENDPOINT = data.aws_iot_endpoint.data.endpoint_address } # for the Lambdas that push to dashboards
}

# One policy for every tracker: each may connect only as its own Thing and publish only to its own topic.
# $${...} is a literal ${...}: IoT Core fills in the Thing's name when a tracker connects.
resource "aws_iot_policy" "device" {
  name = "sammy-iot"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Action    = "iot:Connect"
        Resource  = "${local.iot_arn}:client/$${iot:Connection.Thing.ThingName}"
        Condition = { Bool = { "iot:Connection.Thing.IsAttached" = "true" } }
      },
      {
        Effect   = "Allow"
        Action   = "iot:Publish"
        Resource = "${local.iot_arn}:topic/sammy/$${iot:Connection.Thing.ThingName}/readings"
      },
    ]
  })
}

# The Lambda that saves each MQTT reading: the only code that writes readings.
module "iot_ingest" {
  source          = "./modules/lambda"
  project         = local.project
  name            = "iot-ingest"
  role_name       = "ingest"
  handler         = "app.handlers.ingest.handler"
  bundle          = data.archive_file.lambda
  timeout_seconds = 10
  memory_mb       = 256
  environment     = merge(local.tables, local.live_updates)

  permissions = [
    { # save readings, look up the one before
      actions   = ["dynamodb:PutItem", "dynamodb:BatchWriteItem", "dynamodb:Query"]
      resources = [aws_dynamodb_table.telematics.arn]
    },
    { # which vehicle is this tracker in?
      actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem"]
      resources = [aws_dynamodb_table.devices.arn]
    },
    { # find a vehicle by VIN, make or update it
      actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem", "dynamodb:Query"]
      resources = [aws_dynamodb_table.vehicles.arn, "${aws_dynamodb_table.vehicles.arn}/index/by_vin"]
    },
    { # send each saved reading to dashboards watching that vehicle
      actions   = ["iot:Publish"]
      resources = ["${local.iot_arn}:topic/live/*"]
    },
  ]

  called_by = { id = "AllowIoTRule", service = "iot", source_arn = aws_iot_topic_rule.readings.arn }
}

# The rule: every message on any tracker's readings topic goes to the Lambda.
# topic(2) is the second part of the topic, the tracker's name, passed along so the Lambda can check it.
resource "aws_iot_topic_rule" "readings" {
  name        = "sammy_readings"
  enabled     = true
  sql         = "SELECT *, topic(2) AS topic_device FROM 'sammy/+/readings'"
  sql_version = "2016-03-23"

  lambda {
    function_arn = module.iot_ingest.arn
  }
}

# This account's IoT address, which the firmware connects to.
data "aws_iot_endpoint" "data" {
  endpoint_type = "iot:Data-ATS"
}

output "iot_endpoint" {
  value = data.aws_iot_endpoint.data.endpoint_address
}
