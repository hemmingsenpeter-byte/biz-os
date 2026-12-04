"""the exported image (holds guest secrets) must never be group/other readable."""

from __future__ import annotations

import os
import subprocess

import pytest

from deploy import virtual_appliance as vm
from tests.test_virtual_appliance import created, host  # noqa: F401


@pytest.fixture(autouse=True)
def ordinary_umask():
    previous = os.umask(0o022)
    yield
    os.umask(previous)


def test_partial_image_is_private_while_qemu_writes_it(host, monkeypatch):  # noqa: F811
    created(host)
    monkeypatch.setattr(vm, "alive", lambda state: False)
    output = host.directory.parent / "export.qcow2"
    run = vm.subprocess.run
    seen: list[int] = []

    def observing(arguments, **kwargs):
        result = run(arguments, **kwargs)
        if "convert" in arguments:
            # qemu-img creates its output with the caller's umask, like this fake.
            seen.append(os.stat(str(arguments[-1])).st_mode & 0o777)
        return result

    monkeypatch.setattr(vm.subprocess, "run", observing)
    vm.export(host.directory, output)
    assert seen and seen[0] & 0o077 == 0, oct(seen[0])


def test_partial_left_after_failed_check_is_private(host, monkeypatch):  # noqa: F811
    created(host)
    monkeypatch.setattr(vm, "alive", lambda state: False)
    output = host.directory.parent / "export.qcow2"
    run = vm.subprocess.run

    def refused(arguments, **kwargs):
        if "check" in arguments:
            raise subprocess.CalledProcessError(1, arguments)
        return run(arguments, **kwargs)

    monkeypatch.setattr(vm.subprocess, "run", refused)
    with pytest.raises(subprocess.CalledProcessError):
        vm.export(host.directory, output)
    partial = output.with_suffix(".qcow2.partial")
    assert partial.stat().st_mode & 0o077 == 0, oct(partial.stat().st_mode & 0o777)
