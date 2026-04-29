variable "region" {
  description = "AWS region for shared resources (e.g. us-east-1)"
  type        = string
}

variable "parent_ou_id" {
  description = "OU ID containing the sandbox accounts (e.g., the Sandboxes OU). Used by the nightly sweep and account-freeze Lambdas to enumerate target accounts."
  type        = string
}

variable "frozen_ou_id" {
  description = "OU ID where over-budget accounts are moved by the freeze Lambda. Should have a restrictive SCP (e.g., Deny-All) attached."
  type        = string
}

variable "sweep_mode" {
  description = "Nightly sweep mode: 'enforce' actually stops resources; 'dry-run' logs only."
  type        = string
  default     = "dry-run"
}

variable "freeze_mode" {
  description = "Account freeze mode: 'enforce' moves account to Frozen OU and stops resources; 'dry-run' logs only."
  type        = string
  default     = "dry-run"
}
