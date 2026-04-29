locals {
  region              = var.region
  tags                = var.tags
  effective_parent_id = var.create_ou ? module.ou[0].ou_id : var.parent_ou_id
}

module "ou" {
  source = "../modules/OU"
  count  = var.create_ou ? 1 : 0

  ou_name   = var.ou_name
  parent_id = var.parent_ou_id
  scp_ids   = var.scp_ids
}

module "accounts" {
  source                     = "../modules/Accounts"
  account_list               = var.account_list
  parent_id                  = local.effective_parent_id
  iam_user_access_to_billing = var.iam_user_access_to_billing
  scp_ids                    = var.scp_ids
  ou_name                    = var.ou_name
  trusted_account_arns       = var.trusted_account_arns
}

# When slack_notifications_enabled = true, shared_sns_topic_arn must be set
# (provisioned by the shared/ root module). The per-team Slack notifier is
# preserved in modules/SlackNotifier/ for rollback but not instantiated here.
check "slack_requires_shared_sns_topic" {
  assert {
    condition     = !var.slack_notifications_enabled || var.shared_sns_topic_arn != ""
    error_message = "slack_notifications_enabled = true requires shared_sns_topic_arn to be set (output of the shared/ root module)."
  }
}

module "budget" {
  source       = "../modules/Budgets"
  accounts     = module.accounts.accounts_info
  budget_limit = var.budget_limit
  alert_emails = var.alert_emails
  ou_name      = var.ou_name

  slack_notifications_enabled = var.slack_notifications_enabled
  sns_topic_arn               = var.slack_notifications_enabled ? var.shared_sns_topic_arn : ""
}

module "cost_category" {
  source             = "../modules/CostCategory"
  cost_category_name = var.cost_category_name
  accounts           = module.accounts.accounts_info
  tags               = var.tags
}
