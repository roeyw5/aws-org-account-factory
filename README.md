# AWS Organizations Account Factory with Cost Guardrails

Terraform + Lambda system for running cost-controlled, policy-bounded AWS environments at scale — designed for fleets of ephemeral sandbox accounts where each member of a team gets their own account with full hands-on permissions.

Daily budgets, Service Control Policies, a nightly resource sweep, and a budget-breach freeze keep cost contained and the blast radius small. This is a sanitized extract of a production system that has run multiple teams across hundreds of accounts.

![aws-org-account-factory architecture](docs/provisioning-and-alerts.png)

> **Read the design first:** [ARCHITECTURE.md](ARCHITECTURE.md) explains the system in depth, with diagrams of the alert flow, sweep flow, and freeze flow, plus the trade-offs that shaped the current shape.

## The interesting bits

- **[`modules/AccountFreezeLambda/lambda_function.py`](modules/AccountFreezeLambda/lambda_function.py)** — when an account breaches 300% of its daily budget, this Lambda parses the SNS alert, walks two OU hops to confirm scope (account → team OU → Sandboxes OU), idempotently moves the account to a Frozen OU, then assume-roles in to stop EC2 / scale EKS to zero / stop RDS. Designed so the second of two concurrent breach alerts (300% + 500% firing seconds apart) fails gracefully rather than racing. `dry-run` / `enforce` toggle via env var.
- **[`modules/BudgetSummaryLambda/lambda_function.py`](modules/BudgetSummaryLambda/lambda_function.py)** — drains the day's SQS queue at 16:00 UTC, groups alerts by team-then-severity, queries Cost Explorer for each account's top-3 services, posts a mobile-friendly Slack block. Messages are deleted from SQS only after Slack returns 2xx, so failures redrive to a DLQ instead of being lost.
- **[`scps/Sandbox-Resources-Guardrail`](scps/Sandbox-Resources-Guardrail)** — careful SCP design: instance-family allowlist, expensive ML services denied, Bedrock partially allowed (only Nova Lite, Nova 2 Lite, Titan Embed) so members can experiment without burning thousands on fine-tuning.
- **[`modules/Accounts/main.tf`](modules/Accounts/main.tf)** — `lifecycle.ignore_changes = [role_name, iam_user_access_to_billing]` on `aws_organizations_account` prevents Terraform from recreating (=deleting) member accounts when role parameters drift. Bitter-experience guardrail.

## What's in the repo

| Path | What it is |
|---|---|
| [`main/`](main/) | Team-specific resources (one Terraform workspace per team). [`main/main.tf`](main/main.tf) wires accounts + budgets + cost category. |
| [`main/teams/example-team.tfvars`](main/teams/example-team.tfvars) | Sample team config — placeholder members, fake account IDs, comments throughout. |
| [`shared/`](shared/) | Org-wide infrastructure — single state. SNS topic, SQS queue, three Lambdas, EventBridge schedules, CloudWatch alarms. |
| [`modules/`](modules/) | Eight reusable modules: `OU`, `Accounts`, `Budgets`, `CostCategory`, `BudgetSummaryLambda`, `NightlySweepLambda`, `AccountFreezeLambda`, `SlackNotifier` (dormant, preserved for rollback). |
| [`scps/`](scps/) | Four Service Control Policies: `Sandbox-Resources-Guardrail`, `Sandbox-Approved-Regions-Only`, `Sandbox-Admin-Boundary`, `Deny-All` (attached to the Frozen OU — read + cleanup only). |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | System design, diagrams, trade-offs, things-this-doesn't-do. |

## Running it

`shared/` is bootstrapped once per AWS Organization; `main/` runs once per team.

```bash
# Once per org
cd shared/
cp terraform.tfvars.example terraform.tfvars   # set parent_ou_id, frozen_ou_id
terraform init && terraform apply

# Per team
cd ../main/
terraform workspace new example-team
terraform init
terraform apply -var-file=teams/example-team.tfvars
```

Login credentials are written to `main/credentials/<ou_name>-credentials.md` (gitignored). The Slack channel starts receiving the 16:00 UTC daily summary on the next schedule.

**Mode toggles** — both destructive Lambdas default to `dry-run` so they log without acting. Switch to `enforce` via `var.sweep_mode` / `var.freeze_mode` in `shared/`, or flip the env var in the Lambda console for emergency response.

## Why two root modules

`main/` uses Terraform workspaces (one per team) for state isolation; tearing down a team is `terraform workspace delete`. `shared/` has a single state because the SNS topic, SQS, and Lambdas are referenced by every team — duplicating them per team was the original design and it broke new-team creation. The refactor is described in [ARCHITECTURE.md](ARCHITECTURE.md#why-main-and-shared-are-separate-root-modules).

## What this isn't

- **Not a CI/CD pipeline.** Terraform runs are manual. Blast radius (200+ accounts) is too large for unattended automation.
- **Not multi-region.** The sweep Lambda runs against one region; the SCP region restriction is what makes that safe.
- **Not unit-tested.** Lambdas are integration-tested against a sandbox account; happy to discuss why and what I'd change with more time.
