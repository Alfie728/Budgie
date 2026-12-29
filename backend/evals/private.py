"""A private check on the owner's own Up transactions (decision 142).

This is not an eval dataset. It imports nothing, and nothing it reads or writes
leaves the gitignored data folder except the fields sent to the tagger.
"""

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from itertools import batched
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

from budgie import config, llm
from budgie.categorise.parse import Identity, normal
from budgie.categorise.tagging import SLUGS, tag
from budgie.categorise.taxonomy_v1 import TYPES
from budgie.model import Model

from .dataset import build
from .measure import Report, Versions, versions
from .report import TRIALS
from .runner import TRANSPORT

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "evals/baselines/categorisation.json"
API = "https://api.up.com.au/api/v1/"
CALL_SIZE = 25  # The size the application uses.
UNSURE = "unsure"
COLUMNS: tuple[str, ...] = (
    "case",
    "name",
    "direction",
    "memo",
    "times",
    "last_date",
    "last_amount",
    "up_category",
    "category",
    "also_accept",
)


class PrivateError(RuntimeError):
    """A safe message, with no transaction content."""


def _write(path: Path, text: str) -> None:
    """Never overwrite, and keep the file readable by its owner only."""
    try:
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise PrivateError(f"{path.name} already exists. Move it before starting again.") from None
    with os.fdopen(handle, "w", newline="") as stream:
        stream.write(text)


def private_folder(folder: Path) -> Path:
    """Refuse a folder that git would track."""
    folder.mkdir(parents=True, exist_ok=True)
    probe = subprocess.run(
        ["git", "-C", str(folder), "check-ignore", "--quiet", "probe.json"], capture_output=True
    )
    if probe.returncode != 0:
        raise PrivateError("Use a gitignored folder, such as data/up.")
    return folder


def fetch(key: str, since: datetime, client: httpx.Client) -> list[dict[str, Any]]:
    """Read-only. The key goes to Up's own address and nowhere else."""
    rows: list[dict[str, Any]] = []
    url: str | None = str(
        httpx.URL(
            API + "transactions", params={"page[size]": 100, "filter[since]": since.isoformat()}
        )
    )
    while url:
        if not url.startswith(API):
            raise PrivateError("Refusing to send the key outside Up's API.")
        try:
            response = client.get(url, headers={"Authorization": f"Bearer {key}"})
        except httpx.HTTPError:
            raise PrivateError("Could not reach Up.") from None
        if response.status_code != 200:
            raise PrivateError(f"Up returned HTTP {response.status_code}.")
        page = response.json()
        rows += page["data"]
        url = page["links"]["next"]
    return rows


def _related(row: dict[str, Any], name: str) -> str:
    data = (row["relationships"].get(name) or {}).get("data")
    return str(data["id"]) if data else ""


def _identity(row: dict[str, Any]) -> Identity:
    """Payments to and from people keep their memo. Everything else is a merchant."""
    detail = row["attributes"]
    incoming = detail["amount"]["valueInBaseUnits"] > 0
    kind = detail.get("transactionType") or ""
    if kind.startswith("Payment") or (incoming and not kind.startswith("Refund")):
        return Identity(
            name=detail["description"],
            direction="in" if incoming else "out",
            memo=detail["message"] or "",
        )
    return Identity(name=detail["description"])


def sheet(rows: Iterable[dict[str, Any]]) -> list[dict[str, str]]:
    """One line per distinct case, newest first, with the answers left blank."""
    kept = [r for r in rows if not _related(r, "transferAccount")]
    times = Counter(_identity(r).key for r in kept)
    lines: dict[str, dict[str, str]] = {}
    for row in sorted(kept, key=lambda r: str(r["attributes"]["createdAt"]), reverse=True):
        identity = _identity(row)
        lines.setdefault(
            identity.key,
            {
                "case": hashlib.sha256(identity.key.encode()).hexdigest()[:12],
                "name": identity.name,
                "direction": identity.direction or "",
                "memo": identity.memo or "",
                "times": str(times[identity.key]),
                "last_date": row["attributes"]["createdAt"][:10],
                "last_amount": row["attributes"]["amount"]["value"],
                "up_category": _related(row, "category"),
                "category": "",
                "also_accept": "",
            },
        )
    return list(lines.values())


class Labelled(Model):
    case: str
    identity: Identity
    accepted: tuple[str, ...]


def _slug(text: str) -> str:
    return normal(text).replace(" ", "_").replace("-", "_")


def labelled(path: Path) -> list[Labelled]:
    """Every line needs an answer. `unsure` leaves a case out, so it is never sent."""
    with path.open(newline="", encoding="utf-8-sig") as stream:
        lines = list(csv.DictReader(stream))
    cases = []
    for number, line in enumerate(lines, 2):
        choices = [_slug(line.get(c) or "") for c in ("category", "also_accept")]
        if not choices[0]:
            raise PrivateError(f"Line {number} has no category.")
        if choices[0] == UNSURE:
            continue
        accepted = tuple(c for c in choices if c)
        if not SLUGS.issuperset(accepted):
            raise PrivateError(f"Line {number} has an unknown category.")
        direction = line["direction"]
        identity = Identity(name=line["name"])
        if direction in ("in", "out"):
            identity = Identity(
                name=line["name"],
                direction="in" if direction == "in" else "out",
                memo=line["memo"],
            )
        cases.append(Labelled(case=line["case"], identity=identity, accepted=accepted))
    if not cases:
        raise PrivateError("No labelled cases.")
    if len({c.identity.key for c in cases}) != len(cases):
        raise PrivateError("The labels repeat a case.")
    return cases


class Read(Model):
    trial: int
    case: str
    failure: llm.Failure | None
    answer: llm.Answer | None
    right: bool
    unreviewed_mistake: bool


class Mark(Model):
    """Set by the owner before the run."""

    right_percent: int
    unreviewed_mistakes: int


def _tag(
    settings: config.Settings,
    tagger: llm.Tagger,
    cases: dict[str, Identity],
    types: list[llm.MerchantType],
) -> dict[str, llm.Answer] | llm.Failure:
    """One retry after a transport failure, as in decision 133."""
    failure: llm.Failure = "provider"
    for _ in range(2):
        try:
            return tag(settings, tagger, cases, types)
        except llm.BatchFailure as error:
            failure = error.kind
            if failure not in TRANSPORT:
                break
    if failure in TRANSPORT:
        raise PrivateError("The provider failed twice. The run is incomplete.")
    return failure


def measure(settings: config.Settings, cases: Sequence[Labelled], tagger: llm.Tagger) -> list[Read]:
    """Three trials through the production tagging call, with no database."""
    reads = []
    ordered = sorted(cases, key=lambda c: c.identity.key)
    for trial in range(1, TRIALS + 1):
        types = {s: llm.MerchantType(slug=s, name=n, definition=d) for s, n, d in sorted(TYPES)}
        for batch in batched(ordered, CALL_SIZE, strict=False):
            result = _tag(
                settings, tagger, {c.case: c.identity for c in batch}, list(types.values())
            )
            for c in batch:
                answer = None if isinstance(result, str) else result[c.case]
                right = answer is not None and answer.category in c.accepted
                # Money in is always held until its payer is confirmed (decision 141).
                reviewed = c.identity.direction == "in" or (
                    answer is not None and answer.confidence < settings.review_cutoff
                )
                reads.append(
                    Read(
                        trial=trial,
                        case=c.case,
                        failure=None if isinstance(result, dict) else result,
                        answer=answer,
                        right=right,
                        unreviewed_mistake=answer is not None and not right and not reviewed,
                    )
                )
                kind = answer.merchant_type if answer else None
                if isinstance(kind, llm.Proposal):
                    types.setdefault(
                        kind.key(),
                        llm.MerchantType(
                            slug=kind.key(), name=kind.name, definition=kind.definition
                        ),
                    )
    return reads


def passed(reads: Sequence[Read], mark: Mark) -> bool:
    """Every trial has to reach the mark."""
    for trial in range(1, TRIALS + 1):
        rows = [r for r in reads if r.trial == trial]
        if not rows or 100 * sum(r.right for r in rows) < mark.right_percent * len(rows):
            return False
        if sum(r.unreviewed_mistake for r in rows) > mark.unreviewed_mistakes:
            return False
    return True


def matching_baseline(path: Path = BASELINE) -> Versions:
    """The check speaks for the version the published baseline measured."""
    published = Report.model_validate_json(path.read_bytes()).versions
    current = versions(build())
    for field in ("prompt_schema", "job", "review_cutoff"):
        if getattr(published, field) != getattr(current, field):
            raise PrivateError("The prompt, model or cutoff differs from the published baseline.")
    return current


def _percent(text: str) -> int:
    value = int(text)
    if not 0 < value <= 100:
        raise ValueError
    return value


def _run(settings: config.Settings, folder: Path, mark: Mark | None, live: bool) -> int:
    if not settings.owner_name or not settings.owner_address:
        raise PrivateError("Set BUDGIE_OWNER_NAME and BUDGIE_OWNER_ADDRESS for the checks.")
    version = matching_baseline()
    source = folder / "labels.csv"
    cases = labelled(source)
    safe = [
        c
        for c in cases
        if llm.safe(settings, c.identity.name, c.identity.location, c.identity.memo)
    ]
    if not safe:
        raise PrivateError("No case passed the identity checks.")
    calls = TRIALS * -(-len(safe) // CALL_SIZE)
    print(f"{len(safe)} cases, {len(cases) - len(safe)} kept local, {calls} calls.")
    if not live:
        print("Nothing was sent. Add --live, --right and --unreviewed to run it.")
        return 0
    if mark is None:
        raise PrivateError("Set the pass mark with --right and --unreviewed.")
    reads = measure(settings, safe, llm.Live(settings, upload=False, private=True))
    verdict = passed(reads, mark)
    record = {
        "verdict": "pass" if verdict else "fail",
        "mark": mark.model_dump(),
        "versions": version.model_dump(mode="json"),
        "labels": hashlib.sha256(source.read_bytes()).hexdigest(),
        "reads": [r.model_dump(mode="json") for r in reads],
    }
    target = folder / f"result-{uuid4().hex[:12]}.json"
    _write(target, json.dumps(record, indent=2) + "\n")
    print(f"Private check: {record['verdict']}. Details stay in {target.name}.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.private", allow_abbrev=False)
    parser.add_argument("command", choices=("fetch", "sheet", "run"))
    parser.add_argument("--folder", type=Path, default=ROOT.parent / "data/up")
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--right", type=_percent, metavar="PERCENT")
    parser.add_argument("--unreviewed", type=int, metavar="COUNT")
    args = parser.parse_args(argv)
    try:
        settings = config.load()
        if settings.profile != "real":
            raise PrivateError("The private check reads real data. Select the real profile.")
        folder = private_folder(args.folder)
        if args.command == "fetch":
            if not settings.up_key:
                raise PrivateError("Fetching requires UP_API_KEY.")
            now = datetime.now().astimezone()
            since = (now - timedelta(days=args.days)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            with httpx.Client(timeout=30) as client:
                rows = fetch(settings.up_key.get_secret_value(), since, client)
            _write(folder / "transactions.json", json.dumps(rows, indent=2) + "\n")
            print(f"Fetched {len(rows)} transactions.")
            return 0
        if args.command == "sheet":
            lines = sheet(json.loads((folder / "transactions.json").read_bytes()))
            _write(folder / "labels.csv", "")
            with (folder / "labels.csv").open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, COLUMNS)
                writer.writeheader()
                writer.writerows(lines)
            print(f"Wrote {len(lines)} cases to labels.csv.")
            return 0
        mark = (
            Mark(right_percent=args.right, unreviewed_mistakes=args.unreviewed)
            if args.right is not None and args.unreviewed is not None
            else None
        )
        return _run(settings, folder, mark, args.live)
    except config.ConfigError as error:
        print(error, file=sys.stderr)
        return 2
    except PrivateError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError):
        print("Private check failed. Check the files in the folder.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
