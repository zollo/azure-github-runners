---
label: Compared to the AWS module
icon: git-compare
order: 30
---

# Compared to the AWS module

GitHub Runners on Azure is modelled on
[terraform-aws-github-runner](https://github.com/github-aws-runners/terraform-aws-github-runner).
It is a separate project with its own code, and isn't affiliated with it.

## How the parts map

| AWS module | GitHub Runners on Azure |
| --- | --- |
| API Gateway and webhook Lambda | Webhook Function App |
| SQS build queue | Service Bus queue with sessions |
| Scale-up, scale-down and pool Lambdas | Control plane Function App |
| EC2 Fleet and launch template | One VM per runner, tried over all sizes and zones |
| SSM parameters for registration tokens | VM custom data |
| SSM parameters for App secrets | Key Vault |
| Runner binaries in S3 | Downloaded from GitHub, with a checksum |
| Job retry Lambda and queue | The same scale-up message, sent again later |
| `runners` and `multi-runner` modules | One module with a map of `runner_configs` |
| Control plane in TypeScript | Control plane in Python |

## What behaves differently

- Runners are ephemeral by default: one VM, one job. The AWS module reuses runners
  by default.
- Runner VMs have no cloud identity by default.
- Completed jobs trigger the deletion of their VM. The timer is only a safety net.

## What is missing

- Windows runners
- macOS runners, because Azure has no Mac VMs
- several GitHub Apps, to spread the API quota
- choosing a VM size through job labels
- shipping logs from the runner VMs
- a ready-made image build
