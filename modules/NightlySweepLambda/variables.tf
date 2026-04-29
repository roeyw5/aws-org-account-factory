variable "region" {
  description = "AWS region for resources"
  type        = string
}

variable "schedule_expression" {
  description = "EventBridge schedule expression for nightly sweep"
  type        = string
  default     = "cron(0 22 * * ? *)"
}

variable "sweep_mode" {
  description = "Sweep mode: dry-run (log only) or enforce (stop resources)"
  type        = string
  default     = "dry-run"
}

variable "parent_ou_id" {
  description = "ID of the parent OU to sweep (e.g. Sandboxes OU)"
  type        = string
}

variable "slack_webhook_parameter_name" {
  description = "SSM Parameter Store name for Slack webhook URL"
  type        = string
  default     = "/terraform/shared/slack-webhook"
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
