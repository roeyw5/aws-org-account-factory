output "ou_id" {
  value = var.create_ou ? module.ou[0].ou_id : var.parent_ou_id
}

output "account_info" {
  value     = module.accounts.accounts_info
  sensitive = true
}
