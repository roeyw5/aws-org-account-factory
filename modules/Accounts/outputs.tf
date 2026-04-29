output "accounts_info" {
  description = "The name, email, and id of the created accounts"
  value = [
    for account in aws_organizations_account.account : {
      name     = account.name
      email    = account.email
      id       = account.id
      username = "member-${account.name}"
      note     = "Check credentials.csv file for the password"
    }
  ]
}
