---
label: Home
icon: home
order: 100
layout: central
meta:
  title: GitHub Runners on Azure, a Terraform module for GitHub Actions
  description: Terraform module that runs GitHub Actions jobs on Azure VMs, one VM per job, scaling down to zero.
---

# GitHub Runners on Azure

A Terraform module that starts an Azure VM for each queued GitHub Actions job and deletes it when the job is done.

[!button variant="base" text="Get started"](getting-started.md) [!button variant="light" text="How it works"](how-it-works.md)

<figure class="ghr-timeline">
<svg viewBox="0 0 960 206" role="img" aria-label="Timeline of four jobs. Each job waits briefly, a VM starts for it, the job runs, and the VM is deleted. Between jobs there are no VMs.">
<line class="rule" x1="130" x2="960" y1="55" y2="55"/>
<line class="rule" x1="130" x2="960" y1="103" y2="103"/>
<line class="rule" x1="130" x2="960" y1="151" y2="151"/>
<line class="rule" x1="130" x2="960" y1="199" y2="199"/>
<text x="0" y="38">Build</text>
<text x="0" y="86">Test</text>
<text x="0" y="134">Deploy</text>
<text x="0" y="182">Scan</text>
<g class="lanes">
<rect class="wait" x="130" y="18" width="70" height="10" rx="3"/>
<rect class="vm" x="144" y="31" width="372" height="14" rx="3"/>
<rect class="job" x="200" y="18" width="300" height="10" rx="3"/>
<rect class="wait" x="190" y="66" width="80" height="10" rx="3"/>
<rect class="vm" x="204" y="79" width="282" height="14" rx="3"/>
<rect class="job" x="270" y="66" width="200" height="10" rx="3"/>
<rect class="wait" x="550" y="114" width="64" height="10" rx="3"/>
<rect class="vm" x="564" y="127" width="236" height="14" rx="3"/>
<rect class="job" x="614" y="114" width="170" height="10" rx="3"/>
<rect class="wait" x="690" y="162" width="76" height="10" rx="3"/>
<rect class="vm" x="704" y="175" width="218" height="14" rx="3"/>
<rect class="job" x="766" y="162" width="140" height="10" rx="3"/>
</g>
</svg>
<figcaption>
<span class="ghr-key-item"><span class="ghr-key ghr-key--wait"></span>Job waiting</span>
<span class="ghr-key-item"><span class="ghr-key ghr-key--job"></span>Job running</span>
<span class="ghr-key-item"><span class="ghr-key ghr-key--vm"></span>VM exists</span>
Illustration, not to scale.
</figcaption>
</figure>

!!!warning Not yet proven on Azure
The module passes its unit tests and mocked Terraform tests, but nobody has
deployed it to a real subscription yet. Try it in a test subscription first,
and [report what breaks](https://github.com/zollo/azure-github-runners/issues).
!!!

## What you get

- **A clean VM for every job.** A runner takes one job, powers off and is
  deleted, so jobs can't leave anything behind for the next one.
- **No VMs while nothing runs.** What remains is a small control plane. Its main
  fixed cost is Service Bus Standard, about 10 USD a month.
- **Spot prices with a way out.** The module tries your VM sizes and zones as
  Spot VMs first, then as regular VMs.
- **Several kinds of runners behind one GitHub App.** Mix x64 and Arm, small and
  large, and pick one with labels in `runs-on`.
- **Runners without Azure rights.** Runner VMs have no identity unless you give
  them one, and accept no inbound connections.

## What a workflow looks like

```yaml
jobs:
  build:
    runs-on: [self-hosted, linux, x64]
    steps:
      - uses: actions/checkout@v7
      - run: make
```

## Is it for you?

It fits if you already use Azure and want your jobs on your own network, on VM
sizes you choose, or at Spot prices.

It doesn't support Windows or macOS runners. The
[comparison with the AWS module](aws-comparison.md) lists what else is missing.
