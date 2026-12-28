---
icon: globe
order: 40
---

# Set up networking

Runners only make outbound connections: to GitHub, and to whatever your jobs
need. The module blocks all inbound traffic.

## Give runners internet access

New Azure subnets have no outbound access of their own, so pick one of these:

| | Public IP per VM | NAT gateway |
| --- | --- | --- |
| Set up | `public_ip = true` | Create one and attach it to the subnet |
| Costs | Only while a VM exists | All the time, plus traffic |
| Outbound address | Different for every VM | One fixed address |
| Good for | Trying it out, few jobs | Firewalls that need a known address |

The default example uses public IPs. The
[multi-runner example](https://github.com/zollo/azure-github-runners/tree/main/examples/multi-runner)
sets up a NAT gateway.

Each VM takes an address in the subnet, so the subnet needs room for the
`maximum_count` of all configurations together. Azure keeps five addresses per
subnet for itself.

## Block private networks

By default, a job can reach everything that the subnet can reach. If your jobs
don't need your private network, block it:

```hcl
runner_security_rules = {
  deny-private-networks = {
    priority                     = 200
    access                       = "Deny"
    destination_address_prefixes = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
  }
}
```

To allow a single service, add a rule with `access = "Allow"` and a lower
priority number. Priority 100 is taken by the rule that blocks inbound traffic,
but only for that direction.

## Use an existing network

Pass the ID of any subnet in the same region. The control plane gets the right to
join that subnet and nothing else in the network. The role is defined in the
network's resource group, so whoever runs Terraform needs to be allowed to create
roles there.
