# Shared Budget Alert Infrastructure
# This configuration manages resources shared across all team workspaces:
# - SNS topic for budget alerts
# - SQS queue for alert accumulation
# - Lambda function for daily summary generation
# - EventBridge rule for scheduled execution

data "aws_caller_identity" "current" {}
data "aws_organizations_organization" "current" {}

# SNS Topic for budget alerts from all teams
resource "aws_sns_topic" "budget_alerts" {
  name = "shared-budget-alerts"

  tags = {
    Name    = "shared-budget-alerts"
    Purpose = "Receive budget alerts from all sandbox account budgets"
  }
}

# SNS Topic Policy allowing budget alerts from sandbox accounts
# Includes default owner policy, budgets service, and org-wide publish access
resource "aws_sns_topic_policy" "budget_alerts" {
  arn = aws_sns_topic.budget_alerts.arn

  policy = jsonencode({
    Version = "2008-10-17"
    Id      = "__default_policy_ID"
    Statement = [
      {
        Sid    = "__default_statement_ID"
        Effect = "Allow"
        Principal = {
          AWS = "*"
        }
        Action = [
          "SNS:GetTopicAttributes",
          "SNS:SetTopicAttributes",
          "SNS:AddPermission",
          "SNS:RemovePermission",
          "SNS:DeleteTopic",
          "SNS:Subscribe",
          "SNS:ListSubscriptionsByTopic",
          "SNS:Publish"
        ]
        Resource = aws_sns_topic.budget_alerts.arn
        Condition = {
          StringEquals = {
            "AWS:SourceOwner" = data.aws_caller_identity.current.account_id
          }
        }
      },
      {
        Sid    = "AllowBudgetsPublish"
        Effect = "Allow"
        Principal = {
          Service = "budgets.amazonaws.com"
        }
        Action   = "SNS:Publish"
        Resource = aws_sns_topic.budget_alerts.arn
      },
      {
        Sid    = "AllowSandboxAccountsPublish"
        Effect = "Allow"
        Principal = {
          AWS = "*"
        }
        Action   = "SNS:Publish"
        Resource = aws_sns_topic.budget_alerts.arn
        Condition = {
          StringEquals = {
            "aws:PrincipalOrgID" = data.aws_organizations_organization.current.id
          }
        }
      }
    ]
  })
}

# Dead Letter Queue for failed message processing
resource "aws_sqs_queue" "budget_alerts_dlq" {
  name                      = "shared-budget-alerts-dlq"
  message_retention_seconds = 1209600 # 14 days

  tags = {
    Name    = "shared-budget-alerts-dlq"
    Purpose = "Dead letter queue for failed budget alert processing"
  }
}

# Main SQS Queue for budget alerts
resource "aws_sqs_queue" "budget_alerts" {
  name                       = "shared-budget-alerts-queue"
  message_retention_seconds  = 1209600 # 14 days
  visibility_timeout_seconds = 300     # 5 minutes

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.budget_alerts_dlq.arn
    maxReceiveCount     = 3
  })

  tags = {
    Name    = "shared-budget-alerts-queue"
    Purpose = "Queue for accumulating budget alerts for daily summary"
  }
}

# IAM policy allowing SNS to send messages to the queue
resource "aws_sqs_queue_policy" "budget_alerts_policy" {
  queue_url = aws_sqs_queue.budget_alerts.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "AllowSNSPublish"
        Effect = "Allow"
        Principal = {
          Service = "sns.amazonaws.com"
        }
        Action   = "sqs:SendMessage"
        Resource = aws_sqs_queue.budget_alerts.arn
        Condition = {
          ArnEquals = {
            "aws:SourceArn" = aws_sns_topic.budget_alerts.arn
          }
        }
      }
    ]
  })
}

# SNS subscription to send budget alerts to SQS
resource "aws_sns_topic_subscription" "budget_alerts_to_sqs" {
  topic_arn = aws_sns_topic.budget_alerts.arn
  protocol  = "sqs"
  endpoint  = aws_sqs_queue.budget_alerts.arn

  # Raw message delivery is disabled to preserve SNS envelope with metadata
  raw_message_delivery = false
}

# CloudWatch Alarm for DLQ messages (indicates processing failures)
resource "aws_cloudwatch_metric_alarm" "dlq_messages" {
  alarm_name          = "shared-budget-alerts-dlq-messages"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "ApproximateNumberOfMessagesVisible"
  namespace           = "AWS/SQS"
  period              = 300 # 5 minutes
  statistic           = "Average"
  threshold           = 0
  alarm_description   = "Alert when messages appear in budget alerts DLQ"
  treat_missing_data  = "notBreaching"

  dimensions = {
    QueueName = aws_sqs_queue.budget_alerts_dlq.name
  }

  tags = {
    Name    = "shared-budget-alerts-dlq-alarm"
    Purpose = "Monitor for failed budget alert processing"
  }
}

# Budget Summary Lambda - generates daily consolidated summary
module "budget_summary_lambda" {
  source = "../modules/BudgetSummaryLambda"

  region                 = var.region
  sqs_queue_arn          = aws_sqs_queue.budget_alerts.arn
  sqs_queue_url          = aws_sqs_queue.budget_alerts.url
  parameter_store_prefix = "/terraform"
  workspace_name         = "shared"
  alarm_sns_topic_arn    = ""
}

# Nightly Resource Sweep - stops EC2/RDS, scales EKS to 0 across sandbox accounts
module "nightly_sweep" {
  source = "../modules/NightlySweepLambda"

  region       = var.region
  parent_ou_id = var.parent_ou_id
  sweep_mode   = var.sweep_mode
}

# Account Freeze - moves over-budget accounts to Frozen OU and stops resources
module "account_freeze" {
  source = "../modules/AccountFreezeLambda"

  region        = var.region
  frozen_ou_id  = var.frozen_ou_id
  parent_ou_id  = var.parent_ou_id
  sns_topic_arn = aws_sns_topic.budget_alerts.arn
  freeze_mode   = var.freeze_mode
}
