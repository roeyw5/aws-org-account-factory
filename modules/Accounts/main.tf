# Required tools for this module:
# 1. AWS CLI installed and configured with management account credentials
# 2. jq installed (for JSON parsing):
#    - Ubuntu/Debian: sudo apt-get install jq
# 3. openssl installed:
#    - Ubuntu/Debian: usually pre-installed
#
# The module will:
# 1. Create AWS accounts for team members
# 2. Create IAM users in each account
# 3. Set up required policies
# 4. Save credentials to a local credentials.csv file

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

# Create the AWS accounts first
resource "aws_organizations_account" "account" {
  for_each                   = { for account in var.account_list : account.name => account }
  name                       = each.value.name
  email                      = each.value.email
  parent_id                  = var.parent_id
  role_name                  = "OrganizationAccountAccessRole"
  iam_user_access_to_billing = var.iam_user_access_to_billing

  # IMPORTANT: This lifecycle rule prevents Terraform from recreating accounts
  # when role_name or iam_user_access_to_billing differ from the state.
  # This is needed because:
  # 1. Manually created accounts might not have these parameters set
  # 2. Accounts created in root org and moved to OUs lack these settings
  # 3. These parameters force replacement if changed, which would delete accounts
  lifecycle {
    ignore_changes = [
      role_name,
      iam_user_access_to_billing
    ]
  }
}

# Wait for account to be ready
resource "time_sleep" "wait_30_seconds" {
  for_each        = aws_organizations_account.account
  create_duration = "30s"
  triggers = {
    account_id = each.value.id
  }
}

# Check for required tools
resource "null_resource" "check_requirements" {
  provisioner "local-exec" {
    command = <<-EOF
      echo "Checking prerequisites..."
      
      # Check AWS CLI
      AWS_PATH=$(which aws)
      if [ -z "$AWS_PATH" ]; then
          echo "ERROR: AWS CLI is not installed. Please install it first."
          exit 1
      else
          echo "✓ AWS CLI found at $AWS_PATH"
      fi

      # Check jq
      JQ_PATH=$(which jq)
      if [ -z "$JQ_PATH" ]; then
          echo "ERROR: jq is not installed. Please install it first:"
          echo "Ubuntu/Debian: sudo apt-get install jq"
          echo "Mac: brew install jq"
          echo "Windows: chocolatey install jq"
          exit 1
      else
          echo "✓ jq found at $JQ_PATH"
      fi

      # Check openssl
      OPENSSL_PATH=$(which openssl)
      if [ -z "$OPENSSL_PATH" ]; then
          echo "ERROR: openssl is not installed. Please install it first:"
          echo "Ubuntu/Debian: usually pre-installed"
          echo "Mac: usually pre-installed"
          echo "Windows: chocolatey install openssl"
          exit 1
      else
          echo "✓ openssl found at $OPENSSL_PATH"
      fi
      
      # Check AWS credentials
      AWS_IDENTITY=$(aws sts get-caller-identity 2>/dev/null)
      if [ $? -ne 0 ]; then
          echo "ERROR: AWS credentials not configured or invalid"
          exit 1
      else
          echo "✓ AWS credentials verified: $(echo $AWS_IDENTITY | jq -r .Arn)"
      fi
      
      echo "All prerequisites met!"
      exit 0
    EOF
  }
}

# Create IAM users using AWS CLI
resource "null_resource" "setup_iam" {
  for_each = aws_organizations_account.account

  depends_on = [
    null_resource.check_requirements,
    time_sleep.wait_30_seconds
  ]
  triggers = {
    account_id = each.value.id
  }

  provisioner "local-exec" {
    command = <<-EOF
      # Create credentials directory if it doesn't exist
      mkdir -p credentials
      
      # Set credentials file name based on OU name
      CREDENTIALS_FILE="credentials/${var.ou_name}-credentials.md"
      
      # Initialize the MD file if it doesn't exist
      if [ ! -f "$CREDENTIALS_FILE" ]; then
          echo "# AWS Account Credentials - ${var.ou_name}

| Account | Account ID | Username | Password |
|---------|------------|----------|----------|" > "$CREDENTIALS_FILE"
      fi
      
      # Assume role in the new account
      CREDENTIALS=$(aws sts assume-role --role-arn "arn:aws:iam::${each.value.id}:role/OrganizationAccountAccessRole" --role-session-name "TerraformIAMSetup" --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' --output text)
      
      # Export temporary credentials
      export AWS_ACCESS_KEY_ID=$(echo $CREDENTIALS | cut -f1 -d' ')
      export AWS_SECRET_ACCESS_KEY=$(echo $CREDENTIALS | cut -f2 -d' ')
      export AWS_SESSION_TOKEN=$(echo $CREDENTIALS | cut -f3 -d' ')
      
      # Create IAM user
      aws iam create-user --user-name "member-${each.value.name}"
      
      # Create login profile with random password that meets AWS requirements
      PASSWORD=$(openssl rand -base64 12)$(echo "!1aA")
      aws iam create-login-profile --user-name "member-${each.value.name}" --password "$PASSWORD" --password-reset-required
      
      # The policy below grants Action: "*" / Resource: "*" — full admin within
      # the member account. This is INTENTIONAL: the actual restrictions live
      # in the SCPs attached at the OU level (instance types, regions, RDS
      # engines, billing access, expensive ML services). SCPs evaluate before
      # IAM and cannot be bypassed by users in the account, so the member-side
      # IAM policy is intentionally permissive — making it more restrictive
      # would just block legitimate learning without adding security.
      # See ../../scps/Sandbox-Resources-Guardrail for the actual guardrails.
      TEAM_POLICY=$(aws iam create-policy --policy-name "TeamPolicy-${each.value.name}" --policy-document '{
        "Version": "2012-10-17",
        "Statement": [
          {
            "Sid": "VisualEditor0",
            "Effect": "Allow",
            "Action": "*",
            "Resource": "*"
          }
        ]
      }')
      
      # Attach policies
      aws iam attach-user-policy --user-name "member-${each.value.name}" --policy-arn "$(echo $TEAM_POLICY | jq -r '.Policy.Arn')"
      
      # Save credentials to MD file
      echo "| ${each.value.name} | ${each.value.id} | member-${each.value.name} | $PASSWORD |" >> "$CREDENTIALS_FILE"

      # Update OrganizationAccountAccessRole trust policy to include trusted accounts
      # (e.g., management account plus any additional admin accounts)
      %{if length(var.trusted_account_arns) > 0~}
      aws iam update-assume-role-policy --role-name OrganizationAccountAccessRole --policy-document '{
        "Version": "2012-10-17",
        "Statement": [
          {
            "Effect": "Allow",
            "Principal": {
              "AWS": ${jsonencode(var.trusted_account_arns)}
            },
            "Action": "sts:AssumeRole"
          }
        ]
      }'
      %{endif~}

      echo "Successfully added credentials to $CREDENTIALS_FILE"
    EOF
  }
}

# SCP attachments
resource "aws_organizations_policy_attachment" "account_scps" {
  for_each = {
    for pair in setproduct(keys(aws_organizations_account.account), var.scp_ids) : "${pair[0]}-${pair[1]}" => {
      account = pair[0]
      scp     = pair[1]
    }
  }

  policy_id = each.value.scp
  target_id = aws_organizations_account.account[each.value.account].id
}
