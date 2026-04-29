output "cost_category_arn" {
  description = "The ARN of the created cost category."
  value       = aws_ce_cost_category.team_cost_category.arn
}
