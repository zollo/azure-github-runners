---
icon: tag
order: 60
---

# Choose which jobs run where

Each entry in `runner_configs` is one kind of runner. The labels in a job's
`runs-on` decide which one it gets.

```hcl
runner_configs = {
  # runs-on: [self-hosted, linux, x64]
  small = {
    vm_sizes  = ["Standard_D2as_v5", "Standard_D2s_v5"]
    public_ip = true
  }

  # runs-on: [self-hosted, linux, x64, large]
  large = {
    extra_labels      = ["large"]
    exact_label_match = true
    vm_sizes          = ["Standard_D16as_v5", "Standard_D16s_v5"]
    public_ip         = true
  }
}
```

A runner has the labels `self-hosted`, `linux`, its architecture (`x64` or
`arm64`), and your `extra_labels`. Set `disable_default_labels = true` to use only
your own. The `runner_labels` output shows the result.

## How a job is matched

A configuration can take a job if it has **all** the labels that the job asks
for. Upper and lower case don't matter. When several fit, the module picks:

1. one with `exact_label_match`, then
2. the one with the fewest labels, then
3. the first by name.

If none fits, the job isn't for these runners, and the module ignores it.

## Keep expensive runners for the jobs that ask

Without `exact_label_match`, a runner may also serve jobs that name only some of
its labels. If `large` were your only configuration, a job with
`runs-on: self-hosted` would start one of those VMs.

With `exact_label_match = true`, a VM starts only for jobs that name every label.

!!!info
This controls which jobs start a VM. GitHub itself still gives any fitting
job to any idle runner, so a job for `small` can end up on a `large` VM that
is just coming online. [Job retry](../how-it-works.md#when-jobs-have-to-wait)
then starts another VM for the job that lost its place.
!!!

## Limit who can start runners

- `repository_allow_list` lists the repositories whose jobs may start runners.
  Leave it empty to allow every repository where the App is installed.
- For organization runners, `runner_group` puts them in a group. You choose in
  GitHub which repositories may use the group.

## Organization runners

```hcl
runner_configs = {
  shared = {
    organization_runners = true
    runner_group         = "azure"
    vm_sizes             = ["Standard_D4as_v5"]
    public_ip            = true
  }
}
```

The GitHub App needs the organization permission **Self-hosted runners**, read
and write. The runner group has to exist, unless you use `Default`.

## Limit the number of VMs

`maximum_count` is the most VMs of a configuration at a time. It defaults to 3,
and -1 removes the limit. Further jobs wait until there is room.
