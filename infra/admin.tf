# ---------- Admin console: invite people, register vehicles, set owners, assign trackers ----------
# Its own Lambda at /admin/..., with its own role, so the main API can stay read-only.
# The code checks that the caller is a signed-in member of the "admins" group.

resource "aws_cloudwatch_log_group" "admin" {
  name              = "/aws/lambda/${local.project}-admin"
  retention_in_days = 14
}

resource "aws_iam_role" "admin" {
  name               = "${local.project}-admin"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "admin_logs" {
  role       = aws_iam_role.admin.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "admin" {
  statement {
    actions   = ["dynamodb:Scan", "dynamodb:GetItem", "dynamodb:UpdateItem"] # list the cars; make one, set its owner
    resources = [aws_dynamodb_table.vehicles.arn]
  }
  statement {
    actions   = ["dynamodb:Scan", "dynamodb:GetItem", "dynamodb:UpdateItem"] # list the trackers; put one in a car
    resources = [aws_dynamodb_table.devices.arn]
  }
  statement {
    actions = [
      "cognito-idp:ListUsers", "cognito-idp:ListUsersInGroup",            # who can sign in, and who's an admin
      "cognito-idp:AdminCreateUser", "cognito-idp:AdminAddUserToGroup",   # invite someone
    ]
    resources = [aws_cognito_user_pool.people.arn]
  }
}

resource "aws_iam_role_policy" "admin" {
  name   = "admin-access"
  role   = aws_iam_role.admin.id
  policy = data.aws_iam_policy_document.admin.json
}

resource "aws_lambda_function" "admin" {
  function_name    = "${local.project}-admin"
  role             = aws_iam_role.admin.arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = "app.admin.handler"
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256
  timeout          = 15
  memory_size      = 512

  environment {
    variables = {
      STORE_DB           = "dynamo"
      TELEMATICS_TABLE   = aws_dynamodb_table.telematics.name
      VEHICLES_TABLE     = aws_dynamodb_table.vehicles.name
      DEVICES_TABLE      = aws_dynamodb_table.devices.name
      COGNITO_ISSUER     = "https://${aws_cognito_user_pool.people.endpoint}"
      COGNITO_CLIENT_IDS = aws_cognito_user_pool_client.dashboard.id # only sign-ins from the dashboard
      USER_POOL_ID       = aws_cognito_user_pool.people.id
    }
  }

  depends_on = [aws_cloudwatch_log_group.admin, aws_iam_role_policy_attachment.admin_logs]
}

resource "aws_apigatewayv2_integration" "admin" {
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.admin.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "admin" {
  api_id    = aws_apigatewayv2_api.http.id
  route_key = "ANY /admin/{proxy+}" # more specific than $default, so /admin/... goes here
  target    = "integrations/${aws_apigatewayv2_integration.admin.id}"
}

resource "aws_lambda_permission" "admin_apigw" {
  statement_id  = "AllowAPIGatewayAdmin"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.admin.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
}