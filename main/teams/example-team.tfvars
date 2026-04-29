#====================#
# Global Settings
#====================#
region = "us-east-1"

# Resource tagging — applied to all resources via provider default_tags
tags = {
  creation_date   = "DD/MM/YYYY"
  expiration_date = "DD/MM/YYYY"
  team            = "example-team"
  created_by      = "your-name"
  made_by         = "Terraform"
}

#====================#
# Organization Configuration
#====================#
# Set to true to create a new OU under parent_ou_id; false to attach accounts
# directly to parent_ou_id (the OU itself must already exist).
create_ou = true

# Parent OU ID — find via:
#   aws organizations list-organizational-units-for-parent --parent-id <root-id>
parent_ou_id = "ou-xxxx-xxxxxxxx"

# SCPs to attach to the OU. These are created out-of-band (see scps/) and
# referenced by ID. Recommended baseline = all three:
scp_ids = [
  "p-xxxxxxxx", # Sandbox-Resources-Guardrail
  "p-xxxxxxxx", # Sandbox-Approved-Regions-Only
  "p-xxxxxxxx", # Sandbox-Admin-Boundary
]

# Used for OU name (if create_ou=true), credentials filename, and budget naming.
ou_name = "example-team"

#====================#
# Cost Management
#====================#
cost_category_name = "ExampleTeam"

#====================#
# Account Configuration
#====================#
# One AWS account per member. Each email must be globally unique across AWS.
# A common pattern: alias the same inbox with +tags (you+member-01@example.com).
account_list = [
  { name = "Member-01", email = "member-01@example.com" },
  { name = "Member-02", email = "member-02@example.com" },
  { name = "Member-03", email = "member-03@example.com" },
  { name = "Member-04", email = "member-04@example.com" },
  { name = "Member-05", email = "member-05@example.com" },
]

# IAM root ARNs allowed to assume OrganizationAccountAccessRole in each new
# account. Always include the management account; add admin accounts as needed.
trusted_account_arns = [
  "arn:aws:iam::123456789012:root", # management account
]

#====================#
# IAM / Billing
#====================#
# ALLOW: members can access Cost Explorer console (good for FinOps practice).
# DENY: only root user sees billing (more restrictive).
# WARNING: immutable after account creation.
iam_user_access_to_billing = "ALLOW"

#====================#
# Budget Settings
#====================#
budget_limit = "10" # Daily limit in USD; alerts fire at 100%, 300%, 500%
alert_emails = ["admin@example.com"]

#====================#
# Slack Integration (optional)
#====================#
slack_notifications_enabled  = true
slack_webhook_parameter_name = "/terraform/shared/slack-webhook"

# Shared SNS topic from the shared/ root module. Replace 123456789012 with
# your management account ID and the region with your shared/ region.
shared_sns_topic_arn = "arn:aws:sns:us-east-1:123456789012:shared-budget-alerts"
