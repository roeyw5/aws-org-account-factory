# Architecture

This document explains how the system is structured, the reasoning behind the major decisions, and the trade-offs that shaped the current design.

## Diagrams

The provisioning + daily alert flow:

![Infrastructure provisioning and budget alert flow](docs/provisioning-and-alerts.png)

The nightly resource sweep:

![Nightly resource sweep across member accounts](docs/nightly-sweep.png)

The account-freeze flow is documented as a Mermaid sequence diagram below ([Account freeze on budget breach](#account-freeze-on-budget-breach)).

## System overview

```mermaid
flowchart TB
    subgraph Mgmt["Management Account"]
        TF[Terraform<br/>main/ + shared/]
        SNS[SNS topic<br/>shared-budget-alerts]
        SQS[SQS queue<br/>shared-budget-alerts-queue]
        DLQ[DLQ]
        Summary[Lambda<br/>budget-summary]
        Sweep[Lambda<br/>nightly-sweep]
        Freeze[Lambda<br/>account-freeze]
        EB1[EventBridge<br/>16:00 UTC]
        EB2[EventBridge<br/>22:00 UTC]
    end

    subgraph Org["AWS Organization"]
        OU1[Sandboxes OU]
        OU2[Frozen OU<br/>SCP: Deny-All]
        Accounts[Member accounts<br/>1 per team member]
        Budgets[Per-account budgets<br/>thresholds: 100% / 300% / 500%]
    end

    TF -->|provisions| Org
    Budgets -->|breach| SNS
    SNS --> SQS --> Summary
    SNS -->|>= 300%| Freeze
    SQS -.failures.-> DLQ
    EB1 --> Summary
    EB2 --> Sweep
    Sweep -->|stop EC2 / scale EKS / stop RDS| Accounts
    Freeze -->|move account + stop resources| OU2
    Summary -->|daily Slack post| Slack[Slack channel]
```

## Team provisioning

```mermaid
flowchart LR
    A[tfvars file<br/>team-name.tfvars] --> B[main/ root module]
    B --> C[OU module]
    B --> D[Accounts module]
    B --> E[Budgets module]
    B --> F[CostCategory module]
    C --> G[New OU under parent_ou_id]
    D --> H[N AWS accounts<br/>+ IAM users<br/>+ login profiles<br/>+ credentials.md file]
    D --> I[SCPs attached to each account]
    E --> J[Daily budget per account<br/>+ SNS subscription to shared-budget-alerts]
    F --> K[Cost category for team-level reporting]
```

A single `terraform apply` produces a working team: every member has an account, an IAM user with a generated password, a daily budget that pages, and SCPs that prevent the most expensive failure modes. The local-exec provisioner that creates IAM users runs once per account (gated by a `null_resource` trigger on `account_id`) and writes credentials to a markdown file (gitignored) for distribution.

## Daily Slack summary

```mermaid
sequenceDiagram
    participant B as AWS Budgets
    participant SNS as SNS topic
    participant Q as SQS queue
    participant EB as EventBridge<br/>(16:00 UTC)
    participant L as Summary Lambda
    participant CE as Cost Explorer
    participant SSM as Parameter Store
    participant S as Slack

    Note over B,Q: Throughout the day
    B->>SNS: budget breach (100/300/500%)
    SNS->>Q: enqueue
    Note over EB,L: Once per day
    EB->>L: trigger
    L->>Q: receive_messages (long poll)
    L->>L: parse, group by team<br/>then by severity
    loop per unique account
        L->>CE: GetCostAndUsage<br/>top 3 services
    end
    L->>SSM: GetParameter<br/>(Slack webhook)
    L->>S: post mobile-friendly summary
    L->>Q: delete_messages<br/>(only after successful Slack post)
```

**What the Slack message looks like** (mocked, mobile-friendly format — every line under 50 chars):

```
📊 Daily Budget Summary — 2026-04-27
12 alerts across 4 accounts in 2 teams

⚠️ Action Required
🔴 Team-A · Member-03 · $58.04 (580%)

━━━━━━━━━━━━━━━━━━━━
Team-A
🔴 Critical (500%)
  Member-03  $58.04
    Top: Bedrock $51.33 | Tax $5.60 | EC2 $1.11
🟠 Warning (300%)
  Member-08  $31.20
    Top: EC2 $24.10 | EBS $4.80 | NAT $2.30
🟢 Notice (100%)
  Member-11  $10.45
  Member-14  $10.02

━━━━━━━━━━━━━━━━━━━━
Team-B
🟠 Warning (300%)
  Member-02  $30.71
    Top: RDS $22.40 | EC2 $7.10 | EBS $1.21

— generated 16:00 UTC
```

**Why daily, not immediate.** The original design sent one Slack message per breach. During the first week of a 30-member team, operators got 50–100 alerts per day, most of them duplicates as the same accounts re-crossed thresholds. Switching to a daily 16:00 UTC summary, grouped by team-then-severity with each member's top-3 services from Cost Explorer, made alerts actionable again. The immediate-notification Lambda is preserved (commented out in `modules/SlackNotifier/main.tf`) for rollback in under five minutes.

**Why delete only after Slack succeeds.** SQS `receive_messages` makes messages invisible but doesn't delete them; the Lambda explicitly deletes only after the Slack webhook returns 2xx. If Slack is down, the message redrives. After 3 failed attempts it lands in the DLQ and a CloudWatch alarm fires.

## Nightly resource sweep

```mermaid
flowchart TB
    EB[EventBridge<br/>22:00 UTC] --> L[Sweep Lambda]
    L -->|ListOrganizationalUnitsForParent| Org1[Sandboxes OU]
    Org1 -->|ListAccountsForParent| Teams[All team OUs]
    Teams --> AccLoop{For each ACTIVE account}

    AccLoop -->|sts:AssumeRole<br/>OrganizationAccountAccessRole| Acct[Member account]
    Acct --> EC2[ec2:DescribeInstances<br/>StopInstances]
    Acct --> EKS[eks:ListClusters<br/>UpdateNodegroupConfig<br/>desired/min = 0]
    Acct --> RDS[rds:DescribeDBInstances<br/>StopDBInstance / StopDBCluster]

    L --> Slack[Per-team Slack summary]
```

**Scope.** Sandboxes OU only. New teams under it are auto-discovered (no manual list). Accounts outside this OU are silently skipped.

**Mode toggle.** `SWEEP_MODE=dry-run` logs every intended action without executing. Used during initial rollout and any time the sweep behavior changes. Toggle via env var directly in the Lambda console for emergency rollback without `terraform apply`.

**Reversibility.** Every action is reversible by the member the next morning: start the EC2 instance, scale the node group back up, start the RDS cluster. No data loss.

**What's not swept.** us-east-1 resources (the Lambda runs region-by-region with a list driven by SCP-allowed regions; us-east-1 is omitted because the SCP blocks most non-Bedrock resources there). Accepted for v1.

## Account freeze on budget breach

```mermaid
sequenceDiagram
    participant B as AWS Budgets
    participant SNS as SNS topic
    participant L as Freeze Lambda
    participant Org as Organizations API
    participant Acct as Member account

    B->>SNS: 300% breach
    SNS->>L: subscription delivery
    L->>L: parse threshold percentage
    alt threshold < 300%
        L->>L: log + skip
    else threshold >= 300%
        L->>Org: ListParents(account)
        L->>Org: ListParents(team OU)
        alt parent OU != Sandboxes OU
            L->>L: log + skip<br/>(out of scope)
        else
            L->>Org: MoveAccount<br/>(team OU -> Frozen OU)
            Note over Acct: Deny-All SCP now applies
            L->>Acct: assume role + stop EC2/EKS/RDS
            L->>L: post unfreeze command to Slack
        end
    end
```

**Two-hop OU scope check.** A budget alert arrives with an account ID, not an OU. The Lambda walks `ListParents(account)` → team OU → `ListParents(team OU)` → must equal Sandboxes OU. Without this check, an alert for an out-of-scope account could trigger the freeze.

**TOCTOU race.** A 300% alert and a 500% alert can fire seconds apart. Both arrive at the Lambda. The first wins the `MoveAccount` call; the second fails with `DestinationParentNotFoundException` (the source OU no longer contains the account). The Lambda treats that exception as "already frozen" and exits cleanly.

**Frozen OU SCP.** `Deny-All` is a misnomer — it denies *creation and modification* but allows reads and explicit cleanup operations (delete, terminate, stop). Members can still log in, see their resources, and delete them, but they cannot create or scale anything. This lets the member (or a cleanup script) reduce cost from inside the frozen account.

**Unfreeze procedure.** The Slack post includes the exact unfreeze CLI command (account ID, source OU = Frozen, destination OU = original team OU). Manual on purpose: an operator decides whether the freeze was warranted before reversing it.

## Why `main/` and `shared/` are separate root modules

The original design had everything in `main/`. The shared resources (SNS topic, SQS queue, Lambdas) lived in a `shared-sqs.tf` file inside `main/`, which meant **every team workspace tried to create them**. Creating a new team therefore failed unless you imported the existing shared resources first.

The fix was a refactor: `shared/` became its own root module with its own state, and `main/` now consumes shared resources through variables (`shared_sns_topic_arn`). Each team workspace only owns its own accounts + budgets + cost category. New teams work without manual imports.

This is the kind of mistake worth making once: the refactor was straightforward (move files, `terraform import` the existing AWS resources into the new state), but the symptom (workspace creation failures) was confusing because the error pointed at the resource that already existed, not at the design issue.

## SCP design notes

**Bedrock partial allow.** The Resources-Guardrail SCP allows Bedrock but only specific small models (Nova Lite, Nova 2 Lite, Titan Embed) and blocks expensive operations (`bedrock:CreateModelCustomizationJob`, `bedrock:CreateProvisionedModelThroughput`). This was tuned after a member accidentally fine-tuned a model and burned ~$200 in 20 minutes.

**Region restriction excludes Bedrock.** Bedrock model availability varies by region in ways that make global region restriction painful. Instead of trying to keep an allowlist current, the SCP excludes Bedrock from the region check entirely and relies on the model-level allow rules to control cost.

## Things this design intentionally doesn't do

- **No CI/CD.** Terraform runs are manual. The blast radius of a broken `terraform apply` (200+ accounts) is too high for unattended automation. Plans are reviewed by a human.
- **No remote state.** Local state is fine for a small team and one operator at a time. The S3 backend block exists in `versions.tf` (commented out) for reference if that ever changes.
- **No multi-region sweep.** The sweep Lambda runs in one region and only sweeps resources there. The SCP region restriction makes this safe; once the SCP changes, the sweep needs to follow.
- **No automated unfreeze.** Freezes are reversed by a human running a CLI command. This is intentional friction — if freezes self-resolved, members would treat the budget like a recharging meter.

## What I'd change next

- **Test harness for the Lambdas.** Currently they're integration-tested against a sandbox account. A `moto`-based unit test layer would catch parsing regressions (the Lambda was once shipped with a regex that silently extracted 0% from every alert).
- **Shared Lambda layer for inlined utilities.** Three sections are duplicated across Lambdas — budget-alert parsing, resource sweep, Slack delivery. They were inlined to keep each Lambda's deployment self-contained, but a shared layer would eliminate the drift risk.
- **Per-team Slack channels.** One channel per team instead of a shared one. The summary already groups by team, but separating channels would make it easier to share a channel with each operator without exposing other teams' data.
- **Drift detection.** A weekly Lambda that compares current SCP attachments / budget configurations against Terraform state and posts diffs to Slack, since manual changes happen during incidents and the state drifts.
