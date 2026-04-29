variable "cost_category_name" {
  description = "The name for the cost category."
  type        = string
}

variable "accounts" {
  description = "A list of account objects to include in the cost category."
  type = list(object({
    name = string
    id   = string
  }))
}

variable "tags" {
  description = "Tags to apply to the cost category resource."
  type        = map(string)
  default     = {}
}
