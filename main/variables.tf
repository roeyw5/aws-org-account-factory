variable "region" {
  type = string
}
variable "tags" {}

# @@@@@@@@@@@@@@@@@@ OU @@@@@@@@@@@@@@@@@@@@@@@@
variable "scp_ids" {
  description = "List of SCP ARNs to attach to the OU"
  type        = list(string)
  default     = []

}

# @@@@@@@@@@@@@@@@@@ Accounts @@@@@@@@@@@@@@@@@@
variable "account_list" {
  description = "List of account details"
  type = list(object({
    name  = string
    email = string
  }))
}

variable "iam_user_access_to_billing" {
  description = "Whether IAM users can access billing/Cost Explorer console (ALLOW/DENY). Note: Immutable after account creation."
  type        = string
  default     = "ALLOW"
}

variable "trusted_account_arns" {
  description = "List of IAM root ARNs allowed to assume OrganizationAccountAccessRole in each new account. Typically the management account, plus any additional admin accounts."
  type        = list(string)
  default     = []
}

# @@@@@@@@@@@@@@@@@@ Budgets @@@@@@@@@@@@@@@@@@@
variable "budget_limit" {
  description = "Daily budget limit in USD"
  type        = string
}

variable "alert_emails" {
  description = "List of email addresses to send budget alerts"
  type        = list(string)
}

variable "parent_ou_id" {
  description = "The parent OU ID where the new OU will be created"
  type        = string
}

variable "create_ou" {
  description = "Whether to create a new OU or use existing parent OU"
  type        = bool
  default     = false

}

variable "cost_category_name" {
  description = "The name for the Cost Explorer cost category."
  type        = string
  default     = "Team"
}

variable "ou_name" {
  description = "Name of the new OU if create_ou is true"
  type        = string
  default     = null

}

# @@@@@@@@@@@@@@@@@@ Slack Integration @@@@@@@@@@@@@@@@@@@
variable "slack_notifications_enabled" {
  description = "Enable Slack notifications for budget alerts"
  type        = bool
  default     = false
}

variable "slack_webhook_parameter_name" {
  description = "Parameter Store path for Slack webhook (e.g., /terraform/shared/slack-webhook)"
  type        = string
  default     = ""
}

variable "shared_sns_topic_arn" {
  description = "ARN of shared SNS topic for budget alerts (optional - if not provided, creates new topic per team)"
  type        = string
  default     = ""
}
