---
label: Operations
icon: pulse
order: 50
---

# Operations

## Logs

The control plane logs to Application Insights. In the Azure portal, open the
Application Insights resource, then **Logs**:

```kusto
traces
| where timestamp > ago(1h)
| where cloud_RoleName has "control"
| project timestamp, severityLevel, message
| order by timestamp desc
```

Some messages to search for:

| Message | Meaning |
| --- | --- |
| `Launched` | A VM was created. The message has its size and zone. |
| `Could not launch` | No VM was created. The exception has the reason. |
| `Could not create` | One size or zone didn't work. The next one is tried. |
| `jobs have to wait` | `maximum_count` is reached. |
| `Giving up on job` | The job waited longer than `job_retention_seconds`. |

Logs from inside a VM are in its boot diagnostics (**Serial console log**) and in
`/var/log/ghr-bootstrap.log`. Both disappear with the VM.

## Keep a VM for debugging

Add the tag `ghr:bypass-removal` with the value `true` to a VM, and the control
plane leaves it alone:

```sh
id=$(az vm show --resource-group ghr-runners --name <vm> --query id --output tsv)
az tag update --resource-id "$id" --operation Merge --tags ghr:bypass-removal=true
```

The VM still powers off when its job is done or its setup fails. Start it again to
look at it. Inbound traffic is blocked, so SSH doesn't work. Run commands through
Azure instead:

```sh
az vm start --resource-group ghr-runners --name <vm>
az vm run-command invoke --resource-group ghr-runners --name <vm> \
  --command-id RunShellScript --scripts "tail -n 50 /var/log/ghr-bootstrap.log"
```

Delete the VM yourself when you are done.

## Troubleshooting

### The delivery fails

See **Advanced**, **Recent deliveries** in the GitHub App's settings.

| Response | What to do |
| --- | --- |
| 401 Invalid signature | The webhook secret differs. After changing it in Terraform, increase `secrets_version`. |
| 400 Malformed payload | Set the webhook's content type to `application/json`. |
| 403 Repository is not allowed | Add the repository to `repository_allow_list`. |
| 202 No runner configuration matches | The job asks for a label that no configuration has. Compare with the `runner_labels` output. |
| Timed out | The webhook was starting. Redeliver it. If it happens often, set `webhook_always_ready_instances = 1`. |

If there is no delivery at all, check that the App is subscribed to the
**Workflow job** event and installed on the repository.

### The delivery works, but no VM appears

Look for `Could not launch` in the logs.

- `OperationNotAllowed` or `QuotaExceeded`: request more cores for the VM family
  or for Spot in this region.
- `SkuNotAvailable` or `AllocationFailed`: add more VM sizes or zones, or another
  region.
- An error from GitHub: check the App's permissions. After a change, the
  installation has to accept them.

### The VM runs, but the job doesn't start

Open the VM's boot diagnostics. Most often the VM has no outbound internet access.
Use `public_ip` or a [NAT gateway](guides/networking.md).

### Messages in the dead-letter queue

The function crashed several times on the same message. The exceptions are in
Application Insights.

## Costs

While no jobs run, you pay for:

- Service Bus Standard, about 10 USD a month
- a NAT gateway, if you use one
- small amounts for storage, logs and the functions
- pool runners and always-ready instances, if you use them

While jobs run, you also pay for each VM, its disk and its public IP. To spend
less, use Spot VMs, an [ephemeral OS disk](guides/virtual-machines.md#disk), and
no pool outside working hours.

## Update

```sh
git pull
python scripts/build_functions.py
terraform init -upgrade
terraform plan
```

Read the plan before you apply it. Running jobs aren't affected by a new version
of the functions.
