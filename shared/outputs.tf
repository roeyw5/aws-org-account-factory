output "sns_topic_arn" {
  description = "ARN of the shared budget alerts SNS topic"
  value       = aws_sns_topic.budget_alerts.arn
}

output "sqs_queue_arn" {
  description = "ARN of the budget alerts SQS queue"
  value       = aws_sqs_queue.budget_alerts.arn
}

output "sqs_queue_url" {
  description = "URL of the budget alerts SQS queue"
  value       = aws_sqs_queue.budget_alerts.url
}

output "sqs_dlq_arn" {
  description = "ARN of the budget alerts DLQ"
  value       = aws_sqs_queue.budget_alerts_dlq.arn
}

output "lambda_function_arn" {
  description = "ARN of the budget summary Lambda function"
  value       = module.budget_summary_lambda.lambda_function_arn
}

output "lambda_function_name" {
  description = "Name of the budget summary Lambda function"
  value       = module.budget_summary_lambda.lambda_function_name
}

output "eventbridge_rule_arn" {
  description = "ARN of the EventBridge rule for daily trigger"
  value       = module.budget_summary_lambda.eventbridge_rule_arn
}

output "nightly_sweep_lambda_arn" {
  description = "ARN of the nightly sweep Lambda function"
  value       = module.nightly_sweep.lambda_function_arn
}

output "nightly_sweep_lambda_name" {
  description = "Name of the nightly sweep Lambda function"
  value       = module.nightly_sweep.lambda_function_name
}

output "account_freeze_lambda_arn" {
  description = "ARN of the account freeze Lambda function"
  value       = module.account_freeze.lambda_function_arn
}

output "account_freeze_lambda_name" {
  description = "Name of the account freeze Lambda function"
  value       = module.account_freeze.lambda_function_name
}
