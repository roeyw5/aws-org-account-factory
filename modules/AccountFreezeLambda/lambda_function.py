import json
import re
import urllib3
import boto3
import os
import time
from datetime import datetime, timezone

http = urllib3.PoolManager()
ssm = boto3.client('ssm')
org = boto3.client('organizations')
sts = boto3.client('sts')

SWEEP_REGION = os.environ.get('SWEEP_REGION', 'us-east-1')


# Three sections of this file (budget-alert parsing, resource sweep, Slack
# delivery) duplicate logic that also lives in BudgetSummaryLambda and
# NightlySweepLambda. The duplication is deliberate: each Lambda is packaged
# as a self-contained zip without a shared layer, so utilities are inlined
# rather than imported. Extracting a Lambda layer for shared code is on the
# follow-up list — see ARCHITECTURE.md "What I'd change next".


# ---------------------------------------------------------------------------
# Budget alert parsing
# ---------------------------------------------------------------------------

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

        if budget_limit > 0 and alert_threshold_amount > 0:
            threshold = (alert_threshold_amount / budget_limit) * 100
        elif budget_limit > 0 and actual_spend > 0:
            threshold = (actual_spend / budget_limit) * 100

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


# ---------------------------------------------------------------------------
# SNS message handling
# ---------------------------------------------------------------------------

def parse_sns_message(record):
    """Extract plain-text budget alert from an SNS event record."""
    return record['Sns']['Message']


# ---------------------------------------------------------------------------
# Organizations helpers
# ---------------------------------------------------------------------------

def get_account_parent_ou(account_id):
    """Get the parent OU ID for an account."""
    response = org.list_parents(ChildId=account_id)
    return response['Parents'][0]['Id']


def get_ou_parent(ou_id):
    """Get the parent of an OU (one level up)."""
    response = org.list_parents(ChildId=ou_id)
    return response['Parents'][0]['Id']


def get_ou_name(ou_id):
    """Get the display name for an OU."""
    try:
        response = org.describe_organizational_unit(OrganizationalUnitId=ou_id)
        return response['OrganizationalUnit']['Name']
    except Exception as e:
        print(f"Error getting OU name for {ou_id}: {e}")
        return ou_id


def move_account(account_id, source_ou, dest_ou):
    """Move account between OUs. Handles TOCTOU race (already moved = no-op)."""
    try:
        org.move_account(
            AccountId=account_id,
            SourceParentId=source_ou,
            DestinationParentId=dest_ou
        )
        return True
    except org.exceptions.AccountNotFoundException:
        print(f"Account {account_id} not found (may have been moved already)")
        return False
    except Exception as e:
        error_code = getattr(e, 'response', {}).get('Error', {}).get('Code', '')
        if error_code in ('AccountNotFoundException', 'SourceParentNotFoundException'):
            print(f"Account {account_id} already moved (TOCTOU race): {e}")
            return False
        raise


# ---------------------------------------------------------------------------
# Resource sweep
# ---------------------------------------------------------------------------

def format_runtime(launch_time):
    now = datetime.now(timezone.utc)
    total_seconds = int((now - launch_time).total_seconds())
    if total_seconds < 0:
        return "0h"
    hours = total_seconds // 3600
    if hours < 24:
        return f"{hours}h"
    days = hours // 24
    remaining = hours % 24
    if remaining == 0:
        return f"{days}d"
    return f"{days}d {remaining}h"


def assume_role(account_id):
    response = sts.assume_role(
        RoleArn=f"arn:aws:iam::{account_id}:role/OrganizationAccountAccessRole",
        RoleSessionName="AccountFreeze"
    )
    return response['Credentials']


def create_session(credentials):
    return boto3.Session(
        aws_access_key_id=credentials['AccessKeyId'],
        aws_secret_access_key=credentials['SecretAccessKey'],
        aws_session_token=credentials['SessionToken']
    )


def sweep_ec2(session, mode):
    ec2 = session.client('ec2', region_name=SWEEP_REGION)
    instances = []
    instance_ids = []

    paginator = ec2.get_paginator('describe_instances')
    for page in paginator.paginate(Filters=[{'Name': 'instance-state-name', 'Values': ['running']}]):
        for reservation in page['Reservations']:
            for inst in reservation['Instances']:
                instance_id = inst['InstanceId']
                name = next(
                    (t['Value'] for t in inst.get('Tags', []) if t['Key'] == 'Name'),
                    None
                )
                instances.append({
                    'id': instance_id,
                    'name': name,
                    'type': inst['InstanceType'],
                    'runtime': format_runtime(inst['LaunchTime'])
                })
                instance_ids.append(instance_id)

    if instance_ids and mode == 'enforce':
        ec2.stop_instances(InstanceIds=instance_ids)

    return instances


def sweep_eks(session, mode):
    eks = session.client('eks', region_name=SWEEP_REGION)
    scaled = []

    paginator = eks.get_paginator('list_clusters')
    for page in paginator.paginate():
        for cluster in page['clusters']:
            ng_paginator = eks.get_paginator('list_nodegroups')
            for ng_page in ng_paginator.paginate(clusterName=cluster):
                for nodegroup in ng_page['nodegroups']:
                    try:
                        desc = eks.describe_nodegroup(
                            clusterName=cluster,
                            nodegroupName=nodegroup
                        )
                        scaling = desc['nodegroup']['scalingConfig']

                        if scaling['minSize'] == 0 and scaling['desiredSize'] == 0:
                            continue

                        if mode == 'enforce':
                            eks.update_nodegroup_config(
                                clusterName=cluster,
                                nodegroupName=nodegroup,
                                scalingConfig={
                                    'minSize': 0,
                                    'desiredSize': 0,
                                    'maxSize': scaling['maxSize']
                                }
                            )

                        scaled.append({
                            'cluster': cluster,
                            'nodegroup': nodegroup,
                            'desired': scaling['desiredSize'],
                            'min': scaling['minSize']
                        })
                    except Exception as e:
                        print(f"Error scaling nodegroup {cluster}/{nodegroup}: {e}")

    return scaled


def sweep_rds(session, mode):
    rds = session.client('rds', region_name=SWEEP_REGION)
    stopped = []
    stopped_cluster_ids = set()

    paginator = rds.get_paginator('describe_db_instances')
    for page in paginator.paginate():
        for db in page['DBInstances']:
            cluster_id = db.get('DBClusterIdentifier')

            if cluster_id:
                if cluster_id in stopped_cluster_ids:
                    continue
                if db['DBInstanceStatus'] != 'available':
                    continue
                try:
                    if mode == 'enforce':
                        rds.stop_db_cluster(DBClusterIdentifier=cluster_id)
                    stopped_cluster_ids.add(cluster_id)
                    stopped.append({
                        'id': cluster_id,
                        'class': db['DBInstanceClass'],
                        'engine': db.get('Engine', 'aurora'),
                        'is_cluster': True
                    })
                except Exception as e:
                    print(f"Error stopping cluster {cluster_id}: {e}")
            else:
                if db['DBInstanceStatus'] != 'available':
                    continue
                try:
                    if mode == 'enforce':
                        rds.stop_db_instance(DBInstanceIdentifier=db['DBInstanceIdentifier'])
                    stopped.append({
                        'id': db['DBInstanceIdentifier'],
                        'class': db['DBInstanceClass'],
                        'engine': db.get('Engine', 'unknown'),
                        'is_cluster': False
                    })
                except Exception as e:
                    print(f"Error stopping instance {db['DBInstanceIdentifier']}: {e}")

    return stopped


def sweep_account(session, mode):
    results = {}

    try:
        results['ec2'] = sweep_ec2(session, mode)
    except Exception as e:
        print(f"EC2 sweep error: {e}")
        results['ec2'] = []
        results['ec2_error'] = str(e)

    try:
        results['eks'] = sweep_eks(session, mode)
    except Exception as e:
        print(f"EKS sweep error: {e}")
        results['eks'] = []
        results['eks_error'] = str(e)

    try:
        results['rds'] = sweep_rds(session, mode)
    except Exception as e:
        print(f"RDS sweep error: {e}")
        results['rds'] = []
        results['rds_error'] = str(e)

    return results


# ---------------------------------------------------------------------------
# Slack
# ---------------------------------------------------------------------------

def get_slack_webhook(parameter_name):
    try:
        response = ssm.get_parameter(Name=parameter_name, WithDecryption=True)
        return response['Parameter']['Value']
    except Exception as e:
        print(f"Error retrieving webhook: {e}")
        return None


def send_to_slack(webhook_url, message):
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

        print("Successfully sent freeze alert to Slack")
        return True

    except Exception as e:
        print(f"Exception sending to Slack: {e}")
        return False


def format_freeze_alert(member_name, account_id, threshold, spend, budget,
                        team_ou, team_ou_name, frozen_ou_id, sweep_results,
                        mode):
    """Build Slack blocks message for a freeze alert."""
    now = datetime.now(timezone.utc)
    mode_label = "DRY-RUN" if mode == "dry-run" else "ENFORCE"
    pct = f"{threshold:.0f}%"

    header_text = (
        f"*ACCOUNT FROZEN* [{mode_label}]\n"
        f":bust_in_silhouette: *{member_name}*\n"
        f"Account: `{account_id}`\n"
        f"Spend: ${spend:.2f} / ${budget:.2f} daily budget ({pct})\n"
        f"Team OU: {team_ou_name} (`{team_ou}`)\n"
        f"Moved to: Frozen (`{frozen_ou_id}`)\n"
        "───────────────────────────────"
    )

    blocks = [
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": header_text}
        }
    ]

    if sweep_results:
        ec2 = sweep_results.get('ec2', [])
        eks = sweep_results.get('eks', [])
        rds = sweep_results.get('rds', [])
        errors = []
        for key in ('ec2_error', 'eks_error', 'rds_error'):
            if key in sweep_results:
                errors.append(f"  {key}: {sweep_results[key]}")

        actions_lines = ["*Actions taken:*"]
        actions_lines.append(f"  EC2 stopped: {len(ec2)} instance{'s' if len(ec2) != 1 else ''}")
        actions_lines.append(f"  EKS scaled to 0: {len(eks)} node group{'s' if len(eks) != 1 else ''}")
        actions_lines.append(f"  RDS stopped: {len(rds)}")
        if errors:
            actions_lines.append("*Sweep errors:*")
            actions_lines.extend(errors)

        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": "\n".join(actions_lines)}
        })
    elif mode == "dry-run":
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": "*Actions taken:*\n  None (dry-run mode)"}
        })

    # Unfreeze command -- uses us-east-1 (Organizations API endpoint)
    unfreeze_cmd = (
        f"aws organizations move-account "
        f"--account-id {account_id} "
        f"--source-parent-id {frozen_ou_id} "
        f"--destination-parent-id {team_ou} "
        f"--region us-east-1"
    )
    blocks.append({
        "type": "section",
        "text": {"type": "mrkdwn", "text": f"*To unfreeze:*\n`{unfreeze_cmd}`"}
    })

    blocks.append({
        "type": "context",
        "elements": [{"type": "mrkdwn", "text": f"Generated {now.strftime('%H:%M')} UTC"}]
    })

    return {
        "text": f"ACCOUNT FROZEN - {member_name} [{mode_label}]",
        "blocks": blocks
    }


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------

def lambda_handler(event, context):
    print("Starting account freeze handler")

    mode = os.environ.get('FREEZE_MODE', 'dry-run')
    frozen_ou_id = os.environ['FROZEN_OU_ID']
    parent_ou_id = os.environ['PARENT_OU_ID']
    webhook_param = os.environ.get('SLACK_WEBHOOK_PARAMETER_NAME')

    print(f"Mode: {mode}, Frozen OU: {frozen_ou_id}, Parent OU: {parent_ou_id}")

    webhook_url = get_slack_webhook(webhook_param) if webhook_param else None
    if not webhook_url:
        print("No webhook found - will skip Slack notifications")

    processed = 0
    frozen = 0

    for record in event.get('Records', []):
        try:
            message = parse_sns_message(record)
            alert = parse_budget_alert(message)

            if alert is None:
                print("Failed to parse budget alert, skipping")
                continue

            threshold = alert['threshold']
            account_id = alert['account_id']
            member_name = alert['member_name']

            print(f"Alert: {member_name} ({account_id}) - {threshold:.0f}% of ${alert['budget_limit']:.2f}")

            if account_id == "Unknown":
                print(f"Could not extract account ID from alert: {alert['budget_name']}, skipping")
                continue

            if threshold < 300:
                print(f"Threshold {threshold:.0f}% < 300%, skipping")
                continue

            # Two-hop scope check: account -> team OU -> should be Sandboxes OU
            current_ou = get_account_parent_ou(account_id)

            if current_ou == frozen_ou_id:
                print(f"{member_name} already in Frozen OU, skipping")
                continue

            parent_of_ou = get_ou_parent(current_ou)
            if parent_of_ou != parent_ou_id:
                print(f"{member_name} not under Sandboxes OU (parent: {parent_of_ou}), skipping")
                continue

            team_ou = current_ou
            team_ou_name = get_ou_name(team_ou)
            sweep_results = None

            if mode == 'enforce':
                print(f"ENFORCE: Freezing {member_name} ({account_id})")

                # Sweep BEFORE moving to Frozen OU (SCP would block EKS/RDS API calls)
                try:
                    credentials = assume_role(account_id)
                    session = create_session(credentials)
                    sweep_results = sweep_account(session, mode)
                    ec2_count = len(sweep_results.get('ec2', []))
                    eks_count = len(sweep_results.get('eks', []))
                    rds_count = len(sweep_results.get('rds', []))
                    print(f"Sweep: EC2={ec2_count} EKS={eks_count} RDS={rds_count}")
                except Exception as e:
                    print(f"Sweep failed for {account_id}: {e}")
                    sweep_results = {'ec2': [], 'eks': [], 'rds': [],
                                     'ec2_error': str(e)}

                moved = move_account(account_id, team_ou, frozen_ou_id)
                if moved:
                    print(f"Moved {account_id} from {team_ou} to {frozen_ou_id}")
                    frozen += 1
                else:
                    print(f"Move failed/skipped for {account_id} (likely already moved)")
            else:
                print(f"DRY-RUN: Would freeze {member_name} ({account_id})")

            if webhook_url:
                slack_message = format_freeze_alert(
                    member_name=member_name,
                    account_id=account_id,
                    threshold=threshold,
                    spend=alert['actual_spend'],
                    budget=alert['budget_limit'],
                    team_ou=team_ou,
                    team_ou_name=team_ou_name,
                    frozen_ou_id=frozen_ou_id,
                    sweep_results=sweep_results,
                    mode=mode
                )
                send_to_slack(webhook_url, slack_message)

            processed += 1

        except Exception as e:
            print(f"Error processing record: {e}")

    print(f"Done: {processed} alerts processed, {frozen} accounts frozen")

    return {
        "statusCode": 200,
        "body": json.dumps({
            "mode": mode,
            "processed": processed,
            "frozen": frozen
        })
    }
