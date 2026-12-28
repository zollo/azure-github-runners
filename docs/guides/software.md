---
icon: package
order: 20
---

# Customize the software

Runners start from Ubuntu 24.04. On first boot, the VM installs Docker, `git`,
`jq`, `unzip` and the latest GitHub runner. Jobs run as the user `runner`, who
can use `sudo` without a password.

## Install more packages

Scripts in the runner configuration run as root on first boot:

```hcl
linux = {
  vm_sizes = ["Standard_D2as_v5"]

  post_install = <<-EOT
    apt-get install -y postgresql-client
  EOT
}
```

`pre_install` runs before anything else is installed, `post_install` after the
runner is installed and before it starts. If a script fails, the VM powers off
without taking a job.

Everything you install here happens for every job. For more than a few packages,
use your own image.

## Run something before or after each job

```hcl
hook_job_started   = "echo \"Job $GITHUB_JOB on $(hostname)\""
hook_job_completed = "df -h"
```

These use the runner's
[job hooks](https://docs.github.com/actions/how-tos/manage-runners/self-hosted-runners/run-scripts),
and run as the job's user. If the first one fails, so does the job.

## Use another marketplace image

```hcl
image = {
  publisher = "Canonical"
  offer     = "0001-com-ubuntu-server-jammy"
  sku       = "22_04-lts-gen2"
}
```

The setup installs Ubuntu packages, so use an Ubuntu image, unless yours already
contains everything.

## Use your own image

With a prepared image, VMs are ready sooner. The setup skips what it finds:

- `curl`, `git`, `jq`, `tar`, `unzip` and `sudo`
- Docker
- the [GitHub runner](https://github.com/actions/runner/releases), unpacked in
  `/opt/actions-runner` with its dependencies

```hcl
module "runners" {
  # ...

  image_access = {
    gallery = azurerm_shared_image_gallery.ci.id
  }

  runner_configs = {
    linux = {
      vm_sizes = ["Standard_D2as_v5"]
      image_id = azurerm_shared_image.runner.id
    }
  }
}
```

`image_access` lets the control plane read the image. The module doesn't build
images for you.

!!!warning Keep the runner up to date
GitHub stops giving jobs to runners that are too old. Rebuild the image
regularly.
!!!

## Leave out Docker

Set `install_docker = false` if your jobs don't need it. The VM is then ready
sooner. Container actions, `container:` and `services:` need Docker.
