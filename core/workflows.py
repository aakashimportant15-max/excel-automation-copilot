"""Saved workflows: a plan plus the input shape it was built for, stored as one JSON file each.

Rules:
- A workflow is only a list of engine steps (validated again on load). Nothing is executed from text.
- Names become slugs ([a-z0-9_-], max 60 chars). Paths are never built from raw user text.
- Saving never overwrites: a taken slug gets "-2", "-3", ... (files are created with mode "x").
- Rerun checks the new file first. Missing columns or changed column kinds block the run before any
  step executes. Extra columns only produce a note.
- Plans with "merge" are refused on save: they need a lookup table, which a workflow file does not store.
"""

from __future__ import annotations

import difflib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from core.data_dictionary import DictionaryError, clean_dictionary
from core.engine import PlanError, apply_plan, run_plan, validate_plan
from core.history import History

FORMAT_VERSION = 1
WORKFLOW_DIR = Path(__file__).resolve().parent.parent / "workflows"
MAX_NAME = 80
MAX_PURPOSE = 120
MAX_NOTES = 500
_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,59}")
_RESERVED = {"con", "prn", "aux", "nul"} | {f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10)}


class WorkflowError(ValueError):
    """Bad name, unreadable or tampered workflow file, or a plan that cannot be saved."""


class WorkflowMismatch(WorkflowError):
    """The new file does not fit the workflow. The plan was not run."""

    def __init__(self, compat: "Compatibility"):
        super().__init__("; ".join(compat.messages()))
        self.compat = compat


@dataclass(frozen=True)
class Workflow:
    slug: str
    name: str
    created: str
    plan: list[dict]
    signature: dict[str, Any]
    dictionary: dict[str, dict[str, str]] = field(default_factory=dict)
    auto_clean: bool = True
    purpose: str = ""
    notes: str = ""
    path: Path | None = None


@dataclass
class Compatibility:
    missing: dict[str, list[str]] = field(default_factory=dict)   # column -> close names found
    kind_changes: dict[str, tuple[str, str]] = field(default_factory=dict)  # column -> (saved, found)
    extra: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing and not self.kind_changes

    def messages(self) -> list[str]:
        out = []
        for col, close in self.missing.items():
            hint = f" Did you mean: {', '.join(repr(c) for c in close)}?" if close else ""
            out.append(f"Column '{col}' is missing from the file.{hint}")
        for col, (saved, found) in self.kind_changes.items():
            out.append(f"Column '{col}' was {saved} in the saved workflow but is {found} now.")
        for col in self.extra:
            out.append(f"Column '{col}' is not in the workflow and will pass through unchanged.")
        return out


# ---------- names and slugs ----------

def slugify(name: str) -> str:
    """Lower-case ASCII slug. Raises WorkflowError when nothing usable is left (e.g. only Hindi letters)."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:50].strip("-")
    if not slug or slug in _RESERVED:
        raise WorkflowError("Use at least one English letter or digit in the workflow name.")
    return slug


def _check_slug(slug: str) -> str:
    if not isinstance(slug, str) or not _SLUG_RE.fullmatch(slug):
        raise WorkflowError(f"'{slug}' is not a valid workflow name.")
    return slug


def _base(base_dir: str | Path | None) -> Path:
    return Path(base_dir) if base_dir is not None else WORKFLOW_DIR


# ---------- shape of a file ----------

def _kind(dtype) -> str:
    if pd.api.types.is_bool_dtype(dtype):
        return "bool"
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return "date"
    if pd.api.types.is_numeric_dtype(dtype):
        return "number"
    if pd.api.types.is_string_dtype(dtype) or pd.api.types.is_object_dtype(dtype):
        return "text"
    return "other"


def signature_of(df: pd.DataFrame) -> dict[str, Any]:
    columns = [str(c) for c in df.columns]
    kinds = {str(c): _kind(dt) for c, dt in zip(df.columns, df.dtypes)}
    return {"columns": columns, "kinds": kinds}


def check_compatibility(workflow: Workflow, df: pd.DataFrame) -> Compatibility:
    saved_cols = workflow.signature["columns"]
    saved_kinds = workflow.signature["kinds"]
    found = signature_of(df)
    compat = Compatibility()
    for col in saved_cols:
        if col not in found["kinds"]:
            compat.missing[col] = difflib.get_close_matches(col, found["columns"], n=3, cutoff=0.6)
        elif found["kinds"][col] != saved_kinds[col]:
            compat.kind_changes[col] = (saved_kinds[col], found["kinds"][col])
    compat.extra = [c for c in found["columns"] if c not in saved_cols]
    return compat


# ---------- save / load / list ----------

def _dump(data: dict) -> str:
    try:
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    except TypeError as exc:
        raise WorkflowError("Plan values must be plain text, numbers, booleans or lists.") from exc


def _write_new(base: Path, base_slug: str, text: str) -> tuple[str, Path]:
    base.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        slug = base_slug if n == 1 else f"{base_slug}-{n}"
        path = base / f"{slug}.json"
        try:
            with open(path, "x", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            return slug, path
        except FileExistsError:
            continue
    raise WorkflowError("Too many workflows with this name. Choose a different name.")


def _text_field(value: Any, label: str, limit: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > limit:
        raise WorkflowError(f"{label} must be text of at most {limit} characters.")
    return value.strip()


def save_workflow(name: str, plan: list[dict], source_df: pd.DataFrame,
                  base_dir: str | Path | None = None, dictionary: dict | None = None,
                  auto_clean: bool = True, purpose: str = "", notes: str = "") -> Workflow:
    """Validates the plan on the file it was built from, then writes a new workflow file."""
    if not isinstance(auto_clean, bool):
        raise WorkflowError("auto_clean must be true or false.")
    purpose = _text_field(purpose, "Purpose", MAX_PURPOSE)
    notes = _text_field(notes, "Notes", MAX_NOTES)
    if not isinstance(name, str) or not 0 < len(name.strip()) <= MAX_NAME:
        raise WorkflowError(f"Name must be 1 to {MAX_NAME} characters.")
    name = name.strip()
    base_slug = slugify(name)
    errors = validate_plan(plan)
    if errors:
        raise PlanError(None, "plan", errors[0])
    if any(step.get("op") == "merge" for step in plan):
        raise WorkflowError("Workflows cannot use 'merge' yet: it needs a lookup table, which is not stored.")
    try:
        dictionary = clean_dictionary(dictionary)
    except DictionaryError as exc:
        raise WorkflowError(str(exc)) from exc
    run_plan(source_df, plan)  # the plan must work on the file it is saved from
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")
    text = _dump({"format": FORMAT_VERSION, "name": name, "created": created,
                  "plan": plan, "signature": signature_of(source_df), "dictionary": dictionary,
                  "auto_clean": auto_clean, "purpose": purpose, "notes": notes})
    slug, _ = _write_new(_base(base_dir), base_slug, text)
    return load_workflow(slug, base_dir)


def _from_dict(data: Any, slug: str, path: Path) -> Workflow:
    if not isinstance(data, dict) or data.get("format") != FORMAT_VERSION:
        raise WorkflowError(f"Workflow '{slug}' has an unknown format.")
    name, created, plan, sig = data.get("name"), data.get("created"), data.get("plan"), data.get("signature")
    if not isinstance(name, str) or not isinstance(created, str) or not isinstance(plan, list):
        raise WorkflowError(f"Workflow '{slug}' is missing fields.")
    if not isinstance(sig, dict) or not isinstance(sig.get("columns"), list) or not isinstance(sig.get("kinds"), dict):
        raise WorkflowError(f"Workflow '{slug}' has a damaged signature.")
    errors = validate_plan(plan)
    if errors:
        raise WorkflowError(f"Workflow '{slug}' has an invalid plan: {errors[0]}")
    try:
        dictionary = clean_dictionary(data.get("dictionary", {}))
    except DictionaryError as exc:
        raise WorkflowError(f"Workflow '{slug}' has an invalid dictionary: {exc}") from exc
    auto = data.get("auto_clean", True)
    if not isinstance(auto, bool):
        raise WorkflowError(f"Workflow '{slug}' has a damaged auto_clean flag.")
    try:  # files saved before purpose/notes existed simply have neither
        purpose = _text_field(data.get("purpose"), "Purpose", MAX_PURPOSE)
        notes = _text_field(data.get("notes"), "Notes", MAX_NOTES)
    except WorkflowError as exc:
        raise WorkflowError(f"Workflow '{slug}' has damaged purpose or notes: {exc}") from exc
    return Workflow(slug=slug, name=name, created=created, plan=plan, signature=sig,
                    dictionary=dictionary, auto_clean=auto, purpose=purpose, notes=notes, path=path)


def load_workflow(slug: str, base_dir: str | Path | None = None) -> Workflow:
    _check_slug(slug)
    base = _base(base_dir)
    path = base / f"{slug}.json"
    if not path.is_file():
        raise WorkflowError(f"No workflow named '{slug}'.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise WorkflowError(f"Workflow '{slug}' could not be read as JSON.") from exc
    return _from_dict(data, slug, path)


def list_workflows(base_dir: str | Path | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """Returns (valid workflow summaries sorted by name, slugs of files that could not be loaded)."""
    base = _base(base_dir)
    items, broken = [], []
    if base.is_dir():
        for path in sorted(base.glob("*.json")):
            try:
                wf = load_workflow(path.stem, base)
            except WorkflowError:
                broken.append(path.stem)
                continue
            items.append({"slug": wf.slug, "name": wf.name, "created": wf.created, "steps": len(wf.plan)})
    items.sort(key=lambda d: (d["name"].lower(), d["slug"]))
    return items, broken


# ---------- rerun ----------

def rerun(workflow: Workflow, df: pd.DataFrame, history: History | None = None,
          confirm_large_delete: bool = False, config: dict | None = None):
    """Runs a saved plan on a new file. Blocked with WorkflowMismatch before any step runs if the shape differs."""
    compat = check_compatibility(workflow, df)
    if not compat.ok:
        raise WorkflowMismatch(compat)
    return apply_plan(df, workflow.plan, history=history,
                      label=f"workflow {workflow.slug}", confirm_large_delete=confirm_large_delete,
                      config=config)
