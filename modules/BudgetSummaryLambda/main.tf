# Lambda function for daily budget summary
# Triggered by EventBridge at 16:00 UTC daily
# Processes all SQS messages and sends consolidated summary to Slack

# Package Lambda function with dependencies
data "archive_file" "lambda_zip" {
  type        = "zip"
  source_file = "${path.module}/lambda_function.py"
  output_path = "${path.module}/lambda_function.zip"
}

# IAM role for Lambda execution
resource "aws_iam_role" "lambda_role" {
  name = "budget-summary-lambda-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
      }
    ]
  })

  tags = {
    Name        = "budget-summary-lambda-role"
    Purpose     = "IAM role for budget summary Lambda function"
    Environment = "shared"
  }
}

# IAM policy for Lambda permissions
resource "aws_iam_role_policy" "lambda_policy" {
  name = "budget-summary-lambda-policy"
  role = aws_iam_role.lambda_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:*:*:*"
      },
      {
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:DeleteMessageBatch",
          "sqs:GetQueueAttributes"
        ]
        Resource = var.sqs_queue_arn
      },
      {
        Effect = "Allow"
        Action = [
          "ssm:GetParameter"
        ]
        Resource = "arn:aws:ssm:${var.region}:*:parameter${var.parameter_store_prefix}/${var.workspace_name}/slack-webhook"
      },
      {
        Effect = "Allow"
        Action = [
          "ce:GetCostAndUsage"
        ]
        Resource = "*"
      }
    ]
  })
}

# Lambda function
resource "aws_lambda_function" "budget_summary" {
  filename         = data.archive_file.lambda_zip.output_path
  function_name    = "shared-budget-summary-lambda"
  role             = aws_iam_role.lambda_role.arn
  handler          = "lambda_function.lambda_handler"
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256
  runtime          = "python3.12"
  timeout          = 60
  memory_size      = 256

  environment {
    variables = {
      PARAMETER_STORE_PREFIX = var.parameter_store_prefix
      WORKSPACE_NAME         = var.workspace_name
      SQS_QUEUE_URL          = var.sqs_queue_url
    }
  }

  tags = {
    Name        = "shared-budget-summary-lambda"
    Purpose     = "Generate daily summary of budget alerts from SQS"
    Environment = "shared"
  }
}

# CloudWatch Log Group for Lambda
resource "aws_cloudwatch_log_group" "lambda_logs" {
  name              = "/aws/lambda/${aws_lambda_function.budget_summary.function_name}"
  retention_in_days = 14

  tags = {
    Name        = "budget-summary-lambda-logs"
    Purpose     = "CloudWatch logs for budget summary Lambda"
    Environment = "shared"
  }
}

# EventBridge rule for daily trigger at 16:00 UTC
resource "aws_cloudwatch_event_rule" "daily_trigger" {
  name                = "daily-budget-summary-trigger"
  description         = "Trigger budget summary Lambda daily at 16:00 UTC"
  schedule_expression = "cron(0 16 * * ? *)"

  tags = {
    Name        = "daily-budget-summary-trigger"
    Purpose     = "Schedule daily budget summary generation"
    Environment = "shared"
  }
}

# EventBridge target - Lambda function
resource "aws_cloudwatch_event_target" "lambda_target" {
  rule      = aws_cloudwatch_event_rule.daily_trigger.name
  target_id = "BudgetSummaryLambda"
  arn       = aws_lambda_function.budget_summary.arn
}

# Permission for EventBridge to invoke Lambda
resource "aws_lambda_permission" "allow_eventbridge" {
  statement_id  = "AllowExecutionFromEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.budget_summary.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.daily_trigger.arn
}

# CloudWatch Alarm for Lambda errors
resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  alarm_name          = "budget-summary-lambda-errors"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "Errors"
  namespace           = "AWS/Lambda"
  period              = 300
  statistic           = "Sum"
  threshold           = 0
  alarm_description   = "Alert when budget summary Lambda encounters errors"
  treat_missing_data  = "notBreaching"

  dimensions = {
    FunctionName = aws_lambda_function.budget_summary.function_name
  }

  alarm_actions = var.alarm_sns_topic_arn != "" ? [var.alarm_sns_topic_arn] : []

  tags = {
    Name        = "budget-summary-lambda-errors"
    Purpose     = "Monitor Lambda execution failures"
    Environment = "shared"
  }
}
