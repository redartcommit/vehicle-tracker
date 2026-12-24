# ---------- Admin console: invite people, register vehicles, set owners, assign trackers ----------
# Its own Lambda at /admin/..., with its own role, so the main API can stay read-only.
# The code checks that the caller is a signed-in member of the "admins" group.

module "admin" {
  source          = "./modules/lambda"
  project         = local.project
  name            = "admin"
  handler         = "app.handlers.admin.handler"
  bundle          = data.archive_file.lambda
  timeout_seconds = 15
  memory_mb       = 512

  environment = merge(local.tables, local.dashboard_sign_in, {
    USER_POOL_ID = aws_cognito_user_pool.people.id
  })

  permissions = [
    { # list the vehicles and trackers; make a vehicle, set its owner, put a tracker in it
      actions   = ["dynamodb:Scan", "dynamodb:GetItem", "dynamodb:UpdateItem"]
      resources = [aws_dynamodb_table.vehicles.arn, aws_dynamodb_table.devices.arn]
    },
    { # who can sign in, who's an admin, and invite someone
      actions = [
        "cognito-idp:ListUsers", "cognito-idp:ListUsersInGroup",
        "cognito-idp:AdminCreateUser", "cognito-idp:AdminAddUserToGroup",
      ]
      resources = [aws_cognito_user_pool.people.arn]
    },
  ]

  called_by = { id = "AllowAPIGatewayAdmin", service = "apigateway", source_arn = local.any_route }
}
