# Upload web/ to the site bucket and refresh CloudFront. Run after `sam deploy`.
param([string]$Stack = "hisaab", [string]$Region = "ap-south-1")
$ErrorActionPreference = "Stop"
function Get-Output($key) {
  aws cloudformation describe-stacks --stack-name $Stack --region $Region `
    --query "Stacks[0].Outputs[?OutputKey=='$key'].OutputValue" --output text
}
$bucket = Get-Output "WebBucketName"
$dist = Get-Output "DistributionId"
$root = Join-Path $PSScriptRoot "..\web"
aws s3 sync $root "s3://$bucket" --delete --region $Region --cache-control "public,max-age=300"
aws cloudfront create-invalidation --distribution-id $dist --paths "/*" --query "Invalidation.Id" --output text
Write-Host "Live at $(Get-Output 'SiteUrl')"
