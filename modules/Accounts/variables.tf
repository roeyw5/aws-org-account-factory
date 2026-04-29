variable "account_list" {
  description = "List of account details"
  type = list(object({
    name  = string
    email = string
  }))
}

variable "parent_id" {
  description = "The parent ID of the Organizational Unit"
  type        = string
}

variable "iam_user_access_to_billing" {
  description = "Whether to give access to billing or not (ALLOW/DENY)"
  type        = string
}

variable "scp_ids" {
  description = "List of SCP IDs to attach to the accounts"
  type        = list(string)
  default     = []
}

variable "ou_name" {
  description = "Name of the OU for credentials file naming"
  type        = string
}

variable "trusted_account_arns" {
  description = "List of IAM root ARNs allowed to assume OrganizationAccountAccessRole in each new account. Typically the management account, plus any additional admin accounts."
  type        = list(string)
  default     = []
}
