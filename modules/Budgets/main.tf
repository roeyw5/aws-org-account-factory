resource "aws_budgets_budget" "account_budget" {
  for_each = { for idx, account in var.accounts : account.name => account }

  name         = "${var.ou_name}-${each.key}-budget"
  budget_type  = "COST"
  limit_amount = var.budget_limit
  limit_unit   = "USD"
  time_unit    = "DAILY"

  cost_filter {
    name = "LinkedAccount"
    values = [
      each.value.id
    ]
  }

  cost_types {
    include_upfront            = true
    include_recurring          = true
    include_other_subscription = true
    include_support            = true
    include_discount           = true
    use_blended                = false
    include_refund             = false
    include_credit             = false
    include_tax                = true
    include_subscription       = true
    use_amortized              = false
  }

  # 100% threshold notification
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = var.slack_notifications_enabled ? [] : var.alert_emails
    subscriber_sns_topic_arns  = var.slack_notifications_enabled ? [var.sns_topic_arn] : []
  }

  # 300% threshold notification
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 300
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = var.slack_notifications_enabled ? [] : var.alert_emails
    subscriber_sns_topic_arns  = var.slack_notifications_enabled ? [var.sns_topic_arn] : []
  }

  # 500% threshold notification
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 500
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = var.slack_notifications_enabled ? [] : var.alert_emails
    subscriber_sns_topic_arns  = var.slack_notifications_enabled ? [var.sns_topic_arn] : []
  }
}
