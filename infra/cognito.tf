# ---------- Amazon Cognito: sign-in for people (the dashboard and Claude) ----------
# Devices prove who they are with certificates (iot.tf). People sign in here and get tokens instead.

variable "login_domain_prefix" {
  description = "Prefix for the hosted sign-in page; must be unique in us-east-1"
  default     = "sammy-telematics"
}

# The user directory: who can sign in, and how.
resource "aws_cognito_user_pool" "people" {
  name = "${local.project}-users"

  username_attributes      = ["email"]   # people sign in with their email
  auto_verified_attributes = ["email"]

  admin_create_user_config {
    allow_admin_create_user_only = true   # no public sign-up: an admin adds each person

    # The email Cognito sends when an admin invites someone. {username} and {####} are filled in by Cognito.
    invite_message_template {
      email_subject = "You're invited to SAMMY Telematics"
      email_message = <<-EOT
        <p>Hi,</p>
        <p>You've been given access to SAMMY Telematics, where you can see your vehicle's location, health and trips.</p>
        <p><b>Sign in here:</b> <a href="${var.dashboard_url}">${var.dashboard_url}</a></p>
        <p>Email: <b>{username}</b><br>Temporary password: <b>{####}</b></p>
        <p>Open the link, choose Sign in, and enter these. You'll be asked to pick your own password right away.
        The temporary password stops working after 7 days.</p>
      EOT
      sms_message   = "SAMMY Telematics: your username is {username} and your temporary password is {####}"
    }
  }

  password_policy {
    minimum_length    = 8
    require_lowercase = true
    require_uppercase = true
    require_numbers   = true
    require_symbols   = false
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"   # forgot password = a code by email
      priority = 1
    }
  }
}

# The hosted sign-in page, run by Cognito: https://<prefix>.auth.us-east-1.amazoncognito.com
resource "aws_cognito_user_pool_domain" "login" {
  domain       = var.login_domain_prefix
  user_pool_id = aws_cognito_user_pool.people.id
}

# Admins see every car. Everyone else sees only the cars they own.
resource "aws_cognito_user_group" "admins" {
  name         = "admins"
  user_pool_id = aws_cognito_user_pool.people.id
  description  = "Can see every vehicle"
}

# The dashboard's app client. A web page can't keep a secret, so there's none:
# it signs in with the authorization code flow plus PKCE.
resource "aws_cognito_user_pool_client" "dashboard" {
  name         = "dashboard"
  user_pool_id = aws_cognito_user_pool.people.id

  generate_secret                      = false
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  supported_identity_providers         = ["COGNITO"]
  explicit_auth_flows                  = ["ALLOW_REFRESH_TOKEN_AUTH"]

  # Where Cognito may send people back after sign-in: the live dashboard and local testing.
  callback_urls = ["${var.dashboard_url}/", "http://localhost:8000/"]
  logout_urls   = ["${var.dashboard_url}/", "http://localhost:8000/"]

  access_token_validity  = 60   # the pass the API checks: one hour
  id_token_validity      = 60
  refresh_token_validity = 30   # stay signed in for 30 days
  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }

  enable_token_revocation       = true
  prevent_user_existence_errors = "ENABLED"   # a wrong email gets the same error as a wrong password
}

# The MCP server, described to Cognito as something tokens can be issued for.
# Its identifier is the server's exact address, so a token made for it can't be replayed at another server.
resource "aws_cognito_resource_server" "mcp" {
  identifier   = local.mcp_url
  name         = "mcp"
  user_pool_id = aws_cognito_user_pool.people.id

  scope {
    scope_name        = "read"
    scope_description = "Read vehicle data through the MCP tools"
  }
}

# Claude's app client. Like the dashboard it can't keep a secret, so it uses the code flow plus PKCE.
resource "aws_cognito_user_pool_client" "claude" {
  name         = "claude"
  user_pool_id = aws_cognito_user_pool.people.id

  generate_secret                      = false
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "${aws_cognito_resource_server.mcp.identifier}/read"]
  supported_identity_providers         = ["COGNITO"]
  explicit_auth_flows                  = ["ALLOW_REFRESH_TOKEN_AUTH"]

  # Where Cognito sends people back after sign-in: Claude's own callback address.
  callback_urls = ["https://claude.ai/api/mcp/auth_callback", "https://claude.com/api/mcp/auth_callback"]

  access_token_validity  = 60
  id_token_validity      = 60
  refresh_token_validity = 30
  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }

  enable_token_revocation       = true
  prevent_user_existence_errors = "ENABLED"
}

output "cognito_user_pool_id" {
  value = aws_cognito_user_pool.people.id
}

output "cognito_issuer" {
  value = "https://${aws_cognito_user_pool.people.endpoint}"   # the API trusts tokens from here
}

output "cognito_login_url" {
  value = "https://${aws_cognito_user_pool_domain.login.domain}.auth.us-east-1.amazoncognito.com"
}

output "cognito_dashboard_client_id" {
  value = aws_cognito_user_pool_client.dashboard.id
}

output "cognito_claude_client_id" {
  value = aws_cognito_user_pool_client.claude.id   # pasted into the connector's Advanced settings
}