moved {
  from = aws_ce_cost_category.course_cost_category
  to   = aws_ce_cost_category.team_cost_category
}

resource "aws_ce_cost_category" "team_cost_category" {
  name         = var.cost_category_name
  rule_version = "CostCategoryExpression.v1"

  # Rule for each account in the team
  dynamic "rule" {
    for_each = var.accounts
    content {
      # Replace dots with underscores to comply with AWS Cost Category naming constraints
      value = replace(rule.value.name, ".", "_")
      rule {
        dimension {
          key           = "LINKED_ACCOUNT"
          values        = [rule.value.id]
          match_options = ["EQUALS"]
        }
      }
    }
  }

  # Default rule for any other accounts (optional)
  default_value = "Other"

  tags = var.tags
}
