---
icon: stopwatch
order: 30
---

# Keep runners ready

Creating a VM takes time. A pool keeps idle runners waiting, so that jobs can
start right away.

```hcl
linux = {
  vm_sizes      = ["Standard_D2as_v5", "Standard_D2s_v5"]
  maximum_count = 10

  pool = {
    owner = "my-org/my-repository"
    schedules = [
      { cron = "0 8 * * 1-5", size = 2, timezone = "America/New_York" },
      { cron = "0 18 * * 1-5", size = 0, timezone = "America/New_York" },
    ]
  }
}
```

This keeps two runners ready on weekdays from 8:00 to 18:00, and none at other
times.

- **`owner`** is where the runners register: `owner/name` for a repository, or the
  organization's name when `organization_runners = true`.
- **`schedules`** work like switches. The `size` of the one that fired last
  applies until another one fires. Add an entry with `size = 0`, or the pool never
  goes away.
- **`timezone`** defaults to UTC.

The pool is filled up every five minutes (`pool_schedule`), and never beyond
`maximum_count`. When a job takes a runner from the pool, a new one replaces it the
next time.

!!!info Pool runners cost money while they wait
An idle VM is billed like a busy one. Check the hours and the time zone
before you deploy a pool.
!!!

A pool for repository runners serves one repository. To cover several, use
organization runners.
