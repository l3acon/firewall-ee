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

## Repair rootless Podman ID mappings on RHEL

Use [repair-podman-subids.yml](repair-podman-subids.yml) when a rootless pull or load fails with `insufficient UIDs or GIDs available in user namespace`. Keep the playbook and `files/podman-subids.py` together. Connect as the same account that runs Podman. The default run reports the active maps and the configured subordinate ID provider.

```sh
ansible-playbook -i rhel-host, -u your-login repair-podman-subids.yml
```

If the report shows enough configured IDs and a stale namespace, repeat with `-e podman_apply=true`. For a local or domain login using the `files` provider, pass the starting ID of each missing range with `podman_subuid_start` or `podman_subgid_start`. Have an administrator reserve 65,536 IDs per range outside host and directory allocations. Use `-K` if sudo requires a password. The playbook writes missing entries under the account's numeric UID in both files, checks for overlap, and refreshes the namespace as the affected login during an idle period. [Podman subordinate ID setup](https://github.com/containers/podman/blob/main/docs/tutorials/rootless_tutorial.md#etcsubuid-and-etcsubgid-configuration)

```sh
ansible-playbook -i rhel-host, -u your-login repair-podman-subids.yml -K \
  -e podman_apply=true \
  -e podman_subuid_start=UID_START -e podman_subgid_start=GID_START
```

If `subid_provider` is `sss`, have the identity administrator provision missing ranges through the configured provider. On IdM, the administrator can use `ipa subid-generate --owner=your-login`. Point rootless Podman at local storage before retrying on a host with an AFS home directory. [Red Hat IdM guidance](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/9/pdf/managing_idm_users_groups_hosts_and_access_control_rules/Red_Hat_Enterprise_Linux-9-Managing_IdM_users_groups_hosts_and_access_control_rules-en-US.pdf), [Podman storage guidance](https://docs.podman.io/en/stable/markdown/podman.1.html#note-unsupported-file-systems-in-rootless-mode)

To use the root-owned Podman store, log in to Quay with `sudo podman login quay.io` on the RHEL host if the registry requires it. Run the play with the `podman_rootful` tag to add the image through sudo when it is absent from that store.

```sh
ansible-playbook -i rhel-host, -u your-login repair-podman-subids.yml -K \
  --tags podman_rootful
```

The rootful play pulls `quay.io/matferna/firewall-ee:latest` by default. Set `podman_ee_image` to override the tag, or set `podman_ee_archive` to a root-readable path on the RHEL host to load a saved image. For an archive in your AFS home, use `sudo podman load < "$HOME/fw-ee.tar"` on the host so your login opens the file.
