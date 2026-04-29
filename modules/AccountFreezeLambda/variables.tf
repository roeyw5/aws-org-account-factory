variable "region" {
  description = "AWS region for resources"
  type        = string
}

variable "frozen_ou_id" {
  description = "ID of the Frozen OU to move over-budget accounts to"
  type        = string
}

variable "parent_ou_id" {
  description = "ID of the parent OU to scope freeze actions (e.g. Sandboxes OU)"
  type        = string
}

variable "sns_topic_arn" {
  description = "ARN of the SNS topic to subscribe to for budget alerts"
  type        = string
}

variable "slack_webhook_parameter_name" {
  description = "SSM Parameter Store name for Slack webhook URL"
  type        = string
  default     = "/terraform/shared/slack-webhook"
}

variable "freeze_mode" {
  description = "Freeze mode: dry-run (log only) or enforce (move account and stop resources)"
  type        = string
  default     = "dry-run"

  validation {
    condition     = contains(["dry-run", "enforce"], var.freeze_mode)
    error_message = "freeze_mode must be 'dry-run' or 'enforce'"
  }
}

variable "log_retention_days" {
  description = "CloudWatch log retention in days"
  type        = number
  default     = 14
}

variable "alarm_sns_topic_arn" {
  description = "SNS topic ARN for CloudWatch alarms (optional)"
  type        = string
  default     = ""
}
