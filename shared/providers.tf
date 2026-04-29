provider "aws" {
  region = var.region

  default_tags {
    tags = {
      ManagedBy   = "terraform"
      Environment = "shared"
      Purpose     = "Budget alert infrastructure"
    }
  }
}
