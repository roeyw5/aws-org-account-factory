import json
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


def get_slack_webhook(parameter_name):
    try:
        response = ssm.get_parameter(Name=parameter_name, WithDecryption=True)
        return response['Parameter']['Value']
    except Exception as e:
        print(f"Error retrieving webhook: {e}")
        return None


def list_child_ous(parent_id):
    ous = []
    paginator = org.get_paginator('list_organizational_units_for_parent')
    for page in paginator.paginate(ParentId=parent_id):
        ous.extend(page['OrganizationalUnits'])
    return ous


def list_accounts(ou_id):
    accounts = []
    paginator = org.get_paginator('list_accounts_for_parent')
    for page in paginator.paginate(ParentId=ou_id):
        for account in page['Accounts']:
            if account['Status'] == 'ACTIVE':
                accounts.append(account)
    return accounts


def assume_role(account_id):
    response = sts.assume_role(
        RoleArn=f"arn:aws:iam::{account_id}:role/OrganizationAccountAccessRole",
        RoleSessionName="NightlySweep"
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


def format_slack_message(all_results, mode):
    now = datetime.now(timezone.utc)
    date_str = now.strftime('%B %d, %Y')
    mode_label = "DRY-RUN" if mode == "dry-run" else "ENFORCE"

    total_accounts = len(all_results)
    totals = {'ec2': 0, 'eks': 0, 'rds': 0}
    teams = {}
    errors = []

    for account_name, data in all_results.items():
        team = data.get('team', 'Unknown')
        if 'error' in data:
            errors.append(f"{account_name} ({team}): {data['error']}")
            continue

        ec2 = data.get('ec2', [])
        eks = data.get('eks', [])
        rds = data.get('rds', [])
        totals['ec2'] += len(ec2)
        totals['eks'] += len(eks)
        totals['rds'] += len(rds)

        if team not in teams:
            teams[team] = []

        if ec2 or eks or rds:
            teams[team].append({
                'name': account_name,
                'ec2': ec2,
                'eks': eks,
                'rds': rds
            })

    team_names = ', '.join(sorted(teams.keys()))
    summary_parts = []
    if totals['ec2']:
        summary_parts.append(f"{totals['ec2']} EC2")
    if totals['eks']:
        summary_parts.append(f"{totals['eks']} EKS")
    if totals['rds']:
        summary_parts.append(f"{totals['rds']} RDS")
    resource_summary = ' | '.join(summary_parts) if summary_parts else "no resources to sweep"

    header_text = (
        f"*Nightly Sweep - {date_str}* [{mode_label}]\n"
        f"{total_accounts} accounts | {len(teams)} {'team' if len(teams) == 1 else 'teams'}\n"
        f"{resource_summary}\n"
        "───────────────────────────────"
    )

    blocks = [
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": header_text}
        }
    ]

    for team_name in sorted(teams.keys()):
        accounts = teams[team_name]

        if not accounts:
            continue

        lines = [f"\n*{team_name}*"]
        for acct in sorted(accounts, key=lambda a: a['name']):
            lines.append(f"  :bust_in_silhouette: *{acct['name']}*")

            for inst in acct['ec2']:
                name = inst['name'] or 'unnamed'
                lines.append(
                    f"    EC2 {inst['type']}: {name} "
                    f"(`{inst['id']}`) running {inst['runtime']}"
                )

            for ng in acct['eks']:
                lines.append(
                    f"    EKS: {ng['cluster']}/{ng['nodegroup']} "
                    f"(desired: {ng['desired']} -> 0)"
                )

            for db in acct['rds']:
                kind = "Aurora" if db['is_cluster'] else "RDS"
                lines.append(
                    f"    {kind} {db['class']}: {db['id']} ({db['engine']})"
                )

        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": "\n".join(lines)}
        })

    if errors:
        blocks.append({"type": "divider"})
        error_text = "*Errors:*\n" + "\n".join(f"  {e}" for e in errors)
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": error_text}
        })

    blocks.append({
        "type": "context",
        "elements": [{"type": "mrkdwn", "text": f"Generated {now.strftime('%H:%M')} UTC"}]
    })

    return {
        "text": f"Nightly Sweep - {total_accounts} accounts [{mode_label}]",
        "blocks": blocks
    }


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

        print("Successfully sent sweep summary to Slack")
        return True

    except Exception as e:
        print(f"Exception sending to Slack: {e}")
        return False


def lambda_handler(event, context):
    print("Starting nightly resource sweep")

    mode = os.environ.get('SWEEP_MODE', 'dry-run')
    parent_ou_id = os.environ.get('PARENT_OU_ID')
    webhook_param = os.environ.get('SLACK_WEBHOOK_PARAMETER_NAME')

    if not parent_ou_id or not webhook_param:
        print("Error: Required environment variables not set")
        return {"statusCode": 500, "body": "Configuration error"}

    print(f"Mode: {mode}, Parent OU: {parent_ou_id}")

    webhook_url = get_slack_webhook(webhook_param)
    if not webhook_url:
        print("No webhook found - continuing sweep but will skip Slack notification")

    team_ous = list_child_ous(parent_ou_id)
    print(f"Found {len(team_ous)} team OUs: {[ou['Name'] for ou in team_ous]}")

    all_results = {}

    for ou in team_ous:
        accounts = list_accounts(ou['Id'])
        print(f"{ou['Name']}: {len(accounts)} active accounts")

        for account in accounts:
            account_name = account['Name']
            account_id = account['Id']

            try:
                credentials = assume_role(account_id)
                session = create_session(credentials)
                result = sweep_account(session, mode)
                result['team'] = ou['Name']
                all_results[account_name] = result

                ec2_count = len(result.get('ec2', []))
                eks_count = len(result.get('eks', []))
                rds_count = len(result.get('rds', []))
                print(f"  {account_name}: EC2={ec2_count} EKS={eks_count} RDS={rds_count}")

            except Exception as e:
                print(f"  {account_name}: ERROR - {e}")
                all_results[account_name] = {
                    'team': ou['Name'],
                    'error': str(e)
                }

    print(f"Sweep complete: {len(all_results)} accounts processed")

    if webhook_url:
        message = format_slack_message(all_results, mode)
        send_to_slack(webhook_url, message)

    return {
        "statusCode": 200,
        "body": json.dumps({
            "mode": mode,
            "accounts_processed": len(all_results),
            "errors": sum(1 for r in all_results.values() if 'error' in r)
        })
    }
