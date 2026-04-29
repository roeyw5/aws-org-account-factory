# Account Freeze Lambda
# Triggered by SNS budget alerts when accounts exceed 300% of daily budget
# Moves account to Frozen OU and stops all running resources

data "archive_file" "lambda_zip" {
  type        = "zip"
  source_file = "${path.module}/lambda_function.py"
  output_path = "${path.module}/lambda_function.zip"
}

resource "aws_iam_role" "lambda_role" {
  name = "account-freeze-lambda-role"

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
    Name        = "account-freeze-lambda-role"
    Purpose     = "IAM role for account freeze Lambda function"
    Environment = "shared"
  }
}

resource "aws_iam_role_policy" "lambda_policy" {
  name = "account-freeze-lambda-policy"
  role = aws_iam_role.lambda_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "CloudWatchLogs"
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:*:*:*"
      },
      {
        Sid    = "ReadSSMParams"
        Effect = "Allow"
        Action = [
          "ssm:GetParameter"
        ]
        Resource = "arn:aws:ssm:${var.region}:*:parameter${var.slack_webhook_parameter_name}"
      },
      {
        Sid    = "OrganizationsAccess"
        Effect = "Allow"
        Action = [
          "organizations:MoveAccount",
          "organizations:ListParents",
          "organizations:DescribeOrganizationalUnit"
        ]
        Resource = "*"
      },
      {
        Sid      = "AssumeSandboxAccountRole"
        Effect   = "Allow"
        Action   = "sts:AssumeRole"
        Resource = "arn:aws:iam::*:role/OrganizationAccountAccessRole"
      }
    ]
  })
}

resource "aws_lambda_function" "account_freeze" {
  filename                       = data.archive_file.lambda_zip.output_path
  function_name                  = "shared-account-freeze"
  role                           = aws_iam_role.lambda_role.arn
  handler                        = "lambda_function.lambda_handler"
  source_code_hash               = data.archive_file.lambda_zip.output_base64sha256
  runtime                        = "python3.12"
  timeout                        = 180
  memory_size                    = 256
  reserved_concurrent_executions = 1

  environment {
    variables = {
      FREEZE_MODE                  = var.freeze_mode
      SWEEP_REGION                 = var.region
      FROZEN_OU_ID                 = var.frozen_ou_id
      PARENT_OU_ID                 = var.parent_ou_id
      SLACK_WEBHOOK_PARAMETER_NAME = var.slack_webhook_parameter_name
    }
  }

  tags = {
    Name        = "shared-account-freeze"
    Purpose     = "Freeze over-budget accounts and stop resources"
    Environment = "shared"
  }
}

resource "aws_cloudwatch_log_group" "lambda_logs" {
  name              = "/aws/lambda/${aws_lambda_function.account_freeze.function_name}"
  retention_in_days = var.log_retention_days

  tags = {
    Name        = "account-freeze-lambda-logs"
    Purpose     = "CloudWatch logs for account freeze Lambda"
    Environment = "shared"
  }
}

# SNS subscription -- receives all budget alerts, filters in Lambda code
resource "aws_sns_topic_subscription" "budget_alerts" {
  topic_arn = var.sns_topic_arn
  protocol  = "lambda"
  endpoint  = aws_lambda_function.account_freeze.arn
}

resource "aws_lambda_permission" "allow_sns" {
  statement_id  = "AllowExecutionFromSNS"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.account_freeze.function_name
  principal     = "sns.amazonaws.com"
  source_arn    = var.sns_topic_arn
}

resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  alarm_name          = "account-freeze-lambda-errors"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "Errors"
  namespace           = "AWS/Lambda"
  period              = 300
  statistic           = "Sum"
  threshold           = 0
  alarm_description   = "Alert when account freeze Lambda encounters errors"
  treat_missing_data  = "notBreaching"

  dimensions = {
    FunctionName = aws_lambda_function.account_freeze.function_name
  }

  alarm_actions = var.alarm_sns_topic_arn != "" ? [var.alarm_sns_topic_arn] : []

  tags = {
    Name        = "account-freeze-lambda-errors"
    Purpose     = "Monitor account freeze Lambda execution failures"
    Environment = "shared"
  }
}
