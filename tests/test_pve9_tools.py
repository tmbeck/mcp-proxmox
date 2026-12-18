from __future__ import annotations

import asyncio
from typing import Any, cast

import pytest

from proxmox_mcp.client import ProxmoxClient
import importlib

server_module = importlib.import_module("proxmox_mcp.server")

RESOURCES = [
    {"vmid": 100, "name": "web", "node": "pve1", "type": "qemu"},
    {"vmid": 200, "name": "web", "node": "pve1", "type": "lxc"},
]


class _Rec:
    """Records proxmoxer-style calls as (METHOD, path, params)."""

    def __init__(self, log: list, path: tuple = ()) -> None:
        self._log, self._path = log, path

    def __getattr__(self, name: str) -> "_Rec":
        return _Rec(self._log, self._path + (name,))

    def __call__(self, *ids: Any) -> "_Rec":
        return _Rec(self._log, self._path + tuple(str(i) for i in ids))

    def _do(self, method: str, kw: dict) -> Any:
        path = "/" + "/".join(self._path)
        self._log.append((method, path, kw))
        if path == "/cluster/resources":
            return RESOURCES
        if path == "/cluster/nextid":
            return "101"
        return "UPID:task" if method != "GET" else []

    def get(self, **kw: Any) -> Any:
        return self._do("GET", kw)

    def post(self, **kw: Any) -> Any:
        return self._do("POST", kw)

    def put(self, **kw: Any) -> Any:
        return self._do("PUT", kw)

    def delete(self, **kw: Any) -> Any:
        return self._do("DELETE", kw)


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> list:
    log: list = []
    client = ProxmoxClient.__new__(ProxmoxClient)
    client._api = cast(Any, _Rec(log))
    client.default_node = "pve1"
    client.default_storage = "local"
    # Registrars captured server.get_client at import; stub what it calls.
    monkeypatch.setattr(server_module, "load_runtime_env", lambda: None)
    monkeypatch.setattr(server_module, "is_multi_cluster_mode", lambda: False)
    monkeypatch.setattr(server_module, "read_env", lambda: None)
    monkeypatch.setattr(
        server_module, "_warn_if_proxmox_version_mismatch", lambda c: None
    )
    monkeypatch.setattr(ProxmoxClient, "from_env", classmethod(lambda cls: client))
    return log


def call(tool: str, **args: Any) -> Any:
    return asyncio.run(server_module.server.call_tool(tool, args))


def writes(log: list) -> list:
    return [c for c in log if c[0] != "GET" or c[1] != "/cluster/resources"]


def test_resolve_lxc_uses_valid_type_filter_and_picks_container(api: list) -> None:
    call("proxmox-lxc-info", name="web")
    assert ("GET", "/cluster/resources", {"type": "vm"}) in api
    assert ("GET", "/nodes/pve1/lxc/200/config", {}) in api


def test_resolve_vm_ignores_containers_with_same_name(api: list) -> None:
    call("proxmox-start-vm", name="web")
    assert ("POST", "/nodes/pve1/qemu/100/status/start", {}) in api


def test_restore_vm_posts_archive_to_qemu_collection(api: list) -> None:
    call("proxmox-restore-vm", vmid=150, archive="local:backup/x.vma.zst", wait=False)
    assert writes(api) == [
        (
            "POST",
            "/nodes/pve1/qemu",
            {
                "vmid": 150,
                "archive": "local:backup/x.vma.zst",
                "force": 0,
                "storage": "local",
            },
        )
    ]


def test_restore_lxc_uses_restore_flag(api: list) -> None:
    call(
        "proxmox-restore-vm",
        vmid=250,
        archive="local:backup/ct.tar.zst",
        guest_type="lxc",
        wait=False,
    )
    assert writes(api) == [
        (
            "POST",
            "/nodes/pve1/lxc",
            {
                "vmid": 250,
                "ostemplate": "local:backup/ct.tar.zst",
                "restore": 1,
                "force": 0,
                "storage": "local",
            },
        )
    ]


def test_lxc_snapshot_and_backup(api: list) -> None:
    call("proxmox-create-snapshot", vmid=200, snapname="s1", guest_type="lxc")
    call("proxmox-backup-vm", vmid=200, guest_type="lxc", wait=False)
    assert ("POST", "/nodes/pve1/lxc/200/snapshot", {"snapname": "s1"}) in api
    assert any(c[:2] == ("POST", "/nodes/pve1/vzdump") for c in api)


def test_invalid_guest_type_rejected(api: list) -> None:
    with pytest.raises(Exception, match="guest_type"):
        call("proxmox-list-snapshots", vmid=100, guest_type="docker")


@pytest.mark.parametrize(
    "tool,args,expected",
    [
        (
            "proxmox-reboot-lxc",
            {"vmid": 200},
            ("POST", "/nodes/pve1/lxc/200/status/reboot", {}),
        ),
        (
            "proxmox-shutdown-lxc",
            {"vmid": 200, "timeout": 30},
            ("POST", "/nodes/pve1/lxc/200/status/shutdown", {"timeout": 30}),
        ),
        (
            "proxmox-clone-lxc",
            {"vmid": 200, "newid": 201, "hostname": "web2", "full": True},
            (
                "POST",
                "/nodes/pve1/lxc/200/clone",
                {"newid": 201, "full": 1, "hostname": "web2"},
            ),
        ),
        (
            "proxmox-migrate-lxc",
            {"vmid": 200, "target_node": "pve2"},
            ("POST", "/nodes/pve1/lxc/200/migrate", {"target": "pve2", "restart": 1}),
        ),
        (
            "proxmox-resize-lxc-disk",
            {"vmid": 200, "size_gb": 4},
            ("PUT", "/nodes/pve1/lxc/200/resize", {"disk": "rootfs", "size": "+4G"}),
        ),
        (
            "proxmox-suspend-vm",
            {"vmid": 100},
            ("POST", "/nodes/pve1/qemu/100/status/suspend", {}),
        ),
        (
            "proxmox-resume-vm",
            {"vmid": 100},
            ("POST", "/nodes/pve1/qemu/100/status/resume", {}),
        ),
        (
            "proxmox-ha-add-resource",
            {"sid": "vm:100", "state": "started"},
            ("POST", "/cluster/ha/resources", {"sid": "vm:100", "state": "started"}),
        ),
        (
            "proxmox-ha-remove-resource",
            {"sid": "vm:100"},
            ("DELETE", "/cluster/ha/resources/vm:100", {}),
        ),
        (
            "proxmox-storage-download-url",
            {"storage": "local", "url": "http://10.0.0.5/a.iso", "filename": "a.iso"},
            (
                "POST",
                "/nodes/pve1/storage/local/download-url",
                {"url": "http://10.0.0.5/a.iso", "filename": "a.iso", "content": "iso"},
            ),
        ),
        (
            "proxmox-oci-pull",
            {"storage": "local", "reference": "10.0.0.5:5000/alpine:3"},
            (
                "POST",
                "/nodes/pve1/storage/local/oci-registry-pull",
                {"reference": "10.0.0.5:5000/alpine:3"},
            ),
        ),
        (
            "proxmox-storage-delete-volume",
            {"storage": "local", "volume": "local:iso/a.iso"},
            ("DELETE", "/nodes/pve1/storage/local/content/local:iso/a.iso", {}),
        ),
        ("proxmox-ha-status", {}, ("GET", "/cluster/ha/status/current", {})),
        ("proxmox-ha-list-rules", {}, ("GET", "/cluster/ha/rules", {})),
        ("proxmox-list-backup-jobs", {}, ("GET", "/cluster/backup", {})),
        ("proxmox-list-replication-jobs", {}, ("GET", "/cluster/replication", {})),
        ("proxmox-next-vmid", {}, ("GET", "/cluster/nextid", {})),
        ("proxmox-node-network", {}, ("GET", "/nodes/pve1/network", {})),
        ("proxmox-node-disks", {}, ("GET", "/nodes/pve1/disks/list", {})),
        ("proxmox-node-services", {}, ("GET", "/nodes/pve1/services", {})),
        ("proxmox-node-updates", {}, ("GET", "/nodes/pve1/apt/update", {})),
        (
            "proxmox-node-journal",
            {"lastentries": 20},
            ("GET", "/nodes/pve1/journal", {"lastentries": 20}),
        ),
        (
            "proxmox-cluster-resources",
            {"type": "storage"},
            ("GET", "/cluster/resources", {"type": "storage"}),
        ),
    ],
)
def test_new_tools_hit_expected_endpoint(
    api: list, tool: str, args: dict, expected: tuple
) -> None:
    call(tool, **args)
    assert expected in api


def test_dry_run_sends_nothing(api: list) -> None:
    call(
        "proxmox-storage-delete-volume",
        storage="local",
        volume="local:iso/a.iso",
        dry_run=True,
    )
    call("proxmox-ha-add-resource", sid="vm:100", dry_run=True)
    assert writes(api) == []


def test_download_url_enforces_outbound_policy(
    api: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PROXMOX_ALLOWED_URLS", raising=False)
    with pytest.raises(Exception, match="(?i)allow"):
        call(
            "proxmox-storage-download-url",
            storage="local",
            url="https://evil.example.com/x.iso",
            filename="x.iso",
        )
    with pytest.raises(Exception, match="(?i)allow"):
        call("proxmox-oci-pull", storage="local", reference="alpine:latest")
    assert writes(api) == []


def test_ha_sid_must_be_typed() -> None:
    with pytest.raises(Exception, match="sid"):
        call("proxmox-ha-add-resource", sid="100")
