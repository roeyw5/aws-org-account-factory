# SlackNotifier Module — DORMANT

This module is **not active**. All Terraform resources in [`main.tf`](main.tf) are commented out, and the root modules do not instantiate it. It's preserved in the repo as a rollback path, not as a deployable component.

## Why it's dormant

The module originally sent immediate Slack notifications for every budget breach via SNS → Lambda → webhook. During team kickoff weeks this generated 50–100 alerts per day, most of them re-firings of the same account crossing the same threshold — operators started ignoring the channel.

It was replaced by the daily summary Lambda, which drains the day's SQS queue once at 16:00 UTC and posts a single grouped message. See [`ARCHITECTURE.md`](../../ARCHITECTURE.md) for the full reasoning under "Why daily, not immediate."

## What this module would do if re-enabled

- Subscribes a Lambda function to the shared SNS topic.
- Parses each AWS Budget alert (extracts account ID, threshold percentage, current spend).
- Reads a Slack webhook URL from SSM Parameter Store.
- Posts a formatted message to the configured channel with severity emoji (🟢 100% / 🟠 300% / 🔴 500%).

The Python source ([`lambda_function.py`](lambda_function.py)) is intact. The Terraform plumbing is commented out.

## How to re-enable (rollback procedure)

If the daily summary needs to be replaced or supplemented with immediate alerts:

1. Uncomment all resources in [`main.tf`](main.tf).
2. In the consuming root module, instantiate the module and pass the shared SNS topic ARN.
3. Ensure the Slack webhook is set in Parameter Store at the path the Lambda reads.
4. `terraform apply`.

Note: re-enabling produces duplicate notifications (immediate + daily summary) unless the daily summary Lambda is also disabled.

## Why it's kept in the repo at all

Two reasons. First, the parsing logic for AWS Budget alerts is non-obvious — getting threshold extraction right took several iterations — and re-deriving it from scratch isn't worth the time if a rollback is ever needed. Second, the module is the documented escape hatch from the daily-summary design; deleting it would mean the rollback story lives only in the commit history.
