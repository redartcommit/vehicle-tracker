# ---------- Live push: browsers listen to IoT Core directly ----------
# The ingest Lambda re-publishes each reading on live/<vehicle_id> (see iot.tf for its permission).
# This file is the gatekeeper: the Lambda IoT Core asks when a browser connects, "who is this and what may they hear?"

resource "aws_cloudwatch_log_group" "live_auth" {
  name              = "/aws/lambda/${local.project}-live-auth"
  retention_in_days = 14
}

resource "aws_iam_role" "live_auth" {
  name               = "${local.project}-live-auth"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "live_auth_logs" {
  role       = aws_iam_role.live_auth.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "live_auth" {
  statement {
    actions   = ["dynamodb:Query"] # which cars does this person own? Nothing else.
    resources = ["${aws_dynamodb_table.vehicles.arn}/index/by_owner"]
  }
}

resource "aws_iam_role_policy" "live_auth" {
  name   = "live-auth-access"
  role   = aws_iam_role.live_auth.id
  policy = data.aws_iam_policy_document.live_auth.json
}

resource "aws_lambda_function" "live_auth" {
  function_name    = "${local.project}-live-auth"
  role             = aws_iam_role.live_auth.arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = "app.live.authorizer"
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256
  timeout          = 5 # IoT Core won't wait longer than this for an answer
  memory_size      = 512

  environment {
    variables = {
      STORE_DB           = "dynamo"
      TELEMATICS_TABLE   = aws_dynamodb_table.telematics.name
      VEHICLES_TABLE     = aws_dynamodb_table.vehicles.name
      COGNITO_ISSUER     = "https://${aws_cognito_user_pool.people.endpoint}"
      COGNITO_CLIENT_IDS = aws_cognito_user_pool_client.dashboard.id # only the dashboard's sign-ins; Claude doesn't listen live
      IOT_ARN            = local.iot_arn
    }
  }

  depends_on = [aws_cloudwatch_log_group.live_auth, aws_iam_role_policy_attachment.live_auth_logs]
}

# The authorizer: IoT Core's name for "run this Lambda to decide". The browser asks for it by name when it connects.
# Signing is off because the token it checks is already signed by Cognito.
resource "aws_iot_authorizer" "live" {
  name                    = "sammy-live"
  authorizer_function_arn = aws_lambda_function.live_auth.arn
  signing_disabled        = true
  status                  = "ACTIVE"
}

# Let IoT Core run the Lambda, but only as this authorizer.
resource "aws_lambda_permission" "live_auth" {
  statement_id  = "AllowIoTAuthorizer"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.live_auth.function_name
  principal     = "iot.amazonaws.com"
  source_arn    = aws_iot_authorizer.live.arn
}

output "live_authorizer" {
  value = aws_iot_authorizer.live.name # the dashboard names this when it connects
}