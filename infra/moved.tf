# Tells Terraform that these resources only changed names, so it keeps them instead of rebuilding them.
# One use only: delete this file after the apply.

moved {
  from = aws_cloudwatch_log_group.lambda
  to   = module.api.aws_cloudwatch_log_group.logs
}

moved {
  from = aws_iam_role.lambda
  to   = module.api.aws_iam_role.role
}

moved {
  from = aws_iam_role_policy_attachment.logs
  to   = module.api.aws_iam_role_policy_attachment.logs
}

moved {
  from = aws_iam_role_policy.dynamo
  to   = module.api.aws_iam_role_policy.access[0]
}

moved {
  from = aws_lambda_function.api
  to   = module.api.aws_lambda_function.function
}

moved {
  from = aws_lambda_permission.apigw
  to   = module.api.aws_lambda_permission.caller
}

moved {
  from = aws_cloudwatch_log_group.admin
  to   = module.admin.aws_cloudwatch_log_group.logs
}

moved {
  from = aws_iam_role.admin
  to   = module.admin.aws_iam_role.role
}

moved {
  from = aws_iam_role_policy_attachment.admin_logs
  to   = module.admin.aws_iam_role_policy_attachment.logs
}

moved {
  from = aws_iam_role_policy.admin
  to   = module.admin.aws_iam_role_policy.access[0]
}

moved {
  from = aws_lambda_function.admin
  to   = module.admin.aws_lambda_function.function
}

moved {
  from = aws_lambda_permission.admin_apigw
  to   = module.admin.aws_lambda_permission.caller
}

moved {
  from = aws_cloudwatch_log_group.iot_ingest
  to   = module.iot_ingest.aws_cloudwatch_log_group.logs
}

moved {
  from = aws_iam_role.ingest
  to   = module.iot_ingest.aws_iam_role.role
}

moved {
  from = aws_iam_role_policy_attachment.ingest_logs
  to   = module.iot_ingest.aws_iam_role_policy_attachment.logs
}

moved {
  from = aws_iam_role_policy.ingest
  to   = module.iot_ingest.aws_iam_role_policy.access[0]
}

moved {
  from = aws_lambda_function.iot_ingest
  to   = module.iot_ingest.aws_lambda_function.function
}

moved {
  from = aws_lambda_permission.iot
  to   = module.iot_ingest.aws_lambda_permission.caller
}

moved {
  from = aws_cloudwatch_log_group.live_auth
  to   = module.live_auth.aws_cloudwatch_log_group.logs
}

moved {
  from = aws_iam_role.live_auth
  to   = module.live_auth.aws_iam_role.role
}

moved {
  from = aws_iam_role_policy_attachment.live_auth_logs
  to   = module.live_auth.aws_iam_role_policy_attachment.logs
}

moved {
  from = aws_iam_role_policy.live_auth
  to   = module.live_auth.aws_iam_role_policy.access[0]
}

moved {
  from = aws_lambda_function.live_auth
  to   = module.live_auth.aws_lambda_function.function
}

moved {
  from = aws_lambda_permission.live_auth
  to   = module.live_auth.aws_lambda_permission.caller
}

moved {
  from = aws_cloudwatch_log_group.presence
  to   = module.presence.aws_cloudwatch_log_group.logs
}

moved {
  from = aws_iam_role.presence
  to   = module.presence.aws_iam_role.role
}

moved {
  from = aws_iam_role_policy_attachment.presence_logs
  to   = module.presence.aws_iam_role_policy_attachment.logs
}

moved {
  from = aws_iam_role_policy.presence
  to   = module.presence.aws_iam_role_policy.access[0]
}

moved {
  from = aws_lambda_function.presence
  to   = module.presence.aws_lambda_function.function
}

moved {
  from = aws_lambda_permission.presence
  to   = module.presence.aws_lambda_permission.caller
}

moved {
  from = aws_cloudwatch_log_group.rollup
  to   = module.rollup.aws_cloudwatch_log_group.logs
}

moved {
  from = aws_iam_role.rollup
  to   = module.rollup.aws_iam_role.role
}

moved {
  from = aws_iam_role_policy_attachment.rollup_logs
  to   = module.rollup.aws_iam_role_policy_attachment.logs
}

moved {
  from = aws_iam_role_policy.rollup
  to   = module.rollup.aws_iam_role_policy.access[0]
}

moved {
  from = aws_lambda_function.rollup
  to   = module.rollup.aws_lambda_function.function
}

moved {
  from = aws_lambda_permission.rollup_schedule
  to   = module.rollup.aws_lambda_permission.caller
}

moved {
  from = aws_cloudwatch_log_group.mcp
  to   = module.mcp.aws_cloudwatch_log_group.logs
}

moved {
  from = aws_iam_role.mcp
  to   = module.mcp.aws_iam_role.role
}

moved {
  from = aws_iam_role_policy_attachment.mcp_logs
  to   = module.mcp.aws_iam_role_policy_attachment.logs
}

moved {
  from = aws_lambda_function.mcp
  to   = module.mcp.aws_lambda_function.function
}

moved {
  from = aws_lambda_permission.mcp_apigw
  to   = module.mcp.aws_lambda_permission.caller
}

moved {
  from = aws_apigatewayv2_integration.lambda
  to   = aws_apigatewayv2_integration.lambda["api"]
}

moved {
  from = aws_apigatewayv2_integration.admin
  to   = aws_apigatewayv2_integration.lambda["admin"]
}

moved {
  from = aws_apigatewayv2_integration.mcp
  to   = aws_apigatewayv2_integration.lambda["mcp"]
}

moved {
  from = aws_apigatewayv2_route.all
  to   = aws_apigatewayv2_route.to_lambda["$default"]
}

moved {
  from = aws_apigatewayv2_route.admin
  to   = aws_apigatewayv2_route.to_lambda["ANY /admin/{proxy+}"]
}

moved {
  from = aws_apigatewayv2_route.mcp
  to   = aws_apigatewayv2_route.to_lambda["ANY /mcp"]
}

moved {
  from = aws_apigatewayv2_route.mcp_metadata
  to   = aws_apigatewayv2_route.to_lambda["GET /.well-known/oauth-protected-resource/mcp"]
}

moved {
  from = aws_cognito_user_pool_client.dashboard
  to   = aws_cognito_user_pool_client.app["dashboard"]
}

moved {
  from = aws_cognito_user_pool_client.claude
  to   = aws_cognito_user_pool_client.app["claude"]
}
