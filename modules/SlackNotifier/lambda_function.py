import json
import urllib3
import boto3
import os
from datetime import datetime

http = urllib3.PoolManager()
ssm = boto3.client('ssm')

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

def format_budget_alert(message):
    """Parse SNS message and format for Slack"""
    try:
        # AWS Budget alerts come as plain text, not JSON
        # Parse the message to extract relevant information
        lines = message.split('\n')
        
        # Initialize variables
        budget_name = "Unknown Budget"
        account_id = "Unknown"
        threshold = 0
        actual_spend = 0
        budget_limit = 0
        alert_threshold_amount = 0
        
        # Parse the message line by line
        import re
        for line in lines:
            print(f"Processing line: {line}")
            if "Budget Name:" in line:
                budget_name = line.split("Budget Name:")[1].strip()
                print(f"Found budget name: {budget_name}")
            elif "AWS Account" in line:
                # Extract account ID from "AWS Account 123456789012"
                match = re.search(r'AWS Account\s+(\d+)', line)
                if match:
                    account_id = match.group(1)
                    print(f"Found account ID: {account_id}")
            elif "Budgeted Amount:" in line:
                # Extract budget limit from "Budgeted Amount: $10.00"
                match = re.search(r'\$?([\d,]+\.?\d*)', line)
                if match:
                    budget_limit = float(match.group(1).replace(',', ''))
                    print(f"Found budget limit: ${budget_limit}")
            elif "ACTUAL Amount:" in line:
                # Extract actual spend from "ACTUAL Amount: $10.69"
                match = re.search(r'\$?([\d,]+\.?\d*)', line)
                if match:
                    actual_spend = float(match.group(1).replace(',', ''))
                    print(f"Found actual spend: ${actual_spend}")
            elif "Alert Threshold:" in line:
                # Extract threshold amount from "Alert Threshold: > $10.00"
                match = re.search(r'\$?([\d,]+\.?\d*)', line)
                if match:
                    alert_threshold_amount = float(match.group(1).replace(',', ''))
                    print(f"Found alert threshold amount: ${alert_threshold_amount}")
        
        # Calculate threshold percentage based on the threshold amount vs budget limit
        if budget_limit > 0 and alert_threshold_amount > 0:
            threshold = (alert_threshold_amount / budget_limit) * 100
            print(f"Calculated threshold: {threshold}% (${alert_threshold_amount} / ${budget_limit})")
        elif budget_limit > 0 and actual_spend > 0:
            # Fallback: calculate based on actual spend if we couldn't get the threshold
            threshold = (actual_spend / budget_limit) * 100
            print(f"Calculated threshold from actual: {threshold}%")
        
        # Determine emoji based on threshold
        if threshold >= 500:
            emoji = "🔴"
            color = "danger"
        elif threshold >= 300:
            emoji = "🟠"
            color = "warning"
        else:
            emoji = "🟢"
            color = "good"
        
        # Extract account name from budget name (format: ou-accountname-budget)
        parts = budget_name.split('-')
        if len(parts) >= 3:
            member_name = parts[1]
        else:
            member_name = f"Account {account_id}"
        
        # Format the Slack message
        slack_message = {
            "text": f"{emoji} AWS Budget Alert - {member_name}",
            "attachments": [{
                "color": color,
                "fields": [
                    {
                        "title": "Account",
                        "value": member_name,
                        "short": True
                    },
                    {
                        "title": "Threshold Exceeded",
                        "value": f"{int(threshold)}%",
                        "short": True
                    },
                    {
                        "title": "Current Spend",
                        "value": f"${actual_spend:.2f} USD",
                        "short": True
                    },
                    {
                        "title": "Daily Budget",
                        "value": f"${budget_limit:.2f} USD",
                        "short": True
                    }
                ],
                "footer": "AWS Budget Alert",
                "ts": int(datetime.now().timestamp())
            }]
        }
        
        return slack_message
    except Exception as e:
        print(f"Error formatting message: {str(e)}")
        return {
            "text": "⚠️ Budget Alert Parse Error",
            "attachments": [{
                "color": "danger",
                "text": f"Failed to parse budget alert: {str(e)}"
            }]
        }

def lambda_handler(event, context):
    """Main Lambda handler"""
    workspace_name = os.environ.get('WORKSPACE_NAME')
    
    if not workspace_name:
        print("Error: WORKSPACE_NAME environment variable not set")
        return {"statusCode": 500, "body": "Configuration error"}
    
    # Get Slack webhook URL
    webhook_url = get_slack_webhook(workspace_name)
    if not webhook_url:
        print(f"No webhook found for workspace: {workspace_name}")
        return {"statusCode": 404, "body": "Webhook not configured"}
    
    # Process each record in the event
    for record in event.get('Records', []):
        try:
            # Extract SNS message - it's plain text, not JSON
            sns_message = record['Sns']['Message']
            print(f"Processing message: {sns_message}")
            
            # Format message for Slack
            slack_message = format_budget_alert(sns_message)
            
            # Send to Slack
            encoded_msg = json.dumps(slack_message).encode('utf-8')
            resp = http.request(
                'POST',
                webhook_url,
                body=encoded_msg,
                headers={'Content-Type': 'application/json'}
            )
            
            if resp.status != 200:
                print(f"Error sending to Slack: {resp.status} - {resp.data}")
            else:
                print(f"Successfully sent alert for workspace {workspace_name}")
                
        except Exception as e:
            print(f"Error processing record: {str(e)}")
            continue
    
    return {"statusCode": 200, "body": "Processed"}