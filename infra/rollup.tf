# ---------- Nightly rollup: adds up each vehicle's finished days and stores the totals on the vehicle's row ----------

module "rollup" {
  source          = "./modules/lambda"
  project         = local.project
  name            = "rollup"
  handler         = "app.handlers.rollup.handler"
  bundle          = data.archive_file.lambda
  timeout_seconds = 300 # the first run fills in up to 29 days per vehicle
  memory_mb       = 512
  environment     = local.tables

  permissions = [
    { # read a day's readings
      actions   = ["dynamodb:Query"]
      resources = [aws_dynamodb_table.telematics.arn]
    },
    { # list the vehicles, read and save each one's daily totals
      actions   = ["dynamodb:Scan", "dynamodb:GetItem", "dynamodb:UpdateItem"]
      resources = [aws_dynamodb_table.vehicles.arn]
    },
  ]

  called_by = { id = "AllowNightlySchedule", service = "events", source_arn = aws_cloudwatch_event_rule.rollup.arn }
}

# Every day at 00:20 UTC, just after the day being added up has ended.
resource "aws_cloudwatch_event_rule" "rollup" {
  name                = "${local.project}-rollup-nightly"
  schedule_expression = "cron(20 0 * * ? *)"
}

resource "aws_cloudwatch_event_target" "rollup" {
  rule = aws_cloudwatch_event_rule.rollup.name
  arn  = module.rollup.arn
}
