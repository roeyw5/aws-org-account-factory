output "budget_ids" {
  description = "The IDs of the created budgets"
  value       = [for budget in aws_budgets_budget.account_budget : budget.id]
}
