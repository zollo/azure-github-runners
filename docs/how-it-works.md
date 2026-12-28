---
label: How it works
icon: workflow
order: 80
---

# How it works

Two Function Apps form the control plane. One receives webhooks from GitHub, the
other creates and deletes VMs. Service Bus queues connect them.

```mermaid
flowchart TB
    GH[GitHub App] -->|workflow_job| WH[Webhook<br>Function App]
    WH -->|queued| SU[(scale-up queue)]
    WH -->|completed| TQ[(terminate queue)]
    SU --> CP[Control plane<br>Function App]
    TQ --> CP
    T([Timers]) -->|scale down, pools| CP
    CP -->|register runner| API[GitHub API]
    CP -->|create, delete| VM[Runner VMs]
    VM -->|take one job| API
```

## From queued to done

1. **GitHub reports a queued job.** The webhook checks the signature and the
   repository, finds the [runner configuration](guides/labels.md) that fits the
   job's labels, and queues the job.
2. **The control plane checks the job.** If it is no longer queued, for example
   because someone canceled it, nothing happens.
3. **It registers a runner and creates a VM.** The registration works for one
   job only. The VM goes to the first [size and zone](guides/virtual-machines.md)
   that has capacity.
4. **The VM sets itself up.** It installs what is missing, downloads the runner,
   takes one job, and powers off.
5. **GitHub reports the completed job.** The control plane deletes the VM about
   15 seconds later, together with its disk, network interface and public IP.

Runners register with the job's repository, or with its organization if the
configuration has `organization_runners = true`.

## When jobs have to wait

If `maximum_count` VMs already exist, or Azure has no capacity, the job goes back
to the queue. The control plane tries again after 30 seconds, then waits longer
each time, up to five minutes. It gives up after a day
(`job_retention_seconds`).

GitHub gives a job to any runner with the right labels, so another job may take
the VM that was started for yours. If a job is still queued five minutes after
its VM started, the control plane starts another one. `job_retry` sets how long
it waits and how often it does this.

## When a VM is deleted

Webhooks can get lost, so a timer also checks all VMs every five minutes
(`scale_down_schedule`).

| Situation | What happens |
| --- | --- |
| Its job completed | Deleted about 15 seconds later |
| Powered off, or failed to start | Deleted at the next check |
| Runner idle | Deleted if it is still idle at the following check, unless a [pool](guides/pools.md) wants it |
| Runner missing or offline after `boot_time_minutes` | Deleted if that is still so at the following check |
| GitHub can't be reached | Kept, unless it is past its maximum lifetime |
| Older than `maximum_lifetime_minutes` (5 days) | Deleted, even while it runs a job |
| Tagged `ghr:bypass-removal` = `true` | Never deleted |

## What gets created

In the resource group that you pass in:

- Two Function Apps on the Flex Consumption plan, each with its own storage
  account and managed identity
- A Service Bus namespace with two queues
- A Key Vault with the App's private key and webhook secret
- Application Insights and a Log Analytics workspace

In a second resource group that the module creates (`<prefix>-runners`):

- A network security group that blocks all inbound traffic
- The runner VMs, while they exist

The virtual network and subnet are yours.

## Design choices

**Single VMs instead of a scale set.** Every VM gets its own registration when it
is created, and exactly that VM has to go when its job is done.

**Two Function Apps.** The one that anyone on the internet can reach has no
rights on VMs. The one that manages VMs has no HTTP endpoint of its own.

**No identity on the VMs.** A job can't reach Azure through its runner. The price
is that a VM can't delete itself, so it powers off and the control plane deletes
it.

**Service Bus sessions.** Only one instance at a time starts runners for a
configuration, so jobs that arrive together can't exceed `maximum_count`. This
needs the Standard tier.
