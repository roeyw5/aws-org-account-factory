output "lambda_function_arn" {
  description = "ARN of the nightly sweep Lambda function"
  value       = aws_lambda_function.nightly_sweep.arn
}

output "lambda_function_name" {
  description = "Name of the nightly sweep Lambda function"
  value       = aws_lambda_function.nightly_sweep.function_name
}

output "eventbridge_rule_arn" {
  description = "ARN of the EventBridge rule"
  value       = aws_cloudwatch_event_rule.nightly_trigger.arn
}

output "eventbridge_rule_name" {
  description = "Name of the EventBridge rule"
  value       = aws_cloudwatch_event_rule.nightly_trigger.name
}

output "lambda_log_group_name" {
  description = "Name of the Lambda CloudWatch log group"
  value       = aws_cloudwatch_log_group.lambda_logs.name
}
