#!/usr/bin/env python3
"""Reject private material trees in public commits, including commits being pushed."""

import argparse
import subprocess
import sys


MATERIAL_PATHS = ("external", "spectre_cl/external")


def git(*args):
    return subprocess.check_output(["git", *args], text=True)


def check_tree(revision):
    entries = git("ls-tree", revision, "--", *MATERIAL_PATHS).splitlines()
    for entry in entries:
        metadata, name = entry.split("\t", 1)
        mode, kind, _oid = metadata.split()
        if mode != "160000" or kind != "commit":
            raise ValueError(f"Private materials are present in commit {revision}: {name}")


def check_push(lines):
    checked = set()
    for line in lines:
        _local_ref, local_oid, _remote_ref, remote_oid = line.split()
        if not local_oid.strip("0"):
            continue
        revisions = [local_oid]
        if remote_oid.strip("0"):
            revisions.append(f"^{remote_oid}")
        for revision in git("rev-list", *revisions).splitlines():
            if revision not in checked:
                check_tree(revision)
                checked.add(revision)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pre-push", action="store_true")
    args = parser.parse_args()
    try:
        if args.pre_push:
            check_push(sys.stdin)
        else:
            check_tree("HEAD")
    except (ValueError, subprocess.CalledProcessError) as error:
        print(f"Material boundary check failed: {error}", file=sys.stderr)
        print("Do not push until unpublished material history has been removed.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
