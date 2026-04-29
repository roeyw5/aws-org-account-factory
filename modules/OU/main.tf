data "aws_organizations_organization" "org" {}

data "aws_organizations_organizational_units" "ou" {
  parent_id = data.aws_organizations_organization.org.roots[0].id
}

resource "aws_organizations_organizational_unit" "this" {
  name      = var.ou_name
  parent_id = var.parent_id
}

resource "aws_organizations_policy_attachment" "scp_attachment" {
  count = length(var.scp_ids)

  policy_id = var.scp_ids[count.index]
  target_id = aws_organizations_organizational_unit.this.id
}
