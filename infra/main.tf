terraform {
  required_version = ">= 1.6"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 6.0" }
    archive = { source = "hashicorp/archive", version = "~> 2.4" }
  }
}

provider "aws" {
  region = "us-east-1" # credentials come from AWS_PROFILE
}

variable "dashboard_url" {
  type = string
}

variable "ticket_secret" {
  type      = string
  sensitive = true
}

variable "sketchfab_token" {
  type      = string
  sensitive = true
}

locals {
  project           = "sammy-telemetry"
  dashboard_origins = [var.dashboard_url, "http://localhost:8000"] # the live dashboard and local testing

  tables = { # every Lambda gets the table names; its permissions decide which ones it can use
    TELEMATICS_TABLE = aws_dynamodb_table.telematics.name
    VEHICLES_TABLE   = aws_dynamodb_table.vehicles.name
    DEVICES_TABLE    = aws_dynamodb_table.devices.name
  }
}

# One bundle of code, shared by every Lambda except the MCP server
data "archive_file" "lambda" {
  type        = "zip"
  source_dir  = "${path.module}/../build/lambda"
  output_path = "${path.module}/../build/lambda.zip"
}
