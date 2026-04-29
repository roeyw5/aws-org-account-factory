output "lambda_function_arn" {
  description = "ARN of the account freeze Lambda function"
  value       = aws_lambda_function.account_freeze.arn
}

output "lambda_function_name" {
  description = "Name of the account freeze Lambda function"
  value       = aws_lambda_function.account_freeze.function_name
}
