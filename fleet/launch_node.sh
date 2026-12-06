#!/bin/bash
# Launch one ARACHNE fleet node + start its lane via SSM.
# Usage: launch_node.sh <name> <lane> [args...]
#   lane = mega | workshop | gamebanana | sketchfab | modelsresource
set -euo pipefail
NAME="$1"; LANE="$2"; shift 2
PROFILE=ai; REGION=us-east-2; AMI=ami-0a4a53369c20b0ccf
S3BASE="s3://speridlabs-raw-datasets/vorago/arachne"
HERE="$(cd "$(dirname "$0")" && pwd)"

case "$LANE" in
  mega)
    CMD="nohup bash fleet/mega_lane.sh mega/$1 $2 > /tmp/lane.log 2>&1 &";;
  workshop)
    CMD="nohup bash fleet/workshop_lane.sh $1 workshop/$1 ${3:-2000} > /tmp/lane.log 2>&1 &";;
  gamebanana)
    CMD="nohup bash fleet/gamebanana_lane.sh ${1:-3000} > /tmp/lane.log 2>&1 &";;
  cadnav)
    CMD="nohup bash fleet/cadnav_lane.sh ${1:-1} ${2:-55207} > /tmp/lane.log 2>&1 &";;
  archive3d)
    CMD="nohup bash fleet/archive3d_lane.sh ${1:-1} ${2:-30000} > /tmp/lane.log 2>&1 &";;
  blenderkit)
    CMD="nohup bash fleet/blenderkit_lane.sh > /tmp/lane.log 2>&1 &";;
  opengameart)
    CMD="nohup bash fleet/opengameart_lane.sh > /tmp/lane.log 2>&1 &";;
  fab)
    CMD="nohup bash fleet/fab_lane.sh > /tmp/lane.log 2>&1 &";;
  *) echo "unknown lane $LANE"; exit 1;;
esac

ID=$(aws ec2 run-instances --profile $PROFILE --region $REGION \
  --image-id $AMI --instance-type c7i.xlarge \
  --instance-market-options '{"MarketType":"spot","SpotOptions":{"SpotInstanceType":"one-time","MaxPrice":"0.35"}}' \
  --key-name arachne-fleet \
  --iam-instance-profile Name=ai-engineer-training \
  --block-device-mappings '[{"DeviceName":"/dev/sda1","Ebs":{"VolumeSize":200,"VolumeType":"gp3","DeleteOnTermination":true}}]' \
  --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=$NAME},{Key=project,Value=eidos},{Key=owner,Value=walter@speridlabs.com},{Key=arachne-lane,Value=$LANE}]" "ResourceType=volume,Tags=[{Key=Name,Value=$NAME},{Key=project,Value=eidos},{Key=owner,Value=walter@speridlabs.com}]" \
  --user-data "file://$HERE/user_data.sh" \
  --count 1 --query 'Instances[0].InstanceId' --output text)

echo "launched $NAME ($LANE): $ID"
echo "waiting for SSM..."
for i in $(seq 1 30); do
  sleep 20
  ST=$(aws ssm describe-instance-information --profile $PROFILE --region $REGION \
    --query "InstanceInformationList[?InstanceId=='$ID'].PingStatus" --output text 2>/dev/null || true)
  [ "$ST" = "Online" ] && break
done
[ "$ST" = "Online" ] || { echo "SSM never came online"; exit 1; }

aws ssm send-command --profile $PROFILE --region $REGION \
  --document-name AWS-RunShellScript --instance-ids "$ID" \
  --comment "start $LANE lane" \
  --parameters "commands=[\"cd /opt/arachne/arachne-pilot && git pull -q origin main || true\", \"$CMD\", \"sleep 5; tail -3 /tmp/lane.log\"]" \
  --query 'Command.CommandId' --output text
echo "$NAME lane $LANE started on $ID"
