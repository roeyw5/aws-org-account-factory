provider "aws" {
  region = local.region

  default_tags {
    tags = local.tags
  }
}

provider "aws" {
  alias  = "member"
  region = local.region

  default_tags {
    tags = local.tags
  }
}
