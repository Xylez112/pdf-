"""按小样本取证限制读取拆分响应的 ZIP 成员。"""

import stat
import zlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

_MAX_ARCHIVE_BYTES = 8 * 1024**2
_MAX_MEMBERS = 32
_MAX_MEMBER_BYTES = 2 * 1024**2
_MAX_TOTAL_BYTES = 8 * 1024**2


def read_split_zip(path: Path) -> list[tuple[str, bytes]]:
    """验证 ZIP 结构和成员，返回原名与完整数据供调用方安全保存。"""
    if path.stat().st_size > _MAX_ARCHIVE_BYTES:
        raise ValueError("ZIP 原件大小超过测试工具上限")

    try:
        with ZipFile(path) as archive:
            infos = archive.infolist()
            if not infos:
                raise ValueError("ZIP 没有成员")
            if len(infos) > _MAX_MEMBERS:
                raise ValueError("ZIP 成员数量超过测试工具上限")
            if sum(info.file_size for info in infos) > _MAX_TOTAL_BYTES:
                raise ValueError("ZIP 总解压大小超过测试工具上限")

            # 先验证全部成员的元数据，再打开任一成员的数据流。
            names: set[str] = set()
            for info in infos:
                name = info.orig_filename
                file_type = stat.S_IFMT(info.external_attr >> 16)
                if info.is_dir() or info.external_attr & 0x10 or file_type not in (0, stat.S_IFREG):
                    raise ValueError(f"ZIP 成员不是普通文件：{name!r}")
                if not name.isprintable() or "\\" in name or ":" in name or any(
                    not part or part.rstrip(" .") != part for part in name.split("/")
                ):
                    raise ValueError(f"不安全的 ZIP 成员名：{name!r}")
                name_key = name.casefold()
                if name_key in names:
                    raise ValueError(f"ZIP 成员名重复或大小写冲突：{name!r}")
                names.add(name_key)
                if info.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                    raise ValueError(f"ZIP 成员压缩方法不在测试工具支持范围内：{name!r}")
                if info.file_size > _MAX_MEMBER_BYTES:
                    raise ValueError(f"单个 ZIP 成员解压大小超过测试工具上限：{name!r}")

            members: list[tuple[str, bytes]] = []
            for info in infos:
                # 有界读取到成员末尾，由 zipfile 检查本地文件头和 CRC。
                with archive.open(info) as stream:
                    content = stream.read(info.file_size + 1)
                if len(content) != info.file_size:
                    raise ValueError(f"ZIP 成员实际大小与声明不符：{info.orig_filename!r}")
                members.append((info.orig_filename, content))
            return members
    except (BadZipFile, EOFError, RuntimeError, zlib.error) as exc:
        raise ValueError(f"无法完整读取 ZIP：{exc}") from exc
