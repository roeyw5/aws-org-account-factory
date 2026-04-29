variable "accounts" {
  description = "List of account IDs for which budgets will be created"
  type = list(object({
    name  = string
    email = string
    id    = string
  }))
}

variable "budget_limit" {
  description = "Daily budget limit in USD"
  type        = string
}

variable "alert_emails" {
  description = "List of email addresses to send budget alerts"
  type        = list(string)
}

variable "ou_name" {
  description = "Name of the OU to use in budget naming"
  type        = string
}

variable "sns_topic_arn" {
  description = "ARN of SNS topic for budget alerts (optional)"
  type        = string
  default     = ""
}

variable "slack_notifications_enabled" {
  description = "Enable Slack notifications via SNS"
  type        = bool
  default     = false
}
