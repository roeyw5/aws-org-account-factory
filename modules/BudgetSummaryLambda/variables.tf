variable "region" {
  description = "AWS region for resources"
  type        = string
}

variable "sqs_queue_arn" {
  description = "ARN of the SQS queue containing budget alerts"
  type        = string
}

variable "sqs_queue_url" {
  description = "URL of the SQS queue containing budget alerts"
  type        = string
}

variable "parameter_store_prefix" {
  description = "Prefix for Parameter Store paths"
  type        = string
  default     = "/terraform"
}

variable "workspace_name" {
  description = "Workspace name for retrieving Slack webhook"
  type        = string
  default     = "shared"
}

variable "alarm_sns_topic_arn" {
  description = "SNS topic ARN for CloudWatch alarms (optional)"
  type        = string
  default     = ""
}
