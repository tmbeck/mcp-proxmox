"""LXC parity, HA, cluster, node and storage tools (Proxmox VE 8.x/9.x API).

Tools marked "PVE 9.x" call endpoints that do not exist on 8.x and will
return the API's 501/404 there.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Literal, Optional

from mcp.server.fastmcp import FastMCP

from ..tool_hints import DATA_LOSS_TOOL_ANNOTATIONS, READ_ONLY_QUERY_ANNOTATIONS
from ..utils import require_allowed_url

_HA_SID = re.compile(r"^(vm|ct):\d+$")


def _node(client: Any, node: Optional[str]) -> str:
    node_id = node or client.default_node
    if not node_id:
        raise ValueError("node is required (or set PROXMOX_DEFAULT_NODE)")
    return node_id


def _dry(action: str, **params: Any) -> Dict[str, Any]:
    return {"dry_run": True, "action": action, "params": params}


def _set(params: Dict[str, Any], **optional: Any) -> Dict[str, Any]:
    """Add only the options the caller set, so PVE applies its own defaults."""
    for key, value in optional.items():
        if value is None or value is False:
            continue
        params[key.replace("_", "-")] = int(value) if value is True else value
    return params


def _oci_registry_host(reference: str) -> str:
    first, sep, _ = reference.partition("/")
    if sep and ("." in first or ":" in first or first == "localhost"):
        return first
    return "docker.io"  # unqualified refs resolve to Docker Hub


def register_platform_tools(
    server: FastMCP,
    get_client: Callable[[], Any],
) -> None:
    # ---------- LXC lifecycle parity ----------

    @server.tool("proxmox-reboot-lxc")
    async def proxmox_reboot_lxc(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
    ) -> Dict[str, Any]:
        client = get_client()
        ct, ct_node, _ = client.resolve_lxc(vmid=vmid, name=name, node=node)
        return {"upid": client.api.nodes(ct_node).lxc(ct).status.reboot.post()}

    @server.tool("proxmox-shutdown-lxc")
    async def proxmox_shutdown_lxc(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        timeout: Optional[int] = None,
        force_stop: bool = False,
    ) -> Dict[str, Any]:
        """Clean shutdown; `force_stop=true` hard-stops if `timeout` expires."""
        client = get_client()
        ct, ct_node, _ = client.resolve_lxc(vmid=vmid, name=name, node=node)
        params = _set({}, timeout=timeout)
        if force_stop:
            params["forceStop"] = 1
        return {
            "upid": client.api.nodes(ct_node).lxc(ct).status.shutdown.post(**params)
        }

    @server.tool("proxmox-clone-lxc")
    async def proxmox_clone_lxc(
        newid: int,
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        hostname: Optional[str] = None,
        full: bool = False,
        storage: Optional[str] = None,
        target_node: Optional[str] = None,
        pool: Optional[str] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        client = get_client()
        ct, ct_node, _ = client.resolve_lxc(vmid=vmid, name=name, node=node)
        params = _set(
            {"newid": newid},
            full=full,
            hostname=hostname,
            storage=storage,
            target=target_node,
            pool=pool,
        )
        if dry_run:
            return _dry("clone-lxc", node=ct_node, vmid=ct, **params)
        return {"upid": client.api.nodes(ct_node).lxc(ct).clone.post(**params)}

    @server.tool("proxmox-migrate-lxc")
    async def proxmox_migrate_lxc(
        target_node: str,
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        restart: bool = True,
        timeout: Optional[int] = None,
        target_storage: Optional[str] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Migrate a container. Running CTs need `restart=true` (no live migration)."""
        client = get_client()
        ct, ct_node, _ = client.resolve_lxc(vmid=vmid, name=name, node=node)
        params = _set(
            {"target": target_node},
            restart=restart,
            timeout=timeout,
            target_storage=target_storage,
        )
        if dry_run:
            return _dry("migrate-lxc", node=ct_node, vmid=ct, **params)
        return {"upid": client.api.nodes(ct_node).lxc(ct).migrate.post(**params)}

    @server.tool("proxmox-resize-lxc-disk")
    async def proxmox_resize_lxc_disk(
        size_gb: int,
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        disk: str = "rootfs",
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Grow a container volume (rootfs or mpN) by `size_gb`. Shrinking is not supported."""
        if size_gb <= 0:
            raise ValueError("size_gb must be > 0")
        client = get_client()
        ct, ct_node, _ = client.resolve_lxc(vmid=vmid, name=name, node=node)
        params = {"disk": disk, "size": f"+{size_gb}G"}
        if dry_run:
            return _dry("resize-lxc-disk", node=ct_node, vmid=ct, **params)
        return {"upid": client.api.nodes(ct_node).lxc(ct).resize.put(**params)}

    # ---------- VM suspend / resume ----------

    @server.tool("proxmox-suspend-vm")
    async def proxmox_suspend_vm(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        todisk: bool = False,
    ) -> Dict[str, Any]:
        """Pause a VM in RAM, or hibernate it with `todisk=true`."""
        client = get_client()
        vm, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        params = _set({}, todisk=todisk)
        return {
            "upid": client.api.nodes(vm_node).qemu(vm).status.suspend.post(**params)
        }

    @server.tool("proxmox-resume-vm")
    async def proxmox_resume_vm(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
    ) -> Dict[str, Any]:
        client = get_client()
        vm, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        return {"upid": client.api.nodes(vm_node).qemu(vm).status.resume.post()}

    # ---------- Cluster ----------

    @server.tool("proxmox-cluster-resources", annotations=READ_ONLY_QUERY_ANNOTATIONS)
    async def proxmox_cluster_resources(
        type: Optional[Literal["vm", "storage", "node", "sdn"]] = None,
    ) -> List[Dict[str, Any]]:
        """Every guest, node, storage and SDN object in the cluster in one call."""
        return get_client().api.cluster.resources.get(**_set({}, type=type))

    @server.tool("proxmox-next-vmid", annotations=READ_ONLY_QUERY_ANNOTATIONS)
    async def proxmox_next_vmid() -> Dict[str, Any]:
        return {"vmid": int(get_client().api.cluster.nextid.get())}

    @server.tool("proxmox-list-backup-jobs", annotations=READ_ONLY_QUERY_ANNOTATIONS)
    async def proxmox_list_backup_jobs() -> List[Dict[str, Any]]:
        """Scheduled vzdump jobs (Datacenter > Backup)."""
        return get_client().api.cluster.backup.get()

    @server.tool(
        "proxmox-list-replication-jobs", annotations=READ_ONLY_QUERY_ANNOTATIONS
    )
    async def proxmox_list_replication_jobs() -> List[Dict[str, Any]]:
        return get_client().api.cluster.replication.get()

    @server.tool("proxmox-sdn-list", annotations=READ_ONLY_QUERY_ANNOTATIONS)
    async def proxmox_sdn_list() -> Dict[str, Any]:
        """SDN zones and vnets."""
        sdn = get_client().api.cluster.sdn
        return {"zones": sdn.zones.get(), "vnets": sdn.vnets.get()}

    # ---------- High availability ----------

    @server.tool("proxmox-ha-status", annotations=READ_ONLY_QUERY_ANNOTATIONS)
    async def proxmox_ha_status() -> List[Dict[str, Any]]:
        """Quorum, CRM master, LRM per node, and the state of every HA resource."""
        return get_client().api.cluster.ha.status.current.get()

    @server.tool("proxmox-ha-list-resources", annotations=READ_ONLY_QUERY_ANNOTATIONS)
    async def proxmox_ha_list_resources() -> List[Dict[str, Any]]:
        return get_client().api.cluster.ha.resources.get()

    @server.tool("proxmox-ha-list-rules", annotations=READ_ONLY_QUERY_ANNOTATIONS)
    async def proxmox_ha_list_rules() -> List[Dict[str, Any]]:
        """PVE 9.x: node-affinity and resource-affinity HA rules (replace HA groups)."""
        return get_client().api.cluster.ha.rules.get()

    @server.tool("proxmox-ha-add-resource")
    async def proxmox_ha_add_resource(
        sid: str,
        state: Literal["started", "stopped", "disabled", "ignored"] = "started",
        comment: Optional[str] = None,
        max_restart: Optional[int] = None,
        max_relocate: Optional[int] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Put a guest under HA management. `sid` is `vm:<vmid>` or `ct:<vmid>`."""
        if not _HA_SID.match(sid):
            raise ValueError("sid must look like 'vm:100' or 'ct:100'")
        params = _set({"sid": sid, "state": state}, comment=comment)
        # PVE spells these two with underscores, so bypass _set's dash mapping.
        if max_restart is not None:
            params["max_restart"] = max_restart
        if max_relocate is not None:
            params["max_relocate"] = max_relocate
        if dry_run:
            return _dry("ha-add-resource", **params)
        return {"result": get_client().api.cluster.ha.resources.post(**params)}

    @server.tool("proxmox-ha-remove-resource")
    async def proxmox_ha_remove_resource(
        sid: str,
        purge: bool = False,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Stop HA-managing a guest (the guest itself is untouched).

        `purge=true` (PVE 9.1+) also removes it from HA rules.
        """
        if not _HA_SID.match(sid):
            raise ValueError("sid must look like 'vm:100' or 'ct:100'")
        params = _set({}, purge=purge)
        if dry_run:
            return _dry("ha-remove-resource", sid=sid, **params)
        return {"result": get_client().api.cluster.ha.resources(sid).delete(**params)}

    # ---------- Node ----------

    @server.tool("proxmox-node-network", annotations=READ_ONLY_QUERY_ANNOTATIONS)
    async def proxmox_node_network(
        node: Optional[str] = None,
        type: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Interfaces, bridges, bonds and VLANs on a node (`type` filters, e.g. any_bridge)."""
        client = get_client()
        return client.api.nodes(_node(client, node)).network.get(**_set({}, type=type))

    @server.tool("proxmox-node-disks", annotations=READ_ONLY_QUERY_ANNOTATIONS)
    async def proxmox_node_disks(
        node: Optional[str] = None,
        include_partitions: bool = False,
    ) -> List[Dict[str, Any]]:
        """Physical disks with SMART health, wearout and usage."""
        client = get_client()
        params = _set({}, include_partitions=include_partitions)
        return client.api.nodes(_node(client, node)).disks.list.get(**params)

    @server.tool("proxmox-node-services", annotations=READ_ONLY_QUERY_ANNOTATIONS)
    async def proxmox_node_services(node: Optional[str] = None) -> List[Dict[str, Any]]:
        client = get_client()
        return client.api.nodes(_node(client, node)).services.get()

    @server.tool("proxmox-node-updates", annotations=READ_ONLY_QUERY_ANNOTATIONS)
    async def proxmox_node_updates(node: Optional[str] = None) -> List[Dict[str, Any]]:
        """Pending APT package updates (from the node's last `apt update`)."""
        client = get_client()
        return client.api.nodes(_node(client, node)).apt.update.get()

    @server.tool("proxmox-node-journal", annotations=READ_ONLY_QUERY_ANNOTATIONS)
    async def proxmox_node_journal(
        node: Optional[str] = None,
        lastentries: int = 100,
        since: Optional[int] = None,
        until: Optional[int] = None,
    ) -> List[str]:
        """Tail the node's systemd journal. `since`/`until` are unix epoch seconds."""
        client = get_client()
        params = _set({"lastentries": lastentries}, since=since, until=until)
        return client.api.nodes(_node(client, node)).journal.get(**params)

    # ---------- Storage ----------

    @server.tool("proxmox-storage-download-url")
    async def proxmox_storage_download_url(
        storage: str,
        url: str,
        filename: str,
        content: Literal["iso", "vztmpl", "import"] = "iso",
        node: Optional[str] = None,
        checksum: Optional[str] = None,
        checksum_algorithm: Optional[
            Literal["md5", "sha1", "sha224", "sha256", "sha384", "sha512"]
        ] = None,
        verify_certificates: bool = True,
    ) -> Dict[str, Any]:
        """Have the Proxmox node download an ISO, CT template or disk image into storage.

        Public hosts must be listed in PROXMOX_ALLOWED_URLS.
        """
        require_allowed_url(url, purpose="storage download-url", user_provided=True)
        client = get_client()
        params = _set(
            {"url": url, "filename": filename, "content": content},
            checksum=checksum,
            checksum_algorithm=checksum_algorithm,
        )
        if not verify_certificates:
            params["verify-certificates"] = 0
        endpoint = client.api.nodes(_node(client, node)).storage(storage)
        return {"upid": endpoint("download-url").post(**params)}

    @server.tool("proxmox-oci-pull")
    async def proxmox_oci_pull(
        storage: str,
        reference: str,
        filename: Optional[str] = None,
        node: Optional[str] = None,
    ) -> Dict[str, Any]:
        """PVE 9.1+: pull an OCI image (e.g. `docker.io/library/alpine:3.22`) as a CT template.

        The registry host must be private or listed in PROXMOX_ALLOWED_URLS.
        """
        require_allowed_url(
            f"https://{_oci_registry_host(reference)}/",
            purpose="OCI registry pull",
            user_provided=True,
        )
        client = get_client()
        params = _set({"reference": reference}, filename=filename)
        endpoint = client.api.nodes(_node(client, node)).storage(storage)
        return {"upid": endpoint("oci-registry-pull").post(**params)}

    @server.tool(
        "proxmox-storage-delete-volume", annotations=DATA_LOSS_TOOL_ANNOTATIONS
    )
    async def proxmox_storage_delete_volume(
        storage: str,
        volume: str,
        node: Optional[str] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Permanently delete a volume (ISO, template, backup, disk image) from storage."""
        client = get_client()
        node_id = _node(client, node)
        if dry_run:
            return _dry(
                "storage-delete-volume", node=node_id, storage=storage, volume=volume
            )
        return {
            "result": client.api.nodes(node_id)
            .storage(storage)
            .content(volume)
            .delete()
        }
