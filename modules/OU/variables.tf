variable "ou_name" {
  description = "The name of the Organizational Unit"
  type        = string
}
variable "scp_ids" {
  description = "List of SCP ARNs to attach to the OU"
  type        = list(string)
}
variable "parent_id" {
  description = "The parent OU ID where the new OU will be created"
  type        = string
}
