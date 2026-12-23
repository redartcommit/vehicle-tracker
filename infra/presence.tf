# ---------- Tracker status: is the board itself online? ----------
# IoT Core announces every connect and disconnect. This Lambda saves the change on the tracker's row
# and pushes it to any dashboard watching that car.

resource "aws_cloudwatch_log_group" "presence" {
  name              = "/aws/lambda/${local.project}-presence"
  retention_in_days = 14
}

resource "aws_iam_role" "presence" {
  name               = "${local.project}-presence"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "presence_logs" {
  role       = aws_iam_role.presence.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "presence" {
  statement {
    actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem"] # save online or offline on the tracker's row
    resources = [aws_dynamodb_table.devices.arn]
  }
  statement {
    actions   = ["dynamodb:GetItem"] # which tracker is in this car?
    resources = [aws_dynamodb_table.vehicles.arn]
  }
  statement {
    actions   = ["iot:Publish"] # tell dashboards watching that car
    resources = ["${local.iot_arn}:topic/live/*"]
  }
}

resource "aws_iam_role_policy" "presence" {
  name   = "presence-access"
  role   = aws_iam_role.presence.id
  policy = data.aws_iam_policy_document.presence.json
}

resource "aws_lambda_function" "presence" {
  function_name    = "${local.project}-presence"
  role             = aws_iam_role.presence.arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = "app.presence.handler"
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

  depends_on = [aws_cloudwatch_log_group.presence, aws_iam_role_policy_attachment.presence_logs]
}

# Every connect and disconnect, except browsers: dashboards connect under names that start with "web-".
resource "aws_iot_topic_rule" "presence" {
  name        = "sammy_presence"
  enabled     = true
  sql         = "SELECT * FROM '$aws/events/presence/#' WHERE NOT startswith(clientId, 'web-')"
  sql_version = "2016-03-23"

  lambda {
    function_arn = aws_lambda_function.presence.arn
  }
}

# Let IoT Core run the Lambda, but only through this rule.
resource "aws_lambda_permission" "presence" {
  statement_id  = "AllowPresenceRule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.presence.function_name
  principal     = "iot.amazonaws.com"
  source_arn    = aws_iot_topic_rule.presence.arn
}