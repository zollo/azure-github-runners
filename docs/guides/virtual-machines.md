---
icon: server
order: 50
---

# Pick VM sizes and Spot

## Sizes

List several sizes, best first. When Azure has no capacity or quota for one, the
module tries the next.

```hcl
linux = {
  vm_sizes = ["Standard_D4as_v5", "Standard_D4s_v5", "Standard_D4ads_v5"]
  zones    = ["1", "2", "3"]
}
```

`zones` is optional. When it is empty, Azure picks a place itself.

The order is: every size and zone as a Spot VM, then every size and zone as a
regular VM. If nothing works, the job goes back to the queue.

## Spot or regular

| You want | Set |
| --- | --- |
| Spot, with regular VMs as a backup | Nothing, this is the default |
| Spot only | `on_demand_failover = false` |
| Regular only | `spot = false` |
| A price limit | `spot_max_price`, in USD per hour |

!!!warning
Azure can take a Spot VM back at any time. The job on it then fails and has to
be started again. Use `spot = false` for long jobs, and for jobs that must
not stop halfway, such as deployments.
!!!

## Arm

```hcl
linux-arm64 = {
  architecture = "arm64"
  vm_sizes     = ["Standard_D4ps_v6", "Standard_D4ps_v5"]
}
```

The architecture has to fit the sizes. Jobs ask for it with
`runs-on: [self-hosted, linux, arm64]`.

## Disk

The OS disk is a Standard SSD by default. Set its size and type with `os_disk`:

```hcl
os_disk = {
  size_gb      = 128
  storage_type = "Premium_LRS"
}
```

An ephemeral OS disk lives on the VM's host. It is faster and costs nothing
extra, but the size needs enough local storage for it:

```hcl
os_disk = {
  ephemeral_placement = "ResourceDisk" # or CacheDisk, NvmeDisk
}
```

Look up what a size offers in the
[ephemeral OS disk documentation](https://learn.microsoft.com/azure/virtual-machines/ephemeral-os-disks).

## Reuse VMs between jobs

With `ephemeral = false`, a VM stays and takes one job after another until it has
been idle for a while. Jobs start faster, but can affect each other. Use it only
for repositories that you fully trust.
