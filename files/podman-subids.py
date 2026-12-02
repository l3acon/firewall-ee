"""Inspect or extend the files-backed subordinate IDs of one Podman account."""

import argparse
from contextlib import contextmanager
import grp
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import tempfile


RANGE_SIZE = 65536
MINIMUMS = {"uid": 1000, "gid": 12}
DATABASES = {kind: Path("/etc/sub" + kind) for kind in MINIMUMS}


def subid_provider():
    for line in Path("/etc/nsswitch.conf").read_text().splitlines():
        database, _, services = line.partition(":")
        if database.strip() == "subid":
            values = services.split("#", 1)[0].split()
            if values:
                return values[0]
    return "files"


def file_records(path):
    records = []
    lines = path.read_text().splitlines() if path.exists() else []
    for number, raw_line in enumerate(lines, 1):
        line = raw_line.split("#", 1)[0].strip()
        if line:
            try:
                owner, start, size = line.split(":")
                records.append((owner, int(start), int(size)))
            except ValueError as error:
                raise SystemExit(f"Invalid subordinate ID record in {path}, line {number}.") from error
    return records


def configured_count(account, kind, records):
    if records is not None:
        names = (account.pw_name, str(account.pw_uid))
        return sum(size for owner, _, size in records if owner in names)
    if not shutil.which("getsubids"):
        return 0
    options = ["-g"] if kind == "gid" else []
    result = subprocess.run(["getsubids"] + options + [account.pw_name], capture_output=True, text=True)
    if result.returncode:
        return 0
    return sum(int(line.rsplit(None, 1)[1]) for line in result.stdout.splitlines())


def plan_allocations(account, starts):
    provider = subid_provider()
    files_provider = provider in ("file", "files")
    local_accounts = (line.split(":", 3) for line in Path("/etc/passwd").read_text().splitlines())
    report = {
        "account": account.pw_name,
        "owner_uid": account.pw_uid,
        "local_account": any(entry[0] == account.pw_name and entry[2] == str(account.pw_uid)
                             for entry in local_accounts if len(entry) > 2),
        "provider": provider,
        "namespace_limit": int(Path("/proc/sys/user/max_user_namespaces").read_text()),
        "configured": {},
        "proposed": {},
        "blockers": [],
    }
    for kind, path in DATABASES.items():
        records = file_records(path) if files_provider else None
        count = configured_count(account, kind, records)
        report["configured"][kind] = count
        if count >= MINIMUMS[kind]:
            continue

        start = starts[kind]
        if not files_provider:
            reason = f"Ask the identity administrator for subordinate {kind.upper()}s from {provider}."
        elif count:
            reason = f"Have an administrator review the existing subordinate {kind.upper()} range."
        elif not start.isdecimal() or not (0 < int(start) <= 4294967295 - RANGE_SIZE):
            reason = f"Provide an administrator-assigned podman_sub{kind}_start."
        elif not path.is_file() or path.is_symlink():
            reason = f"Have an administrator check the local shadow-utils database at {path}."
        else:
            first = int(start)
            end = first + RANGE_SIZE
            existing_range = any(first < base + size and base < end for _, base, size in records)
            if kind == "uid":
                host_ids = {row.pw_uid for row in pwd.getpwall()} | {account.pw_uid}
            else:
                host_ids = {row.gr_gid for row in grp.getgrall()}
                host_ids.update(os.getgrouplist(account.pw_name, account.pw_gid))
            if not (existing_range or any(first <= value < end for value in host_ids)):
                report["proposed"][kind] = first
                continue
            reason = f"The proposed subordinate {kind.upper()} range overlaps IDs already in use."
        report["blockers"].append(reason)
    return report


@contextmanager
def lock_database(path):
    # shadow-utils interoperates through a PID file at <database>.lock.
    lock = path.with_name(path.name + ".lock")
    with tempfile.TemporaryDirectory(prefix=".podman-subids-", dir=path.parent) as directory:
        pid_file = Path(directory) / "pid"
        pid_file.write_bytes(f"{os.getpid()}\0".encode("ascii"))
        try:
            os.link(pid_file, lock)
        except FileExistsError as error:
            raise SystemExit(f"{lock} already exists. Retry after the account database is unlocked.") from error
        try:
            yield
        finally:
            lock.unlink()


def append_range(path, owner, first):
    original = path.read_bytes()
    with tempfile.TemporaryDirectory(prefix=".podman-subids-", dir=path.parent) as directory:
        updated = Path(directory) / path.name
        shutil.copy2(path, updated)
        metadata = path.stat()
        os.chown(updated, metadata.st_uid, metadata.st_gid)
        with updated.open("ab") as database:
            if original and not original.endswith(b"\n"):
                database.write(b"\n")
            database.write(f"{owner}:{first}:{RANGE_SIZE}\n".encode("ascii"))
            database.flush()
            os.fsync(database.fileno())
        os.replace(updated, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("owner_uid", type=int)
    parser.add_argument("subuid_start")
    parser.add_argument("subgid_start")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.owner_uid <= 0 or (args.apply and os.geteuid() != 0):
        raise SystemExit("Run repairs as root for an affected non-root UID.")
    account = pwd.getpwuid(args.owner_uid)
    starts = {"uid": args.subuid_start, "gid": args.subgid_start}
    if not args.apply:
        print(json.dumps(plan_allocations(account, starts)))
        return

    with lock_database(DATABASES["uid"]), lock_database(DATABASES["gid"]):
        report = plan_allocations(account, starts)
        if report["blockers"]:
            raise SystemExit(" ".join(report["blockers"]))
        for kind, first in report["proposed"].items():
            append_range(DATABASES[kind], account.pw_uid, first)
        print(json.dumps({"added": list(report["proposed"])}))


if __name__ == "__main__":
    main()
