---
icon: organization
order: 10
---

# Use GitHub Enterprise

For GitHub Enterprise Server, set both URLs:

```hcl
github_url     = "https://github.example.com"
github_api_url = "https://github.example.com/api/v3"
```

For GitHub Enterprise Cloud with data residency:

```hcl
github_url     = "https://example.ghe.com"
github_api_url = "https://api.example.ghe.com"
```

Create the GitHub App on the same server. Three connections have to work:

- from your GitHub server to the webhook URL in Azure
- from the control plane to the GitHub API. The Function Apps aren't connected to
  your virtual network, so the API has to be reachable from the internet.
- from the runners' subnet to your GitHub server

Nobody has tested the module with GitHub Enterprise yet.
