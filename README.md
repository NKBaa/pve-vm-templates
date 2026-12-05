# PVE VM Templates

用于 `idc-finance-clone` 节点「从 GitHub 仓库导入模板」的定制化 Proxmox VE 虚拟机模板仓库。

## 推荐使用方式（GitHub Release 资产）

由于虚拟机模板镜像通常大于 100 MB，建议通过 **GitHub Releases** 上传模板文件（单文件最大支持 2 GB）：

1. 在 PVE 宿主机将已预装 `cloud-init`、`qemu-guest-agent` 并配置好 `root` 密码登录的虚拟机转换为模板后，执行备份导出：
   ```bash
   vzdump <VMID> --mode stop --compress zstd --dumpdir /var/lib/vz/dump
   ```
   会生成类似 `vzdump-qemu-9001-xxxx.vma.zst` 的文件（也支持直接上传 `.qcow2` / `.img` 磁盘镜像）。
2. 在本仓库创建 Release（例如 `v1.0.0`），将 `.vma.zst` 或 `.qcow2` 作为 Release 资产上传。
3. （可选）同时维护仓库根目录的 `templates.json`，用于补充系统别名（`alias`）、推荐默认 VMID、OS 类型与说明；若不上传 `templates.json`，控制端也会自动读取 Release 资产列表。

## `templates.json` 格式说明

```json
{
  "version": 1,
  "templates": [
    {
      "id": "ubuntu-22.04-root",
      "name": "Ubuntu 22.04 LTS (Root + Cloud-Init)",
      "alias": "Ubuntu-22.04",
      "format": "vma.zst",
      "ostype": "l26",
      "filename": "ubuntu-22.04-root.vma.zst",
      "url": "https://github.com/NKBaa/pve-vm-templates/releases/download/v1.0.0/ubuntu-22.04-root.vma.zst",
      "description": "预装 qemu-guest-agent 与 cloud-init，默认启用 root 密码登录",
      "recommendedVmid": 9001
    }
  ]
}
```
