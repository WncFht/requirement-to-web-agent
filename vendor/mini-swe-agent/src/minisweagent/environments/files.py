"""UTF-8 source mutations and explicit image reads for local tools."""

import base64
import difflib
import hashlib
import os
import tempfile
from pathlib import Path


class FileTools:
    def __init__(self, root, deadline, output_limit):
        self.root, self.deadline, self.output_limit = root, deadline, output_limit

    def read(self, path, offset=1, limit=200):
        path = self._path(path)
        media = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
        }.get(path.suffix.lower())
        if media:
            if path.stat().st_size > 5 * 1024 * 1024:
                raise ValueError("Image exceeds 5 MiB; resize it before reading")
            data = path.read_bytes()
            return {
                "output": str(path),
                "returncode": 0,
                "status": "read",
                "images": [f"data:{media};base64,{base64.b64encode(data).decode('ascii')}"],
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        data = path.read_bytes()
        lines = data.decode("utf-8").splitlines(keepends=True)
        selected = lines[offset - 1 : offset - 1 + limit]
        output = "".join(f"{i}: {line}" for i, line in enumerate(selected, offset))
        truncated = len(output) > self.output_limit
        if truncated:
            output = output[: self.output_limit] + "\n[truncated; use narrower line range]"
        return {
            "output": output,
            "returncode": 0,
            "status": "read",
            "output_truncated": truncated,
            "sha256": hashlib.sha256(data).hexdigest(),
            "total_lines": len(lines),
        }

    def write(self, path, content, expected_sha256=None):
        return self._mutate(self._path(path), expected_sha256, content=content)

    def edit(self, path, expected_sha256, replacements):
        return self._mutate(self._path(path), expected_sha256, replacements=replacements)

    def _path(self, path):
        path = Path(path)
        return (path if path.is_absolute() else self.root / path).resolve()

    def _mutate(self, path, expected_sha256, *, content=None, replacements=None):
        original = path.read_bytes() if path.exists() else None
        digest = hashlib.sha256(original).hexdigest() if original is not None else None
        if expected_sha256 != digest:
            raise ValueError(
                f"Stale or missing SHA-256 for {path}: call read on this file, then copy its returned sha256 exactly. "
                "Do not invent a hash or reuse one from another file/version. No changes written."
            )
        before = original.decode("utf-8") if original is not None else ""
        if replacements is None:
            after = content
        else:
            spans = []
            for replacement in replacements:
                old = replacement["old"]
                start = before.find(old)
                if start < 0 or before.find(old, start + 1) >= 0:
                    raise ValueError("Each old text must match exactly once; reread and use a unique anchor")
                spans.append((start, start + len(old), replacement["new"]))
            spans.sort()
            if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
                raise ValueError("Replacement ranges overlap; no changes written")
            after = before
            for start, end, replacement in reversed(spans):
                after = after[:start] + replacement + after[end:]
        self.deadline.limit(0.001)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(after.encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            if original is not None:
                os.chmod(temp, path.stat().st_mode)
            # Recheck after preparation: do not knowingly replace a concurrently changed file.
            current = path.read_bytes() if path.exists() else None
            if current != original:
                raise ValueError("File changed while preparing mutation; reread before retrying")
            os.replace(temp, path)
        finally:
            Path(temp).unlink(missing_ok=True)
        # The write arguments already contain the complete source; do not echo it into history.
        output = f"Wrote {path}"
        if replacements is not None:
            output = "".join(
                difflib.unified_diff(
                    before.splitlines(True), after.splitlines(True), fromfile=str(path), tofile=str(path)
                )
            )
        return {
            "output": output[: self.output_limit],
            "returncode": 0,
            "status": "written",
            "path": str(path),
            "bytes_written": len(after.encode("utf-8")),
            "output_truncated": len(output) > self.output_limit,
            "sha256": hashlib.sha256(after.encode("utf-8")).hexdigest(),
        }
