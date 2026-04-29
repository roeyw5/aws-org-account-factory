# Nightly Resource Sweep Lambda
# Triggered by EventBridge at 22:00 UTC nightly
# Stops EC2/RDS instances and scales EKS node groups to 0 across sandbox accounts

data "archive_file" "lambda_zip" {
  type        = "zip"
  source_file = "${path.module}/lambda_function.py"
  output_path = "${path.module}/lambda_function.zip"
}

resource "aws_iam_role" "lambda_role" {
  name = "nightly-sweep-lambda-role"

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
    Name        = "nightly-sweep-lambda-role"
    Purpose     = "IAM role for nightly sweep Lambda function"
    Environment = "shared"
  }
}

resource "aws_iam_role_policy" "lambda_policy" {
  name = "nightly-sweep-lambda-policy"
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
        Sid    = "ListOrgStructure"
        Effect = "Allow"
        Action = [
          "organizations:ListOrganizationalUnitsForParent",
          "organizations:ListAccountsForParent"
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

resource "aws_lambda_function" "nightly_sweep" {
  filename                       = data.archive_file.lambda_zip.output_path
  function_name                  = "shared-nightly-sweep"
  role                           = aws_iam_role.lambda_role.arn
  handler                        = "lambda_function.lambda_handler"
  source_code_hash               = data.archive_file.lambda_zip.output_base64sha256
  runtime                        = "python3.12"
  timeout                        = 600
  memory_size                    = 512
  reserved_concurrent_executions = 1

  environment {
    variables = {
      SWEEP_MODE                   = var.sweep_mode
      SWEEP_REGION                 = var.region
      PARENT_OU_ID                 = var.parent_ou_id
      SLACK_WEBHOOK_PARAMETER_NAME = var.slack_webhook_parameter_name
    }
  }

  tags = {
    Name        = "shared-nightly-sweep"
    Purpose     = "Nightly resource sweep across sandbox accounts"
    Environment = "shared"
  }
}

resource "aws_cloudwatch_log_group" "lambda_logs" {
  name              = "/aws/lambda/${aws_lambda_function.nightly_sweep.function_name}"
  retention_in_days = var.log_retention_days

  tags = {
    Name        = "nightly-sweep-lambda-logs"
    Purpose     = "CloudWatch logs for nightly sweep Lambda"
    Environment = "shared"
  }
}

resource "aws_cloudwatch_event_rule" "nightly_trigger" {
  name                = "nightly-resource-sweep-trigger"
  description         = "Trigger nightly resource sweep Lambda at 22:00 UTC"
  schedule_expression = var.schedule_expression

  tags = {
    Name        = "nightly-resource-sweep-trigger"
    Purpose     = "Schedule nightly resource sweep"
    Environment = "shared"
  }
}

resource "aws_cloudwatch_event_target" "lambda_target" {
  rule      = aws_cloudwatch_event_rule.nightly_trigger.name
  target_id = "NightlySweepLambda"
  arn       = aws_lambda_function.nightly_sweep.arn
}

resource "aws_lambda_permission" "allow_eventbridge" {
  statement_id  = "AllowExecutionFromEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.nightly_sweep.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.nightly_trigger.arn
}

resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  alarm_name          = "nightly-sweep-lambda-errors"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "Errors"
  namespace           = "AWS/Lambda"
  period              = 300
  statistic           = "Sum"
  threshold           = 0
  alarm_description   = "Alert when nightly sweep Lambda encounters errors"
  treat_missing_data  = "notBreaching"

  dimensions = {
    FunctionName = aws_lambda_function.nightly_sweep.function_name
  }

  alarm_actions = var.alarm_sns_topic_arn != "" ? [var.alarm_sns_topic_arn] : []

  tags = {
    Name        = "nightly-sweep-lambda-errors"
    Purpose     = "Monitor nightly sweep Lambda execution failures"
    Environment = "shared"
  }
}
