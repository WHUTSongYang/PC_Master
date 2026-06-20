"""MCP Server：查询本机电脑硬件配置详情。

通过 Windows WMI 接口获取 CPU、GPU、内存、存储、主板等信息，
暴露为 MCP 工具供 LLM 调用。

工具列表：
  get_system_overview  — 系统概览（OS、主机名、制造商）
  get_cpu_info         — CPU 详情
  get_gpu_info         — GPU 详情
  get_memory_info      — 内存详情（含 DDR 类型推断）
  get_storage_info     — 存储详情
  get_motherboard_info — 主板 + BIOS 详情
  get_full_pc_config   — 全量配置汇总

启动方式：
  python -m mcp_server.pc_spec_server     # stdio 传输（VS Code / Claude Code）
"""
from __future__ import annotations

import logging
import platform
from typing import Any

from mcp.server.fastmcp import FastMCP

logger = logging.getLogger(__name__)

mcp = FastMCP("pc-spec")

# ── WMI 懒加载 ──────────────────────────────────────────────────────────────

_wmi_conn: Any = None


def _get_wmi() -> Any:
    global _wmi_conn
    if _wmi_conn is None:
        try:
            import wmi
            _wmi_conn = wmi.WMI()
        except Exception as exc:
            logger.error("WMI 连接失败: %s", exc)
            raise
    return _wmi_conn


# ── 内存类型映射 ─────────────────────────────────────────────────────────────

MEMORY_TYPE_MAP: dict[int, str] = {
    20: "DDR",
    21: "DDR2",
    24: "DDR3",
    26: "DDR4",
    27: "DDR5",
    34: "DDR5",
}


def _infer_memory_type(smbios_type: int | None, speed: int | None) -> str:
    """根据 SMBIOSMemoryType 和 Speed 推断内存类型。

    部分 Windows 11 系统 SMBIOSMemoryType 返回 0 或 None，
    此时用频率降级推断。
    """
    if smbios_type and smbios_type in MEMORY_TYPE_MAP:
        return MEMORY_TYPE_MAP[smbios_type]
    # 降级：按频率推断
    if speed:
        if speed >= 4800:
            return "Likely DDR5"
        if speed >= 2133:
            return "Likely DDR4"
    return "Unknown"


# ── 工具函数 ─────────────────────────────────────────────────────────────────
@mcp.tool()
def get_system_overview() -> dict[str, Any]:
    """获取系统概览：操作系统版本、主机名、电脑制造商和型号。"""
    try:
        c = _get_wmi()
        os_info = c.Win32_OperatingSystem()[0]
        cs_info = c.Win32_ComputerSystem()[0]
        return {
            "os_name": os_info.Caption or "",
            "os_version": os_info.Version or "",
            "os_build": os_info.BuildNumber or "",
            "hostname": cs_info.Name or platform.node(),
            "manufacturer": cs_info.Manufacturer or "",
            "model": cs_info.Model or "",
            "total_memory_kb": int(os_info.TotalVisibleMemorySize or 0),
        }
    except Exception as exc:
        return {"error": str(exc)}


@mcp.tool()
def get_cpu_info() -> dict[str, Any]:
    """获取 CPU 详情：名称、核心数、线程数、主频、架构。"""
    try:
        c = _get_wmi()
        proc = c.Win32_Processor()[0]
        arch_map = {0: "x86", 5: "ARM", 9: "x64", 12: "ARM64"}
        return {
            "name": proc.Name or "",
            "cores": int(proc.NumberOfCores or 0),
            "threads": int(proc.NumberOfLogicalProcessors or 0),
            "max_clock_mhz": int(proc.MaxClockSpeed or 0),
            "current_clock_mhz": int(proc.CurrentClockSpeed or 0),
            "architecture": arch_map.get(proc.Architecture, f"Unknown({proc.Architecture})"),
            "processor_id": proc.ProcessorId or "",
            "manufacturer": proc.Manufacturer or "",
        }
    except Exception as exc:
        return {"error": str(exc)}

@mcp.tool()
def get_gpu_info() -> list[dict[str, Any]]:
    """获取 GPU 详情：名称、驱动版本、当前分辨率。自动过滤虚拟显示驱动。

    注意：vram_mb 仅取 WMI 正值，大显存 GPU (>4GB) 因 WMI 32位溢出会返回 0。
    """
    try:
        c = _get_wmi()
        results = []
        for gpu in c.Win32_VideoController():
            name = (gpu.Name or "").strip()
            # 过滤虚拟/远程显示驱动
            virtual_keywords = [
                "OrayIddDriver", "GameViewer", "Todesk",
                "Virtual Display", "Virtual Adapter", "Remote Display",
                "Sunshine", "Parsec", "IDD",
            ]
            if any(k.lower() in name.lower() for k in virtual_keywords):
                continue

            vram_mb = 0
            if gpu.AdapterRAM:
                raw = int(gpu.AdapterRAM)
                if raw > 0:
                    vram_mb = raw // (1024 * 1024)

            results.append({
                "name": name,
                "vram_mb": vram_mb,
                "driver_version": gpu.DriverVersion or "",
                "driver_date": str(gpu.DriverDate or ""),
                "video_processor": gpu.VideoProcessor or "",
                "current_resolution": (
                    f"{gpu.CurrentHorizontalResolution}x{gpu.CurrentVerticalResolution}"
                    if gpu.CurrentHorizontalResolution and gpu.CurrentVerticalResolution
                    else ""
                ),
                "adapter_compatibility": gpu.AdapterCompatibility or "",
            })
        return results
    except Exception as exc:
        return [{"error": str(exc)}]


def _nvidia_smi_vram(gpu_name: str) -> int:
    """用 nvidia-smi 查询 NVIDIA GPU 显存，返回 MB。"""
    import subprocess
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            timeout=5, text=True,
        ).strip()
        for line in out.splitlines():
            parts = line.split(",", 1)
            if len(parts) == 2 and parts[0].strip() == gpu_name:
                return int(parts[1].strip())
    except Exception:
        pass
    return 0


def _ps_gpu_vram(gpu_name: str) -> int:
    """用 PowerShell Get-CimInstance 查询 GPU 显存，返回 MB。"""
    import subprocess
    try:
        ps_cmd = (
            f'(Get-CimInstance Win32_VideoController | '
            f'Where-Object Name -eq \'{gpu_name}\').AdapterRAM'
        )
        ps_out = subprocess.check_output(
            ["powershell", "-Command", ps_cmd],
            timeout=5, text=True,
        ).strip()
        raw_vram = int(ps_out) if ps_out else 0
        return raw_vram // (1024 * 1024) if raw_vram > 0 else 0
    except Exception:
        return 0

@mcp.tool()
def get_memory_info() -> dict[str, Any]:
    """获取内存详情：总容量(GB)、频率(MHz)、类型(DDR4/DDR5)、各插槽信息。"""
    try:
        c = _get_wmi()
        sticks = []
        total_bytes = 0
        for mem in c.Win32_PhysicalMemory():
            capacity_gb = int(mem.Capacity or 0) / (1024 ** 3)
            speed = int(mem.Speed or 0)
            smbios = mem.SMBIOSMemoryType
            smbios_val = int(smbios) if smbios is not None else 0
            mem_type = _infer_memory_type(smbios_val, speed)

            sticks.append({
                "capacity_gb": round(capacity_gb, 1),
                "speed_mhz": speed,
                "type": mem_type,
                "manufacturer": mem.Manufacturer or "",
                "part_number": mem.PartNumber or "",
                "device_locator": mem.DeviceLocator or "",
            })
            total_bytes += int(mem.Capacity or 0)

        total_gb = round(total_bytes / (1024 ** 3), 1)

        # 推断统一内存类型
        common_type = ""
        if sticks:
            types = [s["type"] for s in sticks]
            non_unknown = [t for t in types if "Unknown" not in t and "Likely" not in t]
            common_type = non_unknown[0] if non_unknown else (types[0] if types else "Unknown")

        return {
            "total_gb": total_gb,
            "type": common_type,
            "stick_count": len(sticks),
            "sticks": sticks,
        }
    except Exception as exc:
        return {"error": str(exc)}

@mcp.tool()
def get_storage_info() -> list[dict[str, Any]]:
    """获取存储详情：各磁盘型号、容量(GB)、类型(SSD/HDD)、分区信息。"""
    try:
        c = _get_wmi()
        disks = []
        for drive in c.Win32_DiskDrive():
            size_gb = round(int(drive.Size or 0) / (1024 ** 3), 1)
            media = str(drive.MediaType or "")
            is_ssd = "SSD" in media.upper() or "Fixed" in media and size_gb < 2000

            # 查找对应分区
            partitions = []
            try:
                for part in c.Win32_LogicalDisk():
                    if part.DriveType == 3:  # Local disk
                        part_size_gb = round(int(part.Size or 0) / (1024 ** 3), 1)
                        free_gb = round(int(part.FreeSpace or 0) / (1024 ** 3), 1)
                        partitions.append({
                            "letter": part.DeviceID or "",
                            "label": part.VolumeName or "",
                            "size_gb": part_size_gb,
                            "free_gb": free_gb,
                            "filesystem": part.FileSystem or "",
                        })
            except Exception:
                pass

            disks.append({
                "model": drive.Model or "",
                "size_gb": size_gb,
                "media_type": media,
                "is_ssd": is_ssd,
                "interface_type": drive.InterfaceType or "",
                "partitions": partitions,
            })
        return disks
    except Exception as exc:
        return [{"error": str(exc)}]

@mcp.tool()
def get_motherboard_info() -> dict[str, Any]:
    """获取主板和 BIOS 详情：制造商、产品名、BIOS 版本和日期。"""
    try:
        c = _get_wmi()
        board = c.Win32_BaseBoard()[0]
        bios = c.Win32_BIOS()[0]
        return {
            "manufacturer": board.Manufacturer or "",
            "product": board.Product or "",
            "version": board.Version or "",
            "serial_number": board.SerialNumber or "",
            "bios_version": bios.SMBIOSBIOSVersion or "",
            "bios_date": str(bios.ReleaseDate or ""),
            "bios_manufacturer": bios.Manufacturer or "",
        }
    except Exception as exc:
        return {"error": str(exc)}

@mcp.tool()
def get_full_pc_config() -> dict[str, Any]:
    """获取完整电脑配置：合并系统、CPU、GPU、内存、存储、主板所有信息，返回全量配置汇总。"""
    result: dict[str, Any] = {}
    result["system"] = get_system_overview()
    result["cpu"] = get_cpu_info()
    result["gpu"] = get_gpu_info()
    result["memory"] = get_memory_info()
    result["storage"] = get_storage_info()
    result["motherboard"] = get_motherboard_info()
    return result


#同步启动 MCP 服务器的入口方法，核心作用是：创建事件循环、启动指定传输协议的服务、阻塞运行直到停止，让你的工具 / 资源能被 MCP 客户端调用。
if __name__ == "__main__":
    mcp.run()