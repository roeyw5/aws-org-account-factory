# Immediate notification Lambda — DISABLED, preserved for rollback
# This module created immediate per-alert Slack notifications, deprecated in
# favor of the daily summary Lambda. To rollback: uncomment all resources
# below and run terraform apply.

# data "archive_file" "lambda_zip" {
#   type        = "zip"
#   source_file = "${path.module}/lambda_function.py"
#   output_path = "${path.module}/lambda_function.zip"
# }

# resource "aws_iam_role" "lambda_role" {
#   name = "${var.function_name}-role"

#   assume_role_policy = jsonencode({
#     Version = "2012-10-17"
#     Statement = [
#       {
#         Action = "sts:AssumeRole"
#         Effect = "Allow"
#         Principal = {
#           Service = "lambda.amazonaws.com"
#         }
#       }
#     ]
#   })
# }

# resource "aws_iam_role_policy" "lambda_policy" {
#   name = "${var.function_name}-policy"
#   role = aws_iam_role.lambda_role.id

#   policy = jsonencode({
#     Version = "2012-10-17"
#     Statement = [
#       {
#         Effect = "Allow"
#         Action = [
#           "logs:CreateLogGroup",
#           "logs:CreateLogStream",
#           "logs:PutLogEvents"
#         ]
#         Resource = "arn:aws:logs:*:*:*"
#       },
#       {
#         Effect = "Allow"
#         Action = [
#           "ssm:GetParameter"
#         ]
#         Resource = "arn:aws:ssm:*:*:parameter${var.parameter_store_prefix}/*"
#       }
#     ]
#   })
# }

# resource "aws_lambda_function" "slack_notifier" {
#   filename         = data.archive_file.lambda_zip.output_path
#   function_name    = var.function_name
#   role             = aws_iam_role.lambda_role.arn
#   handler          = "lambda_function.lambda_handler"
#   source_code_hash = data.archive_file.lambda_zip.output_base64sha256
#   runtime          = "python3.9"
#   timeout          = 30

#   environment {
#     variables = {
#       WORKSPACE_NAME         = var.workspace_name
#       PARAMETER_STORE_PREFIX = var.parameter_store_prefix
#     }
#   }
# }

# resource "aws_lambda_permission" "sns_invoke" {
#   statement_id  = "AllowExecutionFromSNS"
#   action        = "lambda:InvokeFunction"
#   function_name = aws_lambda_function.slack_notifier.function_name
#   principal     = "sns.amazonaws.com"
#   source_arn    = var.sns_topic_arn
# }

# resource "aws_sns_topic_subscription" "lambda_subscription" {
#   topic_arn = var.sns_topic_arn
#   protocol  = "lambda"
#   endpoint  = aws_lambda_function.slack_notifier.arn
# }