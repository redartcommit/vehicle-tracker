# ---------- Nightly rollup: adds up each vehicle's finished days and stores the totals on the vehicle's row ----------
# Same code bundle as the API. Its own role, because it's the only code allowed to write those totals.

resource "aws_cloudwatch_log_group" "rollup" {
  name              = "/aws/lambda/${local.project}-rollup"
  retention_in_days = 14
}

resource "aws_iam_role" "rollup" {
  name               = "${local.project}-rollup"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "rollup_logs" {
  role       = aws_iam_role.rollup.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "rollup" {
  statement {
    actions   = ["dynamodb:Query"] # read a day's readings
    resources = [aws_dynamodb_table.telematics.arn]
  }
  statement {
    actions   = ["dynamodb:Scan", "dynamodb:GetItem", "dynamodb:UpdateItem"] # list the cars, read and save each one's daily totals
    resources = [aws_dynamodb_table.vehicles.arn]
  }
}

resource "aws_iam_role_policy" "rollup" {
  name   = "rollup-access"
  role   = aws_iam_role.rollup.id
  policy = data.aws_iam_policy_document.rollup.json
}

resource "aws_lambda_function" "rollup" {
  function_name    = "${local.project}-rollup"
  role             = aws_iam_role.rollup.arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = "app.rollup.handler"
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256
  timeout          = 300 # the first run fills in up to 29 days per car
  memory_size      = 512

  environment {
    variables = {
      STORE_DB         = "dynamo"
      TELEMATICS_TABLE = aws_dynamodb_table.telematics.name
      VEHICLES_TABLE   = aws_dynamodb_table.vehicles.name
    }
  }

  depends_on = [aws_cloudwatch_log_group.rollup, aws_iam_role_policy_attachment.rollup_logs]
}

# The schedule: every day at 00:20 UTC, just after the day being added up has ended.
resource "aws_cloudwatch_event_rule" "rollup" {
  name                = "${local.project}-rollup-nightly"
  schedule_expression = "cron(20 0 * * ? *)"
}

resource "aws_cloudwatch_event_target" "rollup" {
  rule = aws_cloudwatch_event_rule.rollup.name
  arn  = aws_lambda_function.rollup.arn
}

# Let the schedule run the Lambda, and nothing else.
resource "aws_lambda_permission" "rollup_schedule" {
  statement_id  = "AllowNightlySchedule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.rollup.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.rollup.arn
}