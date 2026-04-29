variable "function_name" {
  description = "Name of the Lambda function"
  type        = string
}

variable "sns_topic_arn" {
  description = "ARN of the SNS topic to subscribe to"
  type        = string
}

variable "workspace_name" {
  description = "Terraform workspace name to identify which webhook to use"
  type        = string
}

variable "parameter_store_prefix" {
  description = "Prefix for Parameter Store paths"
  type        = string
  default     = "/terraform"
}