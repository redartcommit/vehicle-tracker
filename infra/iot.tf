# ---------- AWS IoT Core: devices connect with certificates and publish readings over MQTT ----------
# Shared parts live here. Each device's Thing and certificate are made by scripts/provision_device.py,
# so private keys never land in Terraform state.

data "aws_caller_identity" "me" {}

locals {
  iot_arn = "arn:aws:iot:us-east-1:${data.aws_caller_identity.me.account_id}"
}

# The policy was first made by hand for the bench test, so bring it under Terraform instead of making a second one.
import {
  to = aws_iot_policy.device
  id = "sammy-iot"
}

# One policy for every device: each may connect only as its own Thing and publish only to its own topic.
# $${...} is a literal ${...}: IoT Core fills in the Thing's name when a device connects.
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

# The Lambda that saves each MQTT reading. Same code bundle as the API, its own role.
resource "aws_cloudwatch_log_group" "iot_ingest" {
  name              = "/aws/lambda/${local.project}-iot-ingest"
  retention_in_days = 14
}

# The ingest Lambda gets its own role: it's the only code that writes readings or moves trackers.
resource "aws_iam_role" "ingest" {
  name               = "${local.project}-ingest"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "ingest_logs" {
  role       = aws_iam_role.ingest.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "ingest" {
  statement {
    actions   = ["dynamodb:PutItem", "dynamodb:BatchWriteItem", "dynamodb:Query"] # save readings, look up the one before
    resources = [aws_dynamodb_table.telematics.arn]
  }
  statement {
    actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem"] # which vehicle is this tracker in?
    resources = [aws_dynamodb_table.devices.arn]
  }
  statement {
    actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem", "dynamodb:Query"] # find a car by VIN, make or update it
    resources = [aws_dynamodb_table.vehicles.arn, "${aws_dynamodb_table.vehicles.arn}/index/by_vin"]
  }
  statement {
    actions   = ["iot:Publish"] # push each saved reading to dashboards watching that car
    resources = ["${local.iot_arn}:topic/live/*"]
  }
}

resource "aws_iam_role_policy" "ingest" {
  name   = "ingest-access"
  role   = aws_iam_role.ingest.id
  policy = data.aws_iam_policy_document.ingest.json
}

resource "aws_lambda_function" "iot_ingest" {
  function_name    = "${local.project}-iot-ingest"
  role             = aws_iam_role.ingest.arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = "app.iot.handler"
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256
  timeout          = 10
  memory_size      = 256

  environment {
    variables = {
      STORE_DB         = "dynamo"
      TELEMATICS_TABLE = aws_dynamodb_table.telematics.name
      DEVICES_TABLE    = aws_dynamodb_table.devices.name
      VEHICLES_TABLE   = aws_dynamodb_table.vehicles.name
      IOT_ENDPOINT     = data.aws_iot_endpoint.data.endpoint_address
    }
  }

  depends_on = [aws_cloudwatch_log_group.iot_ingest, aws_iam_role_policy_attachment.ingest_logs]
}

# The rule: every message on any car's readings topic goes to the Lambda.
# topic(2) is the second part of the topic, the device ID, passed along so the Lambda can check it.
resource "aws_iot_topic_rule" "readings" {
  name        = "sammy_readings"
  enabled     = true
  sql         = "SELECT *, topic(2) AS topic_device FROM 'sammy/+/readings'"
  sql_version = "2016-03-23"

  lambda {
    function_arn = aws_lambda_function.iot_ingest.arn
  }
}

# Let IoT Core run the Lambda, but only through this rule.
resource "aws_lambda_permission" "iot" {
  statement_id  = "AllowIoTRule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.iot_ingest.function_name
  principal     = "iot.amazonaws.com"
  source_arn    = aws_iot_topic_rule.readings.arn
}

# This account's IoT address, which the firmware connects to.
data "aws_iot_endpoint" "data" {
  endpoint_type = "iot:Data-ATS"
}

output "iot_endpoint" {
  value = data.aws_iot_endpoint.data.endpoint_address
}