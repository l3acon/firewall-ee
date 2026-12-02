# Firewall execution environment

This Ansible execution environment uses Red Hat UBI 9 Minimal and Python 3.12. [execution-environment.yml](execution-environment.yml) pins the Check Point Gaia and Management collections, the Palo Alto Networks PAN-OS, PAN-OS Policy Automation, and Strata Cloud Manager collections, and the Strata Cloud Manager Python SDK. The published Strata Cloud Manager collection and its Python SDK are both beta releases.

## Build

From this directory, run Ansible Builder 3.1 or later with Podman.

```sh
ansible-builder build --container-runtime podman --tag localhost/firewall-ee:latest
```

The build pulls the base image from Red Hat, the collections from Ansible Galaxy, and the Python packages from PyPI. Ansible Builder generates the `context/` directory.

## Validate

Run the smoke playbook from this directory with Ansible Navigator. It uses the locally built image with networking disabled and requires no firewall credentials. It checks Python dependencies, resolves representative modules and HTTPAPI plugins, and validates arguments for both PAN-OS policy roles.

```sh
env -u SSH_AUTH_SOCK ansible-navigator run smoke-test.yml \
  --mode stdout \
  --execution-environment true \
  --execution-environment-image localhost/firewall-ee:latest \
  --container-engine podman \
  --pull-policy never \
  --container-options='--network=none' \
  --playbook-artifact-enable false \
  -i localhost,
```

Clearing `SSH_AUTH_SOCK` for this run prevents Navigator from trying to mount the host SSH agent socket, which may be unavailable inside the Podman VM on macOS.
