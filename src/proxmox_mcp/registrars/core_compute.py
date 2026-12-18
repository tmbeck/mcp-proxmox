from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, Optional

from mcp.server.fastmcp import FastMCP

from ..tool_hints import DATA_LOSS_TOOL_ANNOTATIONS, conditional_data_loss_meta


def _resolve_guest(
    client: Any,
    guest_type: str,
    vmid: Optional[int],
    name: Optional[str],
    node: Optional[str],
) -> Any:
    if guest_type == "qemu":
        return client.resolve_vm(vmid=vmid, name=name, node=node)
    if guest_type == "lxc":
        return client.resolve_lxc(vmid=vmid, name=name, node=node)
    raise ValueError("guest_type must be 'qemu' or 'lxc'")


def register_core_compute_tools(
    server: FastMCP,
    get_client: Callable[[], Any],
) -> None:
    @server.tool("proxmox-list-nodes")
    async def proxmox_list_nodes() -> List[Dict[str, Any]]:
        client = get_client()
        return client.list_nodes()

    @server.tool("proxmox-node-status")
    async def proxmox_node_status(node: Optional[str] = None) -> Dict[str, Any]:
        client = get_client()
        node_id = node or client.default_node
        if not node_id:
            raise ValueError("node is required (or set PROXMOX_DEFAULT_NODE)")
        return client.get_node_status(node_id)

    @server.tool("proxmox-list-vms")
    async def proxmox_list_vms(
        node: Optional[str] = None,
        status: Optional[str] = None,
        search: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        client = get_client()
        return client.list_vms(node=node, status=status, search=search)

    @server.tool("proxmox-vm-info")
    async def proxmox_vm_info(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, res = client.resolve_vm(vmid=vmid, name=name, node=node)
        config = client.vm_config(vm_node, vm_vmid)
        return {"selector": res, "config": config}

    @server.tool("proxmox-list-lxc")
    async def proxmox_list_lxc(
        node: Optional[str] = None,
        status: Optional[str] = None,
        search: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        client = get_client()
        return client.list_lxc(node=node, status=status, search=search)

    @server.tool("proxmox-lxc-info")
    async def proxmox_lxc_info(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
    ) -> Dict[str, Any]:
        client = get_client()
        ct_vmid, ct_node, res = client.resolve_lxc(vmid=vmid, name=name, node=node)
        config = client.lxc_config(ct_node, ct_vmid)
        return {"selector": res, "config": config}

    @server.tool("proxmox-list-storage")
    async def proxmox_list_storage() -> List[Dict[str, Any]]:
        client = get_client()
        return client.list_storage()

    @server.tool("proxmox-storage-content")
    async def proxmox_storage_content(
        node: Optional[str] = None,
        storage: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        client = get_client()
        node_id = node or client.default_node
        storage_id = storage or client.default_storage
        if not node_id:
            raise ValueError("node is required (or set PROXMOX_DEFAULT_NODE)")
        if not storage_id:
            raise ValueError("storage is required (or set PROXMOX_DEFAULT_STORAGE)")
        return client.storage_content(node_id, storage_id)

    @server.tool("proxmox-list-bridges")
    async def proxmox_list_bridges(node: Optional[str] = None) -> List[Dict[str, Any]]:
        client = get_client()
        node_id = node or client.default_node
        if not node_id:
            raise ValueError("node is required (or set PROXMOX_DEFAULT_NODE)")
        return client.list_bridges(node_id)

    @server.tool("proxmox-list-tasks")
    async def proxmox_list_tasks(
        node: Optional[str] = None,
        user: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        client = get_client()
        return client.list_tasks(node=node, user=user, limit=limit)

    @server.tool("proxmox-task-status")
    async def proxmox_task_status(
        upid: str, node: Optional[str] = None
    ) -> Dict[str, Any]:
        client = get_client()
        return client.task_status(upid, node=node)

    @server.tool("proxmox-clone-vm")
    async def proxmox_clone_vm(
        source_vmid: int,
        new_vmid: int,
        source_node: Optional[str] = None,
        target_node: Optional[str] = None,
        name: Optional[str] = None,
        storage: Optional[str] = None,
        full: bool = True,
        dry_run: bool = False,
        wait: bool = False,
        timeout: int = 900,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        client = get_client()
        node = source_node or client.default_node
        if not node:
            raise ValueError("source_node is required (or set PROXMOX_DEFAULT_NODE)")
        if dry_run:
            return {
                "dry_run": True,
                "action": "clone",
                "params": {
                    "source_node": node,
                    "source_vmid": source_vmid,
                    "new_vmid": new_vmid,
                    "target_node": target_node,
                    "name": name,
                    "storage": storage,
                    "full": full,
                },
            }
        upid = client.clone_vm(
            source_node=node,
            source_vmid=source_vmid,
            target_node=target_node,
            new_vmid=new_vmid,
            name=name,
            full=full,
            storage=storage or client.default_storage,
        )
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid, node=node, timeout=timeout, poll_interval=poll_interval
            )
        return result

    @server.tool("proxmox-create-vm")
    async def proxmox_create_vm(
        node: Optional[str] = None,
        vmid: int = 0,
        name: str = "",
        cores: int = 2,
        memory_mb: int = 2048,
        disk_gb: int = 20,
        storage: Optional[str] = None,
        bridge: Optional[str] = None,
        iso: Optional[str] = None,
        boot_order: Optional[str] = None,
        dry_run: bool = False,
        wait: bool = False,
        timeout: int = 900,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        client = get_client()
        node_id = node or client.default_node
        if not node_id:
            raise ValueError("node is required (or set PROXMOX_DEFAULT_NODE)")
        if vmid <= 0 or not name:
            raise ValueError("vmid > 0 and non-empty name are required")
        if dry_run:
            return {
                "dry_run": True,
                "action": "create-vm",
                "params": {
                    "node": node_id,
                    "vmid": vmid,
                    "name": name,
                    "cores": cores,
                    "memory_mb": memory_mb,
                    "disk_gb": disk_gb,
                    "storage": storage or client.default_storage,
                    "bridge": bridge or client.default_bridge,
                    "iso": iso,
                    "boot_order": boot_order,
                },
            }
        upid = client.create_vm(
            node=node_id,
            vmid=vmid,
            name=name,
            cores=cores,
            memory_mb=memory_mb,
            disk_gb=disk_gb,
            storage=storage or client.default_storage,
            bridge=bridge or client.default_bridge,
            iso=iso,
            boot_order=boot_order,
        )
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid, node=node_id, timeout=timeout, poll_interval=poll_interval
            )
        return result

    @server.tool("proxmox-delete-vm", annotations=DATA_LOSS_TOOL_ANNOTATIONS)
    async def proxmox_delete_vm(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        purge: bool = True,
        dry_run: bool = False,
        wait: bool = False,
        timeout: int = 600,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        """Permanently delete a VM and optionally purge its owned resources."""
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        if dry_run:
            return {
                "dry_run": True,
                "action": "delete-vm",
                "params": {"node": vm_node, "vmid": vm_vmid, "purge": purge},
            }
        upid = client.delete_vm(vm_node, vm_vmid, purge=purge)
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid, node=vm_node, timeout=timeout, poll_interval=poll_interval
            )
        return result

    @server.tool("proxmox-start-vm")
    async def proxmox_start_vm(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        wait: bool = False,
        timeout: int = 300,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        upid = client.start_vm(vm_node, vm_vmid)
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid, node=vm_node, timeout=timeout, poll_interval=poll_interval
            )
        return result

    @server.tool("proxmox-stop-vm")
    async def proxmox_stop_vm(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        overrule_shutdown: bool = False,
        hard: bool = False,
        timeout: Optional[int] = None,
        wait: bool = False,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        """Immediately stop a VM; `overrule_shutdown=true` cancels an in-progress shutdown task first. `hard` is a deprecated alias."""
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        upid = client.stop_vm(
            vm_node,
            vm_vmid,
            overrule_shutdown=overrule_shutdown or hard,
            timeout=timeout,
        )
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid,
                node=vm_node,
                timeout=timeout or 600,
                poll_interval=poll_interval,
            )
        return result

    @server.tool("proxmox-reboot-vm")
    async def proxmox_reboot_vm(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        upid = client.reboot_vm(vm_node, vm_vmid)
        return {"upid": upid}

    @server.tool("proxmox-shutdown-vm")
    async def proxmox_shutdown_vm(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        timeout: Optional[int] = None,
        wait: bool = False,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        upid = client.shutdown_vm(vm_node, vm_vmid, timeout=timeout)
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid,
                node=vm_node,
                timeout=timeout or 600,
                poll_interval=poll_interval,
            )
        return result

    @server.tool("proxmox-migrate-vm")
    async def proxmox_migrate_vm(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        target_node: str = "",
        live: bool = True,
        wait: bool = True,
        timeout: int = 1800,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        if not target_node:
            raise ValueError("target_node is required")
        upid = client.migrate_vm(vm_node, vm_vmid, target_node=target_node, online=live)
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid, node=vm_node, timeout=timeout, poll_interval=poll_interval
            )
        return result

    @server.tool("proxmox-resize-vm-disk")
    async def proxmox_resize_vm_disk(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        disk: str = "scsi0",
        grow_gb: int = 0,
        dry_run: bool = False,
        wait: bool = True,
        timeout: int = 900,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        if grow_gb <= 0:
            raise ValueError("grow_gb must be > 0")
        if dry_run:
            return {
                "dry_run": True,
                "action": "resize",
                "params": {
                    "node": vm_node,
                    "vmid": vm_vmid,
                    "disk": disk,
                    "grow": grow_gb,
                },
            }
        upid = client.resize_vm_disk(vm_node, vm_vmid, disk=disk, size_gb=grow_gb)
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid, node=vm_node, timeout=timeout, poll_interval=poll_interval
            )
        return result

    @server.tool("proxmox-configure-vm")
    async def proxmox_configure_vm(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        params: Optional[Dict[str, Any]] = None,
        dry_run: bool = False,
        wait: bool = False,
        timeout: int = 600,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        client = get_client()
        if not params:
            raise ValueError(
                "params is required and must contain whitelisted config keys"
            )
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        if dry_run:
            return {
                "dry_run": True,
                "action": "configure",
                "params": {"node": vm_node, "vmid": vm_vmid, "config": params},
            }
        result = client.configure_vm(vm_node, vm_vmid, params)
        if wait and "upid" in result:
            result["status"] = client.wait_task(
                result["upid"],
                node=vm_node,
                timeout=timeout,
                poll_interval=poll_interval,
            )
        return result

    @server.tool("proxmox-create-lxc")
    async def proxmox_create_lxc(
        node: Optional[str] = None,
        vmid: int = 0,
        hostname: str = "",
        ostemplate: str = "",
        cores: int = 2,
        memory_mb: int = 1024,
        rootfs_gb: int = 8,
        storage: Optional[str] = None,
        bridge: Optional[str] = None,
        net_ip: Optional[str] = None,
        dry_run: bool = False,
        wait: bool = True,
        timeout: int = 900,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        client = get_client()
        node_id = node or client.default_node
        if not node_id:
            raise ValueError("node is required (or set PROXMOX_DEFAULT_NODE)")
        if vmid <= 0 or not hostname or not ostemplate:
            raise ValueError("vmid, hostname, ostemplate are required")
        if dry_run:
            return {
                "dry_run": True,
                "action": "create-lxc",
                "params": {
                    "node": node_id,
                    "vmid": vmid,
                    "hostname": hostname,
                    "ostemplate": ostemplate,
                    "cores": cores,
                    "memory_mb": memory_mb,
                    "rootfs_gb": rootfs_gb,
                    "storage": storage or client.default_storage,
                    "bridge": bridge or client.default_bridge,
                    "net_ip": net_ip or "dhcp",
                },
            }
        upid = client.create_lxc(
            node=node_id,
            vmid=vmid,
            hostname=hostname,
            ostemplate=ostemplate,
            cores=cores,
            memory_mb=memory_mb,
            rootfs_gb=rootfs_gb,
            storage=storage or client.default_storage,
            bridge=bridge or client.default_bridge,
            net_ip=net_ip,
        )
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid, node=node_id, timeout=timeout, poll_interval=poll_interval
            )
        return result

    @server.tool("proxmox-delete-lxc", annotations=DATA_LOSS_TOOL_ANNOTATIONS)
    async def proxmox_delete_lxc(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        purge: bool = True,
        dry_run: bool = False,
        wait: bool = False,
        timeout: int = 600,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        """Permanently delete an LXC container and optionally purge its owned resources."""
        client = get_client()
        ct_vmid, ct_node, _ = client.resolve_lxc(vmid=vmid, name=name, node=node)
        if dry_run:
            return {
                "dry_run": True,
                "action": "delete-lxc",
                "params": {"node": ct_node, "vmid": ct_vmid, "purge": purge},
            }
        upid = client.delete_lxc(ct_node, ct_vmid, purge=purge)
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid, node=ct_node, timeout=timeout, poll_interval=poll_interval
            )
        return result

    @server.tool("proxmox-start-lxc")
    async def proxmox_start_lxc(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        wait: bool = False,
        timeout: int = 300,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        client = get_client()
        ct_vmid, ct_node, _ = client.resolve_lxc(vmid=vmid, name=name, node=node)
        upid = client.start_lxc(ct_node, ct_vmid)
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid, node=ct_node, timeout=timeout, poll_interval=poll_interval
            )
        return result

    @server.tool("proxmox-stop-lxc")
    async def proxmox_stop_lxc(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        timeout: Optional[int] = None,
        wait: bool = False,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        client = get_client()
        ct_vmid, ct_node, _ = client.resolve_lxc(vmid=vmid, name=name, node=node)
        upid = client.stop_lxc(ct_node, ct_vmid, timeout=timeout)
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid,
                node=ct_node,
                timeout=timeout or 600,
                poll_interval=poll_interval,
            )
        return result

    @server.tool("proxmox-configure-lxc")
    async def proxmox_configure_lxc(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        params: Optional[Dict[str, Any]] = None,
        dry_run: bool = False,
        wait: bool = False,
        timeout: int = 600,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        client = get_client()
        if not params:
            raise ValueError(
                "params is required and must contain allowed LXC config keys"
            )
        ct_vmid, ct_node, _ = client.resolve_lxc(vmid=vmid, name=name, node=node)
        if dry_run:
            return {
                "dry_run": True,
                "action": "configure-lxc",
                "params": {"node": ct_node, "vmid": ct_vmid, "config": params},
            }
        result = client.configure_lxc(ct_node, ct_vmid, params)
        if wait and "upid" in result:
            result["status"] = client.wait_task(
                result["upid"],
                node=ct_node,
                timeout=timeout,
                poll_interval=poll_interval,
            )
        return result

    @server.tool("proxmox-cloudinit-set")
    async def proxmox_cloudinit_set(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        ipconfig0: Optional[str] = None,
        sshkeys: Optional[str] = None,
        ciuser: Optional[str] = None,
        cipassword: Optional[str] = None,
        cicustom: Optional[str] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        params: Dict[str, Any] = {}
        if ipconfig0 is not None:
            params["ipconfig0"] = ipconfig0
        if sshkeys is not None:
            params["sshkeys"] = sshkeys
        if ciuser is not None:
            params["ciuser"] = ciuser
        if cipassword is not None:
            params["cipassword"] = cipassword
        if cicustom is not None:
            params["cicustom"] = cicustom
        if not params:
            raise ValueError(
                "Provide at least one of: ipconfig0, sshkeys, ciuser, cipassword, cicustom"
            )
        if dry_run:
            return {
                "dry_run": True,
                "action": "cloudinit-set",
                "params": {
                    "node": vm_node,
                    "vmid": vm_vmid,
                    **params,
                    **({"cipassword": "***"} if "cipassword" in params else {}),
                },
            }
        return client.cloudinit_set(vm_node, vm_vmid, params)

    @server.tool("proxmox-vm-nic-add")
    async def proxmox_vm_nic_add(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        bridge: Optional[str] = None,
        model: str = "virtio",
        vlan: Optional[int] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        bridge_id = bridge or client.default_bridge
        if not bridge_id:
            raise ValueError("bridge is required (or set PROXMOX_DEFAULT_BRIDGE)")
        if dry_run:
            return {
                "dry_run": True,
                "action": "vm-nic-add",
                "params": {
                    "node": vm_node,
                    "vmid": vm_vmid,
                    "bridge": bridge_id,
                    "model": model,
                    "vlan": vlan,
                },
            }
        return client.vm_nic_add(
            vm_node, vm_vmid, bridge=bridge_id, model=model, vlan=vlan
        )

    @server.tool("proxmox-vm-nic-remove")
    async def proxmox_vm_nic_remove(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        slot: int = 0,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        if dry_run:
            return {
                "dry_run": True,
                "action": "vm-nic-remove",
                "params": {"node": vm_node, "vmid": vm_vmid, "slot": slot},
            }
        return client.vm_nic_remove(vm_node, vm_vmid, slot=slot)

    @server.tool("proxmox-host-usb-list")
    async def proxmox_host_usb_list(node: str) -> List[Dict[str, Any]]:
        """List USB devices visible on a Proxmox host."""
        return get_client().list_host_usb(node)

    @server.tool("proxmox-cluster-usb-mappings")
    async def proxmox_cluster_usb_mappings() -> List[Dict[str, Any]]:
        """List cluster-wide USB device mappings (Proxmox 8+)."""
        return get_client().list_cluster_usb_mappings()

    @server.tool("proxmox-vm-usb-list")
    async def proxmox_vm_usb_list(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
    ) -> Dict[str, Any]:
        """List USB passthrough entries (usbN=) configured on a VM."""
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        return {
            "vmid": vm_vmid,
            "node": vm_node,
            "devices": client.list_vm_usb(vm_node, vm_vmid),
        }

    @server.tool("proxmox-vm-usb-add")
    async def proxmox_vm_usb_add(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        host: Optional[str] = None,
        mapping: Optional[str] = None,
        spice: bool = False,
        usb3: bool = False,
        slot: Optional[int] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Attach a USB device to a VM. Provide exactly one of: host="VID:PID" (e.g. "0951:1666"), host="<bus>-<port>" (e.g. "1-2"), mapping="<cluster-map-name>", or spice=true. Hot-pluggable on a running VM."""
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        if dry_run:
            return {
                "dry_run": True,
                "action": "vm-usb-add",
                "params": {
                    "node": vm_node,
                    "vmid": vm_vmid,
                    "host": host,
                    "mapping": mapping,
                    "spice": spice,
                    "usb3": usb3,
                    "slot": slot,
                },
            }
        return client.vm_usb_add(
            vm_node,
            vm_vmid,
            host=host,
            mapping=mapping,
            spice=spice,
            usb3=usb3,
            slot=slot,
        )

    @server.tool("proxmox-vm-usb-remove")
    async def proxmox_vm_usb_remove(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        slot: int = 0,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Detach a USB device from a VM by slot index. Hot-pluggable on a running VM."""
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        if dry_run:
            return {
                "dry_run": True,
                "action": "vm-usb-remove",
                "params": {"node": vm_node, "vmid": vm_vmid, "slot": slot},
            }
        return client.vm_usb_remove(vm_node, vm_vmid, slot=slot)

    @server.tool("proxmox-host-pci-list")
    async def proxmox_host_pci_list(node: str) -> List[Dict[str, Any]]:
        """List PCI devices visible on a Proxmox host."""
        return get_client().list_host_pci(node)

    @server.tool("proxmox-cluster-pci-mappings")
    async def proxmox_cluster_pci_mappings() -> List[Dict[str, Any]]:
        """List cluster-wide PCI device mappings (Proxmox 8+)."""
        return get_client().list_cluster_pci_mappings()

    @server.tool("proxmox-vm-pci-list")
    async def proxmox_vm_pci_list(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
    ) -> Dict[str, Any]:
        """List PCI passthrough entries (hostpciN=) configured on a VM."""
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        return {
            "vmid": vm_vmid,
            "node": vm_node,
            "devices": client.list_vm_pci(vm_node, vm_vmid),
        }

    @server.tool("proxmox-vm-pci-add")
    async def proxmox_vm_pci_add(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        host: Optional[str] = None,
        mapping: Optional[str] = None,
        pcie: bool = False,
        rombar: Optional[bool] = None,
        x_vga: bool = False,
        mdev: Optional[str] = None,
        romfile: Optional[str] = None,
        slot: Optional[int] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Attach a PCI device to a VM. Provide exactly one of host="[DDDD:]BB:DD.F" (e.g. "0000:01:00.0") or mapping="<cluster-map-name>". PCI passthrough is NOT hot-pluggable — if the VM is running, config persists but takes effect on next start (requires_restart=true in response)."""
        client = get_client()
        vm_vmid, vm_node, res = client.resolve_vm(vmid=vmid, name=name, node=node)
        running = str(res.get("status", "")).lower() == "running"
        if dry_run:
            return {
                "dry_run": True,
                "action": "vm-pci-add",
                "requires_restart": running,
                "params": {
                    "node": vm_node,
                    "vmid": vm_vmid,
                    "host": host,
                    "mapping": mapping,
                    "pcie": pcie,
                    "rombar": rombar,
                    "x_vga": x_vga,
                    "mdev": mdev,
                    "romfile": romfile,
                    "slot": slot,
                },
            }
        result = client.vm_pci_add(
            vm_node,
            vm_vmid,
            host=host,
            mapping=mapping,
            pcie=pcie,
            rombar=rombar,
            x_vga=x_vga,
            mdev=mdev,
            romfile=romfile,
            slot=slot,
        )
        result["requires_restart"] = running
        return result

    @server.tool("proxmox-vm-pci-remove")
    async def proxmox_vm_pci_remove(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        slot: int = 0,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Detach a PCI device from a VM by slot index. NOT hot-pluggable — if the VM is running, removal takes effect on next start (requires_restart=true in response)."""
        client = get_client()
        vm_vmid, vm_node, res = client.resolve_vm(vmid=vmid, name=name, node=node)
        running = str(res.get("status", "")).lower() == "running"
        if dry_run:
            return {
                "dry_run": True,
                "action": "vm-pci-remove",
                "requires_restart": running,
                "params": {"node": vm_node, "vmid": vm_vmid, "slot": slot},
            }
        result = client.vm_pci_remove(vm_node, vm_vmid, slot=slot)
        result["requires_restart"] = running
        return result

    @server.tool("proxmox-vm-firewall-get")
    async def proxmox_vm_firewall_get(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        return client.vm_firewall_get(vm_node, vm_vmid)

    @server.tool("proxmox-vm-firewall-set")
    async def proxmox_vm_firewall_set(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        enable: Optional[bool] = None,
        rules: Optional[List[Dict[str, Any]]] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        if enable is None and not rules:
            raise ValueError("Provide enable and/or rules")
        if dry_run:
            return {
                "dry_run": True,
                "action": "vm-firewall-set",
                "params": {
                    "node": vm_node,
                    "vmid": vm_vmid,
                    "enable": enable,
                    "rules": rules or [],
                },
            }
        return client.vm_firewall_set(vm_node, vm_vmid, enable=enable, rules=rules)

    @server.tool("proxmox-vm-disk-list")
    async def proxmox_vm_disk_list(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        return {
            "vmid": vm_vmid,
            "node": vm_node,
            "disks": client.list_vm_disks(vm_node, vm_vmid),
            "unused_disks": client.list_vm_unused_disks(vm_node, vm_vmid),
        }

    @server.tool("proxmox-vm-disk-add")
    async def proxmox_vm_disk_add(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        interface: str = "scsi",
        slot: Optional[int] = None,
        storage: Optional[str] = None,
        size_gb: Optional[int] = None,
        volume: Optional[str] = None,
        format: Optional[str] = None,
        ssd: bool = False,
        cache: Optional[str] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        if dry_run:
            return {
                "dry_run": True,
                "action": "vm-disk-add",
                "params": {
                    "node": vm_node,
                    "vmid": vm_vmid,
                    "interface": interface,
                    "slot": slot,
                    "storage": storage,
                    "size_gb": size_gb,
                    "volume": volume,
                    "format": format,
                    "ssd": ssd,
                    "cache": cache,
                },
            }
        return client.add_vm_disk(
            vm_node,
            vm_vmid,
            interface=interface,
            slot=slot,
            storage=storage,
            size_gb=size_gb,
            volume=volume,
            format=format,
            ssd=ssd,
            cache=cache,
        )

    @server.tool(
        "proxmox-vm-disk-remove",
        meta=conditional_data_loss_meta(
            "mode='delete-volume' permanently deletes the backing volume.",
            parameter="mode",
            values=["delete-volume"],
        ),
    )
    async def proxmox_vm_disk_remove(
        device: str,
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        mode: str = "detach",
        dry_run: bool = False,
        wait: bool = False,
        timeout: int = 600,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        """Detach a disk, or permanently delete its backing volume with `mode="delete-volume"`."""
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        if mode not in {"detach", "delete-volume"}:
            raise ValueError("mode must be 'detach' or 'delete-volume'")
        if dry_run:
            return {
                "dry_run": True,
                "action": "vm-disk-remove",
                "params": {
                    "node": vm_node,
                    "vmid": vm_vmid,
                    "device": device,
                    "mode": mode,
                },
            }
        if mode == "detach":
            result = client.detach_vm_disk(vm_node, vm_vmid, device=device)
            if wait:
                result["status"] = client.wait_task(
                    result["upid"],
                    node=vm_node,
                    timeout=timeout,
                    poll_interval=poll_interval,
                )
            return result

        result = client.delete_vm_disk_volume(
            vm_node,
            vm_vmid,
            device=device,
            timeout=timeout,
            poll_interval=poll_interval,
        )
        if wait and "delete_upid" in result:
            result["status"] = client.wait_task(
                result["delete_upid"],
                node=vm_node,
                timeout=timeout,
                poll_interval=poll_interval,
            )
        return result

    @server.tool("proxmox-upload-iso")
    async def proxmox_upload_iso(
        node: Optional[str] = None,
        storage: Optional[str] = None,
        file_path: str = "",
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        client = get_client()
        node_id = node or client.default_node
        storage_id = storage or client.default_storage
        if not node_id or not storage_id:
            raise ValueError("node and storage are required (or set defaults)")
        if not os.path.isfile(file_path):
            raise ValueError(f"file not found: {file_path}")
        if dry_run:
            return {
                "dry_run": True,
                "action": "upload-iso",
                "params": {
                    "node": node_id,
                    "storage": storage_id,
                    "file_path": file_path,
                },
            }
        upid = client.upload_iso(node_id, storage_id, file_path)
        return {"upid": upid}

    @server.tool("proxmox-upload-template")
    async def proxmox_upload_template(
        node: Optional[str] = None,
        storage: Optional[str] = None,
        file_path: str = "",
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        client = get_client()
        node_id = node or client.default_node
        storage_id = storage or client.default_storage
        if not node_id or not storage_id:
            raise ValueError("node and storage are required (or set defaults)")
        if not os.path.isfile(file_path):
            raise ValueError(f"file not found: {file_path}")
        if dry_run:
            return {
                "dry_run": True,
                "action": "upload-template",
                "params": {
                    "node": node_id,
                    "storage": storage_id,
                    "file_path": file_path,
                },
            }
        upid = client.upload_template(node_id, storage_id, file_path)
        return {"upid": upid}

    @server.tool("proxmox-template-vm")
    async def proxmox_template_vm(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = client.resolve_vm(vmid=vmid, name=name, node=node)
        if dry_run:
            return {
                "dry_run": True,
                "action": "template-vm",
                "params": {"node": vm_node, "vmid": vm_vmid},
            }
        upid = client.template_vm(vm_node, vm_vmid)
        return {"upid": upid}

    @server.tool("proxmox-list-snapshots")
    async def proxmox_list_snapshots(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        guest_type: str = "qemu",
    ) -> List[Dict[str, Any]]:
        client = get_client()
        vm_vmid, vm_node, _ = _resolve_guest(client, guest_type, vmid, name, node)
        return client.list_snapshots(vm_node, vm_vmid, guest_type)

    @server.tool("proxmox-create-snapshot")
    async def proxmox_create_snapshot(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        guest_type: str = "qemu",
        snapname: str = "",
        description: Optional[str] = None,
        vmstate: bool = False,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = _resolve_guest(client, guest_type, vmid, name, node)
        if not snapname:
            raise ValueError("snapname is required")
        if dry_run:
            return {
                "dry_run": True,
                "action": "create-snapshot",
                "params": {
                    "node": vm_node,
                    "vmid": vm_vmid,
                    "snapname": snapname,
                    "description": description,
                    **({"vmstate": vmstate} if guest_type == "qemu" else {}),
                },
            }
        upid = client.create_snapshot(
            vm_node,
            vm_vmid,
            name=snapname,
            description=description,
            vmstate=vmstate,
            guest_type=guest_type,
        )
        return {"upid": upid}

    @server.tool("proxmox-delete-snapshot", annotations=DATA_LOSS_TOOL_ANNOTATIONS)
    async def proxmox_delete_snapshot(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        guest_type: str = "qemu",
        snapname: str = "",
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Permanently delete a snapshot and its recoverable point-in-time state."""
        client = get_client()
        vm_vmid, vm_node, _ = _resolve_guest(client, guest_type, vmid, name, node)
        if not snapname:
            raise ValueError("snapname is required")
        if dry_run:
            return {
                "dry_run": True,
                "action": "delete-snapshot",
                "params": {"node": vm_node, "vmid": vm_vmid, "snapname": snapname},
            }
        upid = client.delete_snapshot(
            vm_node, vm_vmid, name=snapname, guest_type=guest_type
        )
        return {"upid": upid}

    @server.tool(
        "proxmox-rollback-snapshot",
        annotations=DATA_LOSS_TOOL_ANNOTATIONS,
    )
    async def proxmox_rollback_snapshot(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        guest_type: str = "qemu",
        snapname: str = "",
        dry_run: bool = False,
        wait: bool = True,
        timeout: int = 900,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        """Roll back to a snapshot and discard guest state created after that snapshot."""
        client = get_client()
        vm_vmid, vm_node, _ = _resolve_guest(client, guest_type, vmid, name, node)
        if not snapname:
            raise ValueError("snapname is required")
        if dry_run:
            return {
                "dry_run": True,
                "action": "rollback-snapshot",
                "params": {"node": vm_node, "vmid": vm_vmid, "snapname": snapname},
            }
        upid = client.rollback_snapshot(
            vm_node, vm_vmid, name=snapname, guest_type=guest_type
        )
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid, node=vm_node, timeout=timeout, poll_interval=poll_interval
            )
        return result

    @server.tool("proxmox-backup-vm")
    async def proxmox_backup_vm(
        vmid: Optional[int] = None,
        name: Optional[str] = None,
        node: Optional[str] = None,
        guest_type: str = "qemu",
        mode: str = "snapshot",
        compress: str = "zstd",
        storage: Optional[str] = None,
        dry_run: bool = False,
        wait: bool = True,
        timeout: int = 3600,
        poll_interval: float = 5.0,
    ) -> Dict[str, Any]:
        client = get_client()
        vm_vmid, vm_node, _ = _resolve_guest(client, guest_type, vmid, name, node)
        if dry_run:
            return {
                "dry_run": True,
                "action": "backup-vm",
                "params": {
                    "node": vm_node,
                    "vmid": vm_vmid,
                    "mode": mode,
                    "compress": compress,
                    "storage": storage,
                },
            }
        upid = client.backup_vm(
            vm_node,
            vm_vmid,
            mode=mode,
            compress=compress,
            storage=storage or client.default_storage,
        )
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid, node=vm_node, timeout=timeout, poll_interval=poll_interval
            )
        return result

    @server.tool(
        "proxmox-restore-vm",
        meta=conditional_data_loss_meta(
            "force=true can overwrite existing VM state at the target VMID.",
            parameter="force",
            values=[True],
        ),
    )
    async def proxmox_restore_vm(
        node: Optional[str] = None,
        guest_type: str = "qemu",
        vmid: int = 0,
        archive: str = "",
        storage: Optional[str] = None,
        force: bool = False,
        dry_run: bool = False,
        wait: bool = True,
        timeout: int = 3600,
        poll_interval: float = 5.0,
    ) -> Dict[str, Any]:
        """Restore a backup archive into a VMID; `force=true` can overwrite existing VM state."""
        client = get_client()
        node_id = node or client.default_node
        if not node_id:
            raise ValueError("node is required (or set PROXMOX_DEFAULT_NODE)")
        if guest_type not in ("qemu", "lxc"):
            raise ValueError("guest_type must be 'qemu' or 'lxc'")
        if vmid <= 0 or not archive:
            raise ValueError("vmid and archive are required")
        if dry_run:
            return {
                "dry_run": True,
                "action": "restore-vm",
                "params": {
                    "node": node_id,
                    "vmid": vmid,
                    "archive": archive,
                    "storage": storage,
                    "force": force,
                    "guest_type": guest_type,
                },
            }
        upid = client.restore_vm(
            node_id,
            vmid,
            archive=archive,
            storage=storage or client.default_storage,
            force=force,
            guest_type=guest_type,
        )
        result: Dict[str, Any] = {"upid": upid}
        if wait:
            result["status"] = client.wait_task(
                upid, node=node_id, timeout=timeout, poll_interval=poll_interval
            )
        return result
