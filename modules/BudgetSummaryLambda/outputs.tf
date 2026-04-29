output "lambda_function_arn" {
  description = "ARN of the budget summary Lambda function"
  value       = aws_lambda_function.budget_summary.arn
}

output "lambda_function_name" {
  description = "Name of the budget summary Lambda function"
  value       = aws_lambda_function.budget_summary.function_name
}

output "eventbridge_rule_arn" {
  description = "ARN of the EventBridge rule"
  value       = aws_cloudwatch_event_rule.daily_trigger.arn
}

output "eventbridge_rule_name" {
  description = "Name of the EventBridge rule"
  value       = aws_cloudwatch_event_rule.daily_trigger.name
}

output "lambda_log_group_name" {
  description = "Name of the Lambda CloudWatch log group"
  value       = aws_cloudwatch_log_group.lambda_logs.name
}
