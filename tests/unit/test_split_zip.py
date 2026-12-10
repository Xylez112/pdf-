"""离线验证拆分证据读取器的 ZIP 结构、成员名称及大小检查。"""

import stat
from pathlib import Path
from zipfile import ZIP_BZIP2, ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo

import pytest

from docqa import split_zip


def _store_zip(
    path: Path, members: list[tuple[str | ZipInfo, bytes]], compression: int = ZIP_STORED
) -> Path:
    with ZipFile(path, "w", compression=compression) as archive:
        for name, content in members:
            archive.writestr(name, content)
    return path


def test_zip_preserves_original_names_and_data(tmp_path: Path) -> None:
    members = [("分片.pdf", b"one"), ("parts/second.pdf", b"two")]
    path = _store_zip(tmp_path / "response.bin", members, ZIP_DEFLATED)

    assert split_zip.read_split_zip(path) == members
    assert list(tmp_path.iterdir()) == [path]


def test_invalid_zip_structure(tmp_path: Path) -> None:
    path = tmp_path / "response.bin"
    path.write_bytes(b"invalid ZIP structure")

    with pytest.raises(ValueError, match="无法完整读取 ZIP") as error:
        split_zip.read_split_zip(path)

    assert isinstance(error.value.__cause__, BadZipFile)


def test_bad_crc_is_reported(tmp_path: Path) -> None:
    data = b"controlled CRC check marker"
    path = _store_zip(tmp_path / "bad-crc.zip", [("part.pdf", data)])
    raw = path.read_bytes()
    assert raw.count(data) == 1
    path.write_bytes(raw.replace(data, b"Controlled CRC check marker", 1))

    with pytest.raises(ValueError, match="CRC") as error:
        split_zip.read_split_zip(path)

    assert isinstance(error.value.__cause__, BadZipFile)


def test_exact_duplicate_names_are_rejected(tmp_path: Path) -> None:
    with pytest.warns(UserWarning, match="Duplicate name"):
        path = _store_zip(tmp_path / "duplicate.zip", [("part.pdf", b"1"), ("part.pdf", b"2")])

    with pytest.raises(ValueError, match="重复或大小写冲突"):
        split_zip.read_split_zip(path)


def test_case_insensitive_name_conflicts_are_rejected(tmp_path: Path) -> None:
    path = _store_zip(tmp_path / "case.zip", [("Part.pdf", b"1"), ("part.pdf", b"2")])

    with pytest.raises(ValueError, match="重复或大小写冲突"):
        split_zip.read_split_zip(path)


@pytest.mark.parametrize(
    "name",
    ["../part.pdf", "/part.pdf", "C:/part.pdf", r"folder\part.pdf", "folder/../part.pdf"],
    ids=["parent", "absolute", "drive", "backslash", "nested-parent"],
)
def test_unsafe_member_names_are_rejected(tmp_path: Path, name: str) -> None:
    member = ZipInfo(name)
    member.filename = name  # 保留用例原名，避免 Windows 写入器改写反斜杠。
    path = _store_zip(tmp_path / "names.zip", [(member, b"synthetic data")])
    with ZipFile(path) as archive:
        assert archive.infolist()[0].orig_filename == name

    with pytest.raises(ValueError, match="不安全的 ZIP 成员名"):
        split_zip.read_split_zip(path)

    assert list(tmp_path.iterdir()) == [path]


def test_directory_is_not_a_pdf_member(tmp_path: Path) -> None:
    path = _store_zip(tmp_path / "directory.zip", [("parts/", b"")])

    with pytest.raises(ValueError, match="不是普通文件"):
        split_zip.read_split_zip(path)


def test_non_regular_member_type_is_rejected(tmp_path: Path) -> None:
    link = ZipInfo("link.pdf")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    path = _store_zip(tmp_path / "file-type.zip", [(link, b"synthetic path")])

    with pytest.raises(ValueError, match="不是普通文件"):
        split_zip.read_split_zip(path)


def test_empty_zip_is_rejected(tmp_path: Path) -> None:
    path = _store_zip(tmp_path / "empty.zip", [])

    with pytest.raises(ValueError, match="没有成员"):
        split_zip.read_split_zip(path)


def test_member_count_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(split_zip, "_MAX_MEMBERS", 1)
    path = _store_zip(tmp_path / "count.zip", [("one.pdf", b"1"), ("two.pdf", b"2")])

    with pytest.raises(ValueError, match="成员数量超过"):
        split_zip.read_split_zip(path)


def test_member_size_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(split_zip, "_MAX_MEMBER_BYTES", 3)
    path = _store_zip(tmp_path / "size.zip", [("part.pdf", b"1234")], ZIP_DEFLATED)

    with pytest.raises(ValueError, match="单个 ZIP 成员解压大小超过"):
        split_zip.read_split_zip(path)


def test_total_size_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(split_zip, "_MAX_TOTAL_BYTES", 6)
    path = _store_zip(tmp_path / "total.zip", [("one.pdf", b"1234"), ("two.pdf", b"5678")])

    with pytest.raises(ValueError, match="ZIP 总解压大小超过"):
        split_zip.read_split_zip(path)


def test_archive_size_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(split_zip, "_MAX_ARCHIVE_BYTES", 1)
    path = _store_zip(tmp_path / "archive-size.zip", [("part.pdf", b"1")])

    with pytest.raises(ValueError, match="ZIP 原件大小超过"):
        split_zip.read_split_zip(path)


def test_unexpected_compression_is_rejected(tmp_path: Path) -> None:
    path = _store_zip(tmp_path / "compression.zip", [("part.pdf", b"simple")], ZIP_BZIP2)

    with pytest.raises(ValueError, match="压缩方法不在测试工具支持范围内"):
        split_zip.read_split_zip(path)
