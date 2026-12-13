from __future__ import annotations

import io
import zipfile


def check_office_package(data: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        members = package.infolist()
        if (
            len(members) > 10_000
            or sum(member.file_size for member in members) > 64 * 1024 * 1024
        ):
            raise ValueError(
                "The Office package exceeds the extraction budget of 64 MiB and 10,000 entries."
            )
