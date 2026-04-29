import json
import urllib3
import boto3
import os
import re
import time
from datetime import datetime, timedelta
from collections import defaultdict

http = urllib3.PoolManager()
ssm = boto3.client('ssm')
sqs = boto3.client('sqs')
ce = boto3.client('ce', region_name='us-east-1')

def get_top_services(account_id):
    """Get top 3 services by cost for an account for today"""
    try:
        today = datetime.utcnow().strftime('%Y-%m-%d')
        tomorrow = (datetime.utcnow() + timedelta(days=1)).strftime('%Y-%m-%d')

        response = ce.get_cost_and_usage(
            TimePeriod={'Start': today, 'End': tomorrow},
            Granularity='DAILY',
            Filter={'Dimensions': {'Key': 'LINKED_ACCOUNT', 'Values': [account_id]}},
            GroupBy=[{'Type': 'DIMENSION', 'Key': 'SERVICE'}],
            Metrics=['UnblendedCost']
        )

        services = []
        for result in response.get('ResultsByTime', []):
            for group in result.get('Groups', []):
                service_name = group['Keys'][0]
                amount = float(group['Metrics']['UnblendedCost']['Amount'])
                if amount > 0:
                    services.append((service_name, amount))

        services.sort(key=lambda x: x[1], reverse=True)
        return services[:3]

    except Exception as e:
        print(f"Error getting top services for account {account_id}: {str(e)}")
        return []


def get_slack_webhook(workspace_name):
    """Retrieve Slack webhook URL from Parameter Store"""
    parameter_prefix = os.environ.get('PARAMETER_STORE_PREFIX', '/terraform')
    parameter_name = f"{parameter_prefix}/{workspace_name}/slack-webhook"

    try:
        response = ssm.get_parameter(Name=parameter_name, WithDecryption=True)
        return response['Parameter']['Value']
    except Exception as e:
        print(f"Error retrieving webhook for {workspace_name}: {str(e)}")
        return None

def extract_team_name(budget_name):
    """Extract team/OU name from budget name format: {team}-{member}-budget"""
    parts = budget_name.split('-')
    if len(parts) >= 2:
        return parts[0]
    return "Unknown"

def extract_member_name(budget_name):
    """Extract member name from budget name format: {team}-{member}-budget"""
    parts = budget_name.split('-')
    if len(parts) >= 3:
        return '-'.join(parts[1:-1])
    return budget_name

def parse_budget_alert(message):
    """Parse budget alert message and extract key information"""
    try:
        lines = message.split('\n')

        budget_name = "Unknown Budget"
        account_id = "Unknown"
        threshold = 0
        actual_spend = 0
        budget_limit = 0
        alert_threshold_amount = 0

        for line in lines:
            if "Budget Name:" in line:
                budget_name = line.split("Budget Name:")[1].strip()
            elif "AWS Account" in line:
                match = re.search(r'AWS Account\s+(\d+)', line)
                if match:
                    account_id = match.group(1)
            elif "Budgeted Amount:" in line:
                match = re.search(r'\$?([\d,]+\.?\d*)', line)
                if match:
                    budget_limit = float(match.group(1).replace(',', ''))
            elif "ACTUAL Amount:" in line:
                match = re.search(r'\$?([\d,]+\.?\d*)', line)
                if match:
                    actual_spend = float(match.group(1).replace(',', ''))
            elif "Alert Threshold:" in line:
                match = re.search(r'\$?([\d,]+\.?\d*)', line)
                if match:
                    alert_threshold_amount = float(match.group(1).replace(',', ''))

        # Calculate threshold percentage
        if budget_limit > 0 and alert_threshold_amount > 0:
            threshold = (alert_threshold_amount / budget_limit) * 100
        elif budget_limit > 0 and actual_spend > 0:
            threshold = (actual_spend / budget_limit) * 100

        # Extract team and member names
        team_name = extract_team_name(budget_name)
        member_name = extract_member_name(budget_name)

        return {
            'budget_name': budget_name,
            'team_name': team_name,
            'member_name': member_name,
            'account_id': account_id,
            'threshold': threshold,
            'actual_spend': actual_spend,
            'budget_limit': budget_limit
        }
    except Exception as e:
        print(f"Error parsing message: {str(e)}")
        return None

def receive_all_messages(queue_url):
    """Receive all messages from SQS queue"""
    all_messages = []

    while True:
        try:
            response = sqs.receive_message(
                QueueUrl=queue_url,
                MaxNumberOfMessages=10,
                WaitTimeSeconds=0
            )

            messages = response.get('Messages', [])
            if not messages:
                break

            all_messages.extend(messages)
            print(f"Received {len(messages)} messages, total: {len(all_messages)}")

        except Exception as e:
            print(f"Error receiving messages: {str(e)}")
            break

    return all_messages

def delete_messages(queue_url, messages):
    """Delete messages from SQS queue in batches"""
    if not messages:
        return

    # Process in batches of 10 (SQS limit)
    for i in range(0, len(messages), 10):
        batch = messages[i:i+10]
        delete_entries = [
            {
                'Id': msg['MessageId'],
                'ReceiptHandle': msg['ReceiptHandle']
            }
            for msg in batch
        ]

        try:
            sqs.delete_message_batch(
                QueueUrl=queue_url,
                Entries=delete_entries
            )
            print(f"Deleted batch of {len(delete_entries)} messages")
        except Exception as e:
            print(f"Error deleting message batch: {str(e)}")

def format_top_services(top_services):
    """Format top services as a compact string like 'Bedrock $51.33 | Tax $9.61 | EC2 $1.11'"""
    if not top_services:
        return ""
    # Map verbose AWS service names to short readable names
    exact_names = {
        'Amazon Elastic Compute Cloud - Compute': 'EC2',
        'EC2 - Other': 'EC2-Other',
        'Amazon Virtual Private Cloud': 'VPC',
        'Amazon Simple Storage Service': 'S3',
        'Amazon Relational Database Service': 'RDS',
        'Amazon DynamoDB': 'DynamoDB',
        'Amazon CloudWatch': 'CloudWatch',
        'AWS Lambda': 'Lambda',
        'Amazon Simple Notification Service': 'SNS',
        'Amazon Simple Queue Service': 'SQS',
        'AWS Key Management Service': 'KMS',
        'Amazon Route 53': 'Route53',
        'Amazon Elastic Container Service': 'ECS',
        'Amazon Elastic Kubernetes Service': 'EKS',
        'Amazon Bedrock': 'Bedrock',
        'Amazon SageMaker': 'SageMaker',
        'Amazon Elastic Load Balancing': 'ELB',
        'Amazon ElastiCache': 'ElastiCache',
        'Amazon Elastic File System': 'EFS',
        'Amazon CloudFront': 'CloudFront',
        'AWS Secrets Manager': 'SecretsManager',
        'AWS Systems Manager': 'SSM',
        'Amazon Elastic Block Store': 'EBS',
        'Amazon API Gateway': 'API Gateway',
        'AWS Config': 'Config',
        'AWS CloudTrail': 'CloudTrail',
        'Amazon Cognito': 'Cognito',
        'Amazon GuardDuty': 'GuardDuty',
        'Tax': 'Tax',
    }
    parts = []
    for service, amount in top_services:
        name = exact_names.get(service, service)
        if name == service:
            for prefix in ('Amazon ', 'AWS '):
                if name.startswith(prefix):
                    name = name[len(prefix):]
                    break
        if len(name) > 20:
            name = name[:18] + '..'
        parts.append(f"{name} ${amount:.2f}")
    return " | ".join(parts)


def format_summary(alerts):
    """Format consolidated summary for Slack - grouped by team then severity"""
    # Group alerts by team first
    by_team = defaultdict(list)
    for alert in alerts:
        by_team[alert['team_name']].append(alert)

    # Count critical alerts for action required section
    critical_count = sum(1 for alert in alerts if alert['threshold'] >= 500)
    unique_accounts = set(alert['member_name'] for alert in alerts)

    # Build Slack message text (mobile-optimized)
    text_lines = [
        f"📊 Daily Budget Alert Summary",
        f"{datetime.utcnow().strftime('%B %d, %Y')}",
        ""
    ]

    # Action required section (if critical alerts exist)
    if critical_count > 0:
        text_lines.append(f"🎯 Action Required:")
        text_lines.append(f"{critical_count} critical (500%+)")
        text_lines.append("")

    text_lines.append("---")
    text_lines.append("")

    # Process each team
    for team_name in sorted(by_team.keys()):
        team_alerts = by_team[team_name]

        # Group by severity within team
        by_severity = {'critical': [], 'warning': [], 'notice': []}
        for alert in team_alerts:
            if alert['threshold'] >= 500:
                by_severity['critical'].append(alert)
            elif alert['threshold'] >= 300:
                by_severity['warning'].append(alert)
            else:
                by_severity['notice'].append(alert)

        # Team header
        text_lines.append(f"📁 {team_name} ({len(team_alerts)} alerts)")
        text_lines.append("")

        # Critical alerts
        if by_severity['critical']:
            text_lines.append("🔴 Critical (500%)")
            for alert in sorted(by_severity['critical'], key=lambda x: x['actual_spend'], reverse=True):
                text_lines.append(f"  • {alert['member_name']}")
                text_lines.append(f"    ${alert['actual_spend']:.2f} / ${alert['budget_limit']:.2f}")
                top_svc = format_top_services(alert.get('top_services', []))
                if top_svc:
                    text_lines.append(f"    Top: {top_svc}")
            text_lines.append("")

        # Warning alerts
        if by_severity['warning']:
            text_lines.append("🟠 Warning (300%)")
            for alert in sorted(by_severity['warning'], key=lambda x: x['actual_spend'], reverse=True):
                text_lines.append(f"  • {alert['member_name']}")
                text_lines.append(f"    ${alert['actual_spend']:.2f} / ${alert['budget_limit']:.2f}")
                top_svc = format_top_services(alert.get('top_services', []))
                if top_svc:
                    text_lines.append(f"    Top: {top_svc}")
            text_lines.append("")

        # Notice alerts
        if by_severity['notice']:
            text_lines.append("🟢 Notice (100%)")
            for alert in sorted(by_severity['notice'], key=lambda x: x['actual_spend'], reverse=True):
                text_lines.append(f"  • {alert['member_name']}")
                text_lines.append(f"    ${alert['actual_spend']:.2f} / ${alert['budget_limit']:.2f}")
                top_svc = format_top_services(alert.get('top_services', []))
                if top_svc:
                    text_lines.append(f"    Top: {top_svc}")
            text_lines.append("")

        text_lines.append("---")
        text_lines.append("")

    # Footer
    text_lines.append(f"Generated {datetime.utcnow().strftime('%H:%M UTC')}")

    # Build Slack blocks for better formatting
    blocks = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"📊 Daily Budget Summary - {datetime.utcnow().strftime('%B %d, %Y')}"
            }
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Alerts:* {len(alerts)} | *Members:* {len(unique_accounts)}"
            }
        }
    ]

    # Add action required if critical
    if critical_count > 0:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"🎯 *Action Required:* {critical_count} critical alerts (500%+)"
            }
        })

    blocks.append({"type": "divider"})

    # Add each team section
    for team_name in sorted(by_team.keys()):
        team_alerts = by_team[team_name]

        # Group by severity
        by_severity = {'critical': [], 'warning': [], 'notice': []}
        for alert in team_alerts:
            if alert['threshold'] >= 500:
                by_severity['critical'].append(alert)
            elif alert['threshold'] >= 300:
                by_severity['warning'].append(alert)
            else:
                by_severity['notice'].append(alert)

        team_text = f"*📁 {team_name}* ({len(team_alerts)} alerts)\n"

        # Critical
        if by_severity['critical']:
            team_text += f"\n🔴 *Critical (500%)*\n"
            for alert in sorted(by_severity['critical'], key=lambda x: x['actual_spend'], reverse=True):
                team_text += f"• {alert['member_name']}: ${alert['actual_spend']:.2f} / ${alert['budget_limit']:.2f}\n"
                top_svc = format_top_services(alert.get('top_services', []))
                if top_svc:
                    team_text += f"  _Top: {top_svc}_\n"

        # Warning
        if by_severity['warning']:
            team_text += f"\n🟠 *Warning (300%)*\n"
            for alert in sorted(by_severity['warning'], key=lambda x: x['actual_spend'], reverse=True):
                team_text += f"• {alert['member_name']}: ${alert['actual_spend']:.2f} / ${alert['budget_limit']:.2f}\n"
                top_svc = format_top_services(alert.get('top_services', []))
                if top_svc:
                    team_text += f"  _Top: {top_svc}_\n"

        # Notice
        if by_severity['notice']:
            team_text += f"\n🟢 *Notice (100%)*\n"
            for alert in sorted(by_severity['notice'], key=lambda x: x['actual_spend'], reverse=True):
                team_text += f"• {alert['member_name']}: ${alert['actual_spend']:.2f} / ${alert['budget_limit']:.2f}\n"
                top_svc = format_top_services(alert.get('top_services', []))
                if top_svc:
                    team_text += f"  _Top: {top_svc}_\n"

        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": team_text.strip()
            }
        })

        blocks.append({"type": "divider"})

    # Footer
    blocks.append({
        "type": "context",
        "elements": [
            {
                "type": "mrkdwn",
                "text": f"Summary generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}"
            }
        ]
    })

    return {
        "text": f"📊 Daily Budget Summary - {len(alerts)} alerts",
        "blocks": blocks
    }

def send_to_slack(webhook_url, message):
    """Send message to Slack with retry"""
    try:
        encoded_msg = json.dumps(message).encode('utf-8')
        resp = http.request(
            'POST',
            webhook_url,
            body=encoded_msg,
            headers={'Content-Type': 'application/json'}
        )

        if resp.status != 200:
            print(f"Error sending to Slack (attempt 1): {resp.status} - {resp.data}")
            # Retry once after delay
            time.sleep(5)
            resp = http.request(
                'POST',
                webhook_url,
                body=encoded_msg,
                headers={'Content-Type': 'application/json'}
            )

            if resp.status != 200:
                print(f"Error sending to Slack (attempt 2): {resp.status} - {resp.data}")
                return False

        print("Successfully sent summary to Slack")
        return True

    except Exception as e:
        print(f"Exception sending to Slack: {str(e)}")
        return False

def lambda_handler(event, context):
    """Main Lambda handler for daily budget summary"""
    print("Starting daily budget summary generation")

    # Get configuration from environment
    workspace_name = os.environ.get('WORKSPACE_NAME')
    queue_url = os.environ.get('SQS_QUEUE_URL')

    if not workspace_name or not queue_url:
        print("Error: Required environment variables not set")
        return {"statusCode": 500, "body": "Configuration error"}

    # Get Slack webhook URL
    webhook_url = get_slack_webhook(workspace_name)
    if not webhook_url:
        print(f"No webhook found for workspace: {workspace_name}")
        return {"statusCode": 404, "body": "Webhook not configured"}

    # Receive all messages from queue
    print(f"Reading messages from queue: {queue_url}")
    messages = receive_all_messages(queue_url)
    print(f"Total messages received: {len(messages)}")

    # Parse all messages
    alerts = []
    for msg in messages:
        try:
            # Extract SNS message from SQS envelope
            body = json.loads(msg['Body'])
            sns_message = body.get('Message', '')

            # Parse budget alert
            alert = parse_budget_alert(sns_message)
            if alert:
                alerts.append(alert)
            else:
                print(f"Failed to parse message: {msg['MessageId']}")

        except Exception as e:
            print(f"Error processing message {msg.get('MessageId', 'unknown')}: {str(e)}")
            continue

    print(f"Successfully parsed {len(alerts)} alerts")

    # Fetch top services per unique account
    account_ids = set(alert['account_id'] for alert in alerts if alert['account_id'] != 'Unknown')
    top_services_by_account = {}
    for account_id in account_ids:
        top_services_by_account[account_id] = get_top_services(account_id)
    print(f"Fetched top services for {len(top_services_by_account)} accounts")

    for alert in alerts:
        alert['top_services'] = top_services_by_account.get(alert['account_id'], [])

    # Only send summary if there are alerts
    if not alerts:
        print("No alerts to report - skipping Slack notification")
        # Delete any messages that were received (shouldn't happen, but clean up if needed)
        if messages:
            print(f"Deleting {len(messages)} empty/invalid messages from queue")
            delete_messages(queue_url, messages)

        return {
            "statusCode": 200,
            "body": json.dumps({
                "messages_processed": len(messages),
                "alerts_parsed": 0,
                "summary_sent": False,
                "reason": "No alerts to report"
            })
        }

    # Format and send summary
    summary = format_summary(alerts)
    success = send_to_slack(webhook_url, summary)

    if not success:
        print("Failed to send summary to Slack - messages will not be deleted")
        return {"statusCode": 500, "body": "Failed to send to Slack"}

    # Delete processed messages only after successful Slack delivery
    print("Deleting processed messages from queue")
    delete_messages(queue_url, messages)

    print(f"Summary generation complete - processed {len(alerts)} alerts from {len(messages)} messages")
    return {
        "statusCode": 200,
        "body": json.dumps({
            "messages_processed": len(messages),
            "alerts_parsed": len(alerts),
            "summary_sent": True
        })
    }
