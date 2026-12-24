# ---------- DynamoDB: readings, vehicles and trackers ----------

# Every reading, kept 30 days.
resource "aws_dynamodb_table" "telematics" {
  name         = "${local.project}-telematics"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "vehicle_id"
  range_key    = "ts"

  attribute {
    name = "vehicle_id"
    type = "S"
  }
  attribute {
    name = "ts"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}

# by_owner answers "which vehicles are mine?", by_vin answers "which vehicle has this VIN?"
resource "aws_dynamodb_table" "vehicles" {
  name         = "${local.project}-vehicles"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "vehicle_id"

  attribute {
    name = "vehicle_id"
    type = "S"
  }
  attribute {
    name = "owner_id"
    type = "S"
  }
  attribute {
    name = "vin"
    type = "S"
  }

  global_secondary_index {
    name            = "by_owner"
    hash_key        = "owner_id"
    projection_type = "ALL"
  }
  global_secondary_index {
    name            = "by_vin"
    hash_key        = "vin"
    projection_type = "ALL"
  }
}

# The trackers: which vehicle each one is in right now.
resource "aws_dynamodb_table" "devices" {
  name         = "${local.project}-devices"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "device_id"

  attribute {
    name = "device_id"
    type = "S"
  }
}
