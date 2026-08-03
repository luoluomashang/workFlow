from __future__ import annotations

import json
import sys
from pathlib import Path


def _repository_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "ai_manga_workflow").is_dir():
            return parent
    raise RuntimeError("repository package root not found")


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(json.dumps({"ok": False, "issues": [{"error_code": "INVALID_INPUT", "message": "usage: lint_temporal_plan.py storyboard_json segment_json", "path": ""}]}))
        return 2
    try:
        sys.path.insert(0, str(_repository_root()))
        from ai_manga_workflow.kernel.models import SegmentManifest
        from ai_manga_workflow.services.temporal_density import validate_storyboard_temporal_plan
        storyboard = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        segment_data = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
        segment = SegmentManifest(**{
            key: segment_data[key]
            for key in SegmentManifest.__dataclass_fields__
            if key in segment_data
        })
        panels = storyboard["panels"]
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "issues": [{"error_code": "INVALID_INPUT", "message": str(exc), "path": ""}]}, ensure_ascii=False))
        return 2
    issues = validate_storyboard_temporal_plan(panels, segment)
    print(json.dumps({"ok": not issues, "issues": [{"error_code": issue.error_code, "message": issue.message, "path": issue.path} for issue in issues]}, ensure_ascii=False))
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
