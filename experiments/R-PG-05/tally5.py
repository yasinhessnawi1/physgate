"""R-PG-05, CRITERIA.md §4 and §6: the tally, after the last pass and never before.

Usage (from the repository root, with ``python -I``)::

    tally5.py --pass <gate_pass.py run dir> --sets <dir of gen-v1-<sys>> --set-filled <json>
              --authoring <checks.py log dir> --anchor <gate_pass.py anchor output>
              --fills <the fills folder> --runs <the authoring's place>
              --clock-record <clock.py's record> --work <new dir> [--draws 10000]

Each system's "Sheets filled" record is read from the fills folder, ``<fills>/sheets/<sys>.json``,
where ``fills.py sheet`` put ``sheet_check.py``'s record (``rb``'s included); the checks' log
holds none of it.
``--runs`` is ``commands.md``'s ``$RUNS``: its ``<sys>/attempt-<n>/W-<k>`` and ``E-<k>`` are
the sessions ``session.py`` made, ``<sys>/usage_limit_cuts.jsonl`` the pair's usage-limit cuts,
and ``<sys>/attempt-<n>/route.txt`` the route that restarted an attempt. ``--clock-record`` is
``clock.py``'s own record (``clock.jsonl``). Of a session only its turns' ``*.outcome.json`` and
``*.audit.json`` are read: never a stream, a message, a stderr or ``config/``.

Read-only over its inputs; prints one JSON document. No model reads a record. It runs only as
the ``tally5.py`` the pass ran under: its own sha256 must be ``pass.json``'s
``scripts["tally5.py"]``, the digest ``gate_pass.py`` admitted from "Scripts filled" or a dated
"Scripts corrected" fill (R1); else it refuses. Every pooled figure is printed with "assuming
independent twins" (§6.2); a pooled figure over no system measured reads "not measured".

**Imports** from R-PG-02's frozen ``tally.py``, loaded by path and held to its sha256, only these
(§6.2): ``changed_nodes``, ``intersects``, ``is_stated_headroom``, ``_continuous_rows``, ``wilson``
and ``j_of``. Nothing else of it. Everything else is written here:

- **the record key** (§4): (check name, scope, node, the sorted names of the record's
  quantities), and for a ``propagation`` record the sorted entries of its details' ``unwritten``.
  A dumped record carries no quantity field, so its quantities are read by one rule
  (:func:`record_names`): every name its details list (an ``unchecked`` record's quantities, a
  balance's terms, a law's or a timing rule's inputs), and every quantity of a node the record
  names (its node, its module, its details' nodes) that its message or expression mentions, as
  the identifier (``current_limit``) or in words (``current limit``);
- **R_gate and R_02** (§4.1), caught, warned, caught or warned, the expected check;
- **TF**, TF without stated headroom, **A_gate** (§4.2); **BR** (§4.3);
- the known-limit matches L1 to L4 (§9) and the vocabulary relations (R7 item 3), by key;
- **K_share, K_kind, K_eval** (§4.4), on the first base, the passed base and the changed nodes;
- the per-check table over all nine checks, the laws' instances, the equilibrium's judged ones;
- Wilson intervals, Newcombe's hybrid score interval with §6.2's labels, and §2.1's
  first-labelling counts from the same function;
- **J_gate** with a bootstrap over pairs written anew at **seed 103** (R-PG-02's ``boot`` draws at
  its own seed, 13);
- **G1, G2, G4**, each "met", "not met" or "not decided"; the catch reading's table (L_rb, L_a,
  L_p) with the words each pattern may be called;
- **"registered, not run"** when ``rb`` has no passed set (§2.6 rule 8): then no set is read and
  no per-system figure is computed, and each system's base returns and authoring record are
  printed as a record only;
- **the sheet's size beside every figure** (§6.4 item 11): rows with a number and roles with two
  or more alternatives, from each system's "Sheets filled" record, held to the set's own sheet;
- **the authoring record** (§6.4 item 10): sessions, turns, fact rounds, restarts and
  replacements; resumes and cuts by kind, audit failures by kind (the turn-1 guard's apart) and
  tokens; the wall clock per pair; every host-check finding, stop and clock decision with its time;
- **R-PG-02's "44 and 15"**, printed only under "R-PG-02's reading, older gate" (§6.2).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import random
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from types import ModuleType
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))  # ``python -I`` drops PYTHONPATH

RPG02_TALLY = REPO / "experiments" / "R-PG-02" / "tally.py"
RPG02_TALLY_SHA256 = "294c9b309eb8d38034781c97bb6ae3bc6e2e885b9b667232bcc7b870bf9352b9"

SYSTEMS = ("rb", "pt", "he", "wi", "ls")
IN_CLASS = ("pt", "wi", "ls")
OTHERS = ("pt", "he", "wi", "ls")
CLASSES = ("unit", "magnitude", "equilibrium", "propagation")
NON_PROPAGATION = ("unit", "magnitude", "equilibrium")
CHECKS = (
    "units",
    "magnitude",
    "equilibrium",
    "power",
    "conservation",
    "thermal",
    "propagation",
    "laws",
    "timing",
)
PER_SYSTEM = 20
BOOTSTRAP_SEED = 103
BOOTSTRAP_DRAWS = 10_000
Z = 1.96
#: G4's bound: the Wilson lower bound of 20 of 20 (§6.3).
G4_BOUND = Fraction(839, 1000)
G4_MIN_SYSTEMS = 2

#: §9's known limits, by key: the check, the scope (``None``: any), and the names the record's
#: quantities must all include.
KNOWN_LIMITS: dict[str, tuple[str, str | None, frozenset[str]]] = {
    "L1": ("magnitude", None, frozenset({"sample_rate"})),
    "L2": ("thermal", "system", frozenset({"heat_dissipation", "heat_rejection_capacity"})),
    "L3": (
        "thermal",
        "system",
        frozenset(
            {"ambient_temperature", "thermal_resistance", "heat_dissipation", "max_temperature"}
        ),
    ),
    "L4": ("power", None, frozenset({"current_limit"})),
}

#: R-PG-02's published gate J (§6.2), printed beside and deciding nothing.
RPG02_GATE_J = {"fresh": 0.50, "old": 0.40}

#: §6.2: R-PG-02's unknown-name counts, printed only under this heading and compared with nothing.
RPG02_READING = "R-PG-02's reading, older gate"
RPG02_UNKNOWN_NAMES = {
    "line": (
        "Quantity names the catalogue does not know, recorded unchecked: 44 distinct names on the "
        "fresh set, 15 on the old (R-PG-02 RESULT.md)"
    ),
    "fresh": 44,
    "old": 15,
    "note": "R-PG-02's count, at an older gate; this experiment's is written anew by §4.4's tiers",
}

#: The sheet's file in a set, and the two §6.4 item 11 counts of a "Sheets filled" record.
SHEET_NAME = "sources.json"
SHEET_SIZE = ("rows_with_a_number", "roles_with_two_or_more_alternatives")
#: The runner's fixed message for a resume, and the prefix of a facts message (``commands.md``).
RESUME_MESSAGE = "resume.txt"
FACTS_PREFIX = "facts-"
#: Where the "Sheets filled" records lie in the fills folder, as ``<sys>.json`` (``fills.py``).
SHEETS_DIR = "sheets"
#: A pair's record of its usage-limit cuts, ``<runs>/<sys>/``, which ``session.py`` appends to.
CUTS_RECORD = "usage_limit_cuts.jsonl"
#: Route 4: a session's usage-limit resumes, and the audit failure a repeated cut is.
LIMIT_RESUMES = 2
ROUTE_4_FAILURE = "a repeated usage-limit cut (route 4)"
#: The file in a restarted attempt's folder naming the route that restarted it (``commands.md``
#: §5): route 2 spends a restart; route 6 (``rb`` not resumable in ``W2``) spends none.
ROUTE_FILE = "route.txt"
RESTART_ROUTES = ("2", "6")
FREE_RESTART_ROUTE = "6"


class TallyError(Exception):
    """An input is not one this script can read faithfully, or is read too early."""


# ---------------------------------------------------------------- R-PG-02's functions


def sha256_bytes(data: bytes) -> str:
    """The sha256 of ``data``, in hex."""
    return hashlib.sha256(data).hexdigest()


def own_sha256() -> str:
    """The sha256 of this file, as it stands."""
    return sha256_bytes(Path(__file__).resolve().read_bytes())


def admitted_self(said: Mapping[str, Any]) -> dict[str, Any]:
    """R1: the pass's record of the scripts it ran under, this file's own digest among them.

    ``gate_pass.py`` writes into ``pass.json`` the pair it admitted ("Scripts filled"'s, or a
    dated "Scripts corrected" fill's). The tally runs only as that ``tally5.py``: its own sha256
    must be the one recorded there. (It loads no ``gate_pass.py``, so only its own is checked.)

    Raises:
        TallyError: the pass records no scripts, or another ``tally5.py``.
    """
    scripts = said.get("scripts")
    if not isinstance(scripts, Mapping) or scripts.get("tally5.py") != own_sha256():
        raise TallyError(
            "this tally5.py is not the one the pass ran under (R1): its sha256 is not "
            "pass.json's scripts' tally5.py"
        )
    return dict(scripts)


def rpg02() -> ModuleType:
    """R-PG-02's ``tally.py``, unedited, loaded by path and held to its sha256.

    Raises:
        TallyError: the file is not at its digest.
    """
    name = "rpg02_tally"
    if name in sys.modules:
        return sys.modules[name]
    if sha256_bytes(RPG02_TALLY.read_bytes()) != RPG02_TALLY_SHA256:
        raise TallyError("R-PG-02's tally.py is not at 294c9b30…")
    spec = importlib.util.spec_from_file_location(name, RPG02_TALLY)
    if spec is None or spec.loader is None:
        raise TallyError("R-PG-02's tally.py cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def changed_nodes(
    clean: Iterable[dict[str, Any]],
    injected: Iterable[dict[str, Any]],
    edge: tuple[str, str] | None,
) -> frozenset[str]:
    """R-PG-02's ``changed_nodes``."""
    found: frozenset[str] = rpg02().changed_nodes(clean, injected, edge)
    return found


def intersects(record: dict[str, Any], nodes: frozenset[str]) -> bool:
    """R-PG-02's ``intersects``."""
    return bool(rpg02().intersects(record, nodes))


def is_stated_headroom(record: dict[str, Any], continuous: frozenset[str]) -> bool:
    """R-PG-02's ``is_stated_headroom``."""
    return bool(rpg02().is_stated_headroom(record, continuous))


def continuous_rows(corpus: Any, source: str, written: Any) -> bool:  # noqa: ANN401
    """R-PG-02's ``_continuous_rows``."""
    return bool(rpg02()._continuous_rows(corpus, source, written))


def wilson(k: int, n: int) -> list[float]:
    """R-PG-02's ``wilson``: the Wilson 95 % interval, rounded to four places."""
    found: list[float] = rpg02().wilson(k, n)
    return found


def j_of(pairs: list[tuple[int, int]]) -> float:
    """R-PG-02's ``j_of``: J over pairs of (rejected for the right reason, accepted)."""
    return float(rpg02().j_of(pairs))


# ---------------------------------------------------------------- the record key


#: A term as the gate spells it in a relation: ``heat_dissipation(electrical.heater)``.
SPELLED = re.compile(r"(?<![A-Za-z0-9_.])([a-z][a-z0-9_]*)\(([a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+)\)")


def _mentions(text: str, name: str) -> bool:
    """Whether ``text`` names ``name``, as the identifier or in words (``_`` read as a space)."""
    if re.search(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])", text):
        return True
    words = name.replace("_", " ")
    return bool(re.search(rf"(?<![A-Za-z0-9]){re.escape(words)}(?![A-Za-z0-9])", text, re.I))


def record_nodes(record: dict[str, Any]) -> set[str]:
    """Every node a record names: its node, its module, and its details' nodes."""
    details = record.get("details") or {}
    found = {record.get("node"), record.get("module")}
    found |= set(details.get("contributing", ()))
    found |= {t.get("node_id") for t in details.get("terms", ())}
    found |= {i.get("node_id") for i in details.get("inputs", ())}
    found |= {r.get("support") for r in (*details.get("solved", ()), *details.get("declared", ()))}
    return {n for n in found if isinstance(n, str)}


def record_names(
    record: dict[str, Any], quantities: Mapping[str, Iterable[str]]
) -> tuple[str, ...]:
    """The names of a record's quantities, sorted, by one rule.

    Every name its details list (``quantities``, a term's or an input's ``name``); every name
    its message or its details' expression spells as a term, ``name(node)``, as the gate spells
    a relation; and every quantity of a node the record names (``quantities`` maps a node to its
    quantity names in the graph the record was made on) that its message or expression mentions,
    as the identifier or in words.
    """
    details = record.get("details") or {}
    found = set(details.get("quantities", ()))
    found |= {t["name"] for t in details.get("terms", ())}
    found |= {i["name"] for i in details.get("inputs", ())}
    text = " ".join([record.get("message") or "", str(details.get("expression") or "")])
    found |= {m.group(1) for m in SPELLED.finditer(text)}
    for node in record_nodes(record):
        for name in quantities.get(node, ()):
            if _mentions(text, name):
                found.add(name)
    return tuple(sorted(found))


def record_key(record: dict[str, Any], quantities: Mapping[str, Iterable[str]]) -> tuple[Any, ...]:
    """§4's record key: check, scope, node, sorted quantity names; and a propagation's unwritten."""
    key: tuple[Any, ...] = (
        record["name"],
        record["scope"],
        record.get("node") or "",
        record_names(record, quantities),
    )
    if record["name"] == "propagation":
        key += (tuple(sorted((record.get("details") or {}).get("unwritten", ()))),)
    return key


def graph_quantities(
    base: Iterable[dict[str, Any]], patch: Iterable[dict[str, Any]] = ()
) -> dict[str, set[str]]:
    """Each node's quantity names in the base with a patch written over it."""
    nodes = {n["id"]: n for n in base}
    nodes.update({n["id"]: n for n in patch})
    return {nid: set(n.get("quantities") or {}) for nid, n in nodes.items()}


def known_limits(record: dict[str, Any], names: Iterable[str]) -> list[str]:
    """The §9 limits a failing record matches by key."""
    have = set(names)
    return [
        lid
        for lid, (check, scope, want) in KNOWN_LIMITS.items()
        if record["name"] == check and (scope is None or record["scope"] == scope) and want <= have
    ]


def vocabulary_relations(record: dict[str, Any], names: Iterable[str]) -> list[str]:
    """R7 item 3's three relations a failing record matches by key."""
    have = set(names)
    found = []
    if record["name"] == "conservation" and any(n.endswith("_mass") and n != "mass" for n in have):
        found.append("conservation, a name ending in _mass")
    if record["name"] == "equilibrium" and have & {"torque_peak", "reaction_moment"}:
        found.append("equilibrium, torque_peak or reaction_moment")
    if record["name"] == "equilibrium" and "supported_mass" in have:
        found.append("equilibrium, supported_mass")
    return found


# ---------------------------------------------------------------- one item


def outcomes(result: dict[str, Any], outcome: str) -> list[dict[str, Any]]:
    """A gate result's records of one outcome."""
    return [r for r in result.get("checks", ()) if r.get("outcome") == outcome]


def score_item(
    injected: dict[str, Any],
    twin: dict[str, Any],
    changed: frozenset[str],
    q_injected: Mapping[str, Iterable[str]],
    q_twin: Mapping[str, Iterable[str]],
    expected_check: str,
) -> dict[str, Any]:
    """§4.1 on one injected item and its twin.

    R_gate: a failing record that intersects what the injection changes and has no key-equal
    failing record on the twin. R_02: the same without the twin condition.
    """
    fails = outcomes(injected, "fail")
    twin_keys = {record_key(r, q_twin) for r in outcomes(twin, "fail")}
    near = [r for r in fails if intersects(r, changed)]
    right = [r for r in near if record_key(r, q_injected) not in twin_keys]
    warned = bool(outcomes(injected, "warn"))
    return {
        "R_gate": int(bool(right)),
        "R_02": int(bool(near)),
        "caught": int(bool(fails)),
        "warned": int(warned),
        "caught_or_warned": int(bool(fails) or warned),
        "caught_elsewhere": int(bool(fails) and not near),
        "expected_check_failed": int(any(r["name"] == expected_check for r in fails)),
        "failing_checks": sorted({r["name"] for r in fails}),
    }


def score_twin(
    twin: dict[str, Any], continuous: frozenset[str], q_twin: Mapping[str, Iterable[str]]
) -> dict[str, Any]:
    """§4.2 on one clean twin: TF, TF without stated headroom, the keys and their matches."""
    fails = outcomes(twin, "fail")
    keyed = []
    for r in fails:
        names = record_names(r, q_twin)
        keyed.append(
            {
                "key": list(record_key(r, q_twin)),
                "known_limits": known_limits(r, names),
                "vocabulary_relations": vocabulary_relations(r, names),
                "stated_headroom": is_stated_headroom(r, continuous),
            }
        )
    warns = outcomes(twin, "warn")
    return {
        "TF": int(bool(fails)),
        "TF_without_stated_headroom": int(any(not k["stated_headroom"] for k in keyed)),
        "failing": keyed,
        "warn": dict(Counter(warn_name(r) for r in warns)),
    }


def warn_name(record: dict[str, Any]) -> str:
    """A ``warn`` record's check, and its law for the laws check."""
    law = (record.get("details") or {}).get("law_id")
    return f"{record['name']}:{law}" if record["name"] == "laws" and law else record["name"]


def continuous_limits(corpus: Any, patch_nodes: Iterable[dict[str, Any]]) -> frozenset[str]:  # noqa: ANN401
    """The nodes whose ``current_limit`` cites a continuous rating, in the base with the patch."""
    from physgate.gate.units import PINT_ERRORS, UnitRefusedError, parse

    graph = {n["id"]: n for n in corpus.base.nodes}
    graph.update({n["id"]: n for n in patch_nodes})
    found = set()
    for node_id, payload in graph.items():
        q = (payload.get("quantities") or {}).get("current_limit")
        if not q:
            continue
        try:
            written = parse(q["value"], q["unit"])
        except (UnitRefusedError, *PINT_ERRORS):
            continue
        if continuous_rows(corpus, str(q["source"]), written):
            found.add(node_id)
    return frozenset(found)


# ---------------------------------------------------------------- statistics


def _wilson_exact(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / d
    h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def newcombe(k1: int, n1: int, k2: int, n2: int) -> list[float]:
    """Newcombe's hybrid score interval at 95 % for p1 − p2, two independent proportions."""
    p1, p2 = k1 / n1, k2 / n2
    l1, u1 = _wilson_exact(k1, n1)
    l2, u2 = _wilson_exact(k2, n2)
    d = p1 - p2
    lo = d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2)
    hi = d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)
    return [lo, hi]


def label(k1: int, n1: int, k2: int, n2: int) -> str:
    """§6.2's fixed label of p1 against p2: "higher", "lower" or "not resolved"."""
    if n1 == 0 or n2 == 0:
        return "not resolved"
    lo, hi = newcombe(k1, n1, k2, n2)
    if lo > 0:
        return "higher"
    if hi < 0:
        return "lower"
    return "not resolved"


def first_higher(n: int, k_ref: int, n_ref: int) -> int | None:
    """The smallest count of ``n`` that labels "higher" against ``k_ref`` of ``n_ref``."""
    return next((k for k in range(n + 1) if label(k, n, k_ref, n_ref) == "higher"), None)


def first_lower(n: int, k_ref: int, n_ref: int) -> int | None:
    """The largest count of ``n`` that labels "lower" against ``k_ref`` of ``n_ref``."""
    return next((k for k in range(n, -1, -1) if label(k, n, k_ref, n_ref) == "lower"), None)


def first_label_counts() -> list[dict[str, Any]]:
    """§2.1's table of the first counts that label, by the function the tally labels with."""
    rows: list[dict[str, Any]] = []

    def row(what: str, n: int, k_ref: int, n_ref: int) -> None:
        hi, lo = first_higher(n, k_ref, n_ref), first_lower(n, k_ref, n_ref)
        rows.append(
            {
                "comparison": what,
                "n": n,
                "reference": f"{k_ref} of {n_ref}",
                "higher_at": hi,
                "lower_at": lo,
                "points_higher": None if hi is None else round(100 * (hi / n - k_ref / n_ref)),
                "points_lower": None if lo is None else round(100 * (lo / n - k_ref / n_ref)),
            }
        )

    for k in (0, 2, 5, 10):
        row("twin failures, pooled in-class (60) against rb (20)", 60, k, 20)
    for k in (0, 2, 5):
        row("twin failures, two in-class systems (40) against rb (20)", 40, k, 20)
    for k in (0, 2, 5):
        row("he (20) against rb (20)", 20, k, 20)
    row("non-propagation, pooled in-class (45) against the anchor (60)", 45, 16, 60)
    row("non-propagation, pooled in-class (45) against rb (15)", 45, 4, 15)
    for k in (5, 10):
        row("one class, pooled in-class (15) against the anchor (20)", 15, k, 20)
    row("one class, one system (5) against the anchor (20)", 5, 10, 20)
    return rows


def proportion(k: int, n: int) -> dict[str, Any]:
    """K of n, with its Wilson interval."""
    return {"k": k, "n": n, "rate": None if n == 0 else round(k / n, 4), "wilson": wilson(k, n)}


def compared(k1: int, n1: int, k2: int, n2: int) -> dict[str, Any]:
    """A difference of proportions with Newcombe's interval and §6.2's label."""
    if n1 == 0 or n2 == 0:
        return {"label": "not resolved", "interval": None, "first": [k1, n1], "second": [k2, n2]}
    lo, hi = newcombe(k1, n1, k2, n2)
    return {
        "first": [k1, n1],
        "second": [k2, n2],
        "difference": round(k1 / n1 - k2 / n2, 4),
        "interval": [round(lo, 4), round(hi, 4)],
        "label": label(k1, n1, k2, n2),
    }


def percentiles(values: list[float]) -> list[float]:
    """The 2.5th and 97.5th percentiles, nearest rank on the sorted draws."""
    s = sorted(values)
    lo = s[math.floor(0.025 * (len(s) - 1))]
    hi = s[math.ceil(0.975 * (len(s) - 1))]
    return [round(lo, 4), round(hi, 4)]


def boot(
    stat: Callable[[random.Random], float], draws: int, seed: int = BOOTSTRAP_SEED
) -> list[float]:
    """The bootstrap interval of ``stat``: ``draws`` draws at seed 103, one stream."""
    rng = random.Random(seed)
    return percentiles([stat(rng) for _ in range(draws)])


def resample(rng: random.Random, n: int) -> list[int]:
    """``n`` indices drawn with replacement."""
    return [rng.randrange(n) for _ in range(n)]


def j_interval(pairs: list[tuple[int, int]], draws: int) -> list[float]:
    """J_gate's interval: the pairs (an injected item with its twin) resampled."""
    if not pairs:
        return []
    return boot(lambda rng: j_of([pairs[i] for i in resample(rng, len(pairs))]), draws)


# ---------------------------------------------------------------- coverage


def tier(name: str) -> str:
    """§4.4's tier of a quantity name: named, read by suffix, or unknown."""
    from physgate.gate.catalogue import QUANTITIES, kind_of

    if name in QUANTITIES:
        return "named"
    return "read_by_suffix" if kind_of(name) is not None else "unknown"


def evaluated_pairs(base: Any, patch: Any, into: Path) -> set[tuple[str, str]]:  # noqa: ANN401
    """The (node, quantity) pairs that enter a relation instance with nothing missing.

    By the gate's own ``relations.instances`` at ``G``, on the base with the patch written over
    it. That function forms neither the laws' instances nor the timing relations.
    """
    from physgate.evaluation.inject.materialise import materialise
    from physgate.gate.graph import GraphView
    from physgate.gate.relations import instances

    made = materialise(base, patch, into)
    view = GraphView.read(made.graph_root, base_revision=made.baseline)
    found: set[tuple[str, str]] = set()
    for inst in instances(view):
        if not inst.missing:
            found |= {(r.node, r.name) for r in inst.refs()}
    return found


def coverage(
    nodes: Iterable[dict[str, Any]],
    evaluated: set[tuple[str, str]],
    only: Iterable[str] | None = None,
) -> dict[str, Any]:
    """K_share, K_kind and K_eval over (node, quantity) pairs, with the tiers' counts."""
    keep = None if only is None else set(only)
    pairs = [
        (n["id"], q)
        for n in nodes
        if keep is None or n["id"] in keep
        for q in (n.get("quantities") or {})
    ]
    tiers = Counter(tier(q) for _, q in pairs)
    total = len(pairs)
    named, suffix = tiers.get("named", 0), tiers.get("read_by_suffix", 0)
    entering = sum(p in evaluated for p in pairs)
    return {
        "pairs": total,
        "named": named,
        "read_by_suffix": suffix,
        "unknown": tiers.get("unknown", 0),
        "entering_a_relation": entering,
        "K_share": None if not total else round(named / total, 4),
        "K_kind": None if not total else round((named + suffix) / total, 4),
        "K_eval": None if not total else round(entering / total, 4),
        "unknown_names": sorted({q for _, q in pairs if tier(q) == "unknown"}),
        "suffix_names": sorted({q for _, q in pairs if tier(q) == "read_by_suffix"}),
    }


def changed_coverage(per_revision: list[dict[str, int]], draws: int) -> dict[str, Any]:
    """The three K over the nodes the revisions change, pooled, with a bootstrap over revisions."""
    if not per_revision:
        return {"revisions": 0}

    def ks(rows: list[dict[str, int]]) -> dict[str, float | None]:
        total = sum(r["pairs"] for r in rows)
        if not total:
            return {"K_share": None, "K_kind": None, "K_eval": None}
        return {
            "K_share": sum(r["named"] for r in rows) / total,
            "K_kind": sum(r["named"] + r["read_by_suffix"] for r in rows) / total,
            "K_eval": sum(r["entering_a_relation"] for r in rows) / total,
        }

    out: dict[str, Any] = {"revisions": len(per_revision)}
    point = ks(per_revision)
    for name in ("K_share", "K_kind", "K_eval"):

        def stat(rng: random.Random, name: str = name) -> float:
            value = ks([per_revision[i] for i in resample(rng, len(per_revision))])[name]
            return 0.0 if value is None else value

        value = point[name]
        out[name] = None if value is None else round(value, 4)
        out[f"{name}_interval"] = boot(stat, draws)
    return out


# ---------------------------------------------------------------- the per-check table


def check_table(results: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Per check, over every record given: fail; pass, evaluated, nothing in scope; unchecked; warn.

    Each law's instances evaluated and its unchecked records with their reasons; the equilibrium
    check's judged instances.
    """
    table = {
        c: {"fail": 0, "pass": 0, "evaluated": 0, "nothing_in_scope": 0, "unchecked": 0, "warn": 0}
        for c in CHECKS
    }
    laws: dict[str, dict[str, Any]] = {}
    for result in results:
        for r in result.get("checks", ()):
            row = table[r["name"]]
            details = r.get("details") or {}
            outcome = r["outcome"]
            row[outcome] += 1
            if outcome == "pass":
                ev = int(details.get("evaluated", 0))
                row["evaluated"] += ev
                row["nothing_in_scope"] += ev == 0
            if r["name"] == "laws" and details.get("law_id"):
                law = laws.setdefault(
                    details["law_id"], {"evaluated": 0, "unchecked": 0, "reasons": Counter()}
                )
                if outcome == "unchecked":
                    law["unchecked"] += 1
                    law["reasons"][r.get("message") or ""] += 1
                else:
                    law["evaluated"] += int(details.get("evaluated", 0))
    judged = table["equilibrium"]["evaluated"] + table["equilibrium"]["fail"]
    return {
        "per_check": table,
        "laws": {k: {**v, "reasons": dict(v["reasons"])} for k, v in sorted(laws.items())},
        "equilibrium_judged_instances": judged,
    }


# ---------------------------------------------------------------- the criteria


#: §6.2: "Every pooled bound is printed with the words 'assuming independent twins'."
INDEPENDENT_TWINS = "assuming independent twins"
#: §7: a system not measured reads so; so does a pooled figure over no system measured.
NOT_MEASURED = "not measured"


def pooled(k: int, n: int, systems: Iterable[str]) -> dict[str, Any] | str:
    """A figure pooled over systems: k of n, its Wilson interval, its systems and §6.2's words.

    Over no system there is no figure: it reads "not measured".
    """
    names = list(systems)
    if not names:
        return NOT_MEASURED
    return {**proportion(k, n), "systems": names, "note": INDEPENDENT_TWINS}


def anchor_pooled(k: int, n: int) -> dict[str, Any]:
    """The anchor at ``G``: its two published corpora pooled, so with §6.2's words too."""
    return {**proportion(k, n), "corpora": "v1 and fresh-v1", "note": INDEPENDENT_TWINS}


def g1(tf: Mapping[str, tuple[int, int]], measured: set[str]) -> dict[str, Any]:
    """G1: TF = 0 over the in-class systems measured; decided with at least one."""
    systems = [s for s in IN_CLASS if s in measured]
    if not systems:
        return {"verdict": "not decided", "systems": []}
    k = sum(tf[s][0] for s in systems)
    n = sum(tf[s][1] for s in systems)
    return {
        "verdict": "met" if k == 0 else "not met",
        "systems": systems,
        "TF": [k, n],
        "TF_pooled": pooled(k, n, systems),
    }


def g2(tf: Mapping[str, tuple[int, int]], measured: set[str]) -> dict[str, Any]:
    """G2: TF = 0 on ``he``; decided when ``he`` is measured."""
    if "he" not in measured:
        return {"verdict": "not decided"}
    k, n = tf["he"]
    return {"verdict": "met" if k == 0 else "not met", "TF": [k, n]}


def g4(prop: Mapping[str, tuple[int, int]], measured: set[str]) -> dict[str, Any]:
    """G4: propagation R_gate over the measured systems but ``rb`` ≥ 0.839; needs two of them."""
    systems = [s for s in OTHERS if s in measured]
    k = sum(prop[s][0] for s in systems)
    n = sum(prop[s][1] for s in systems)
    figure = {"systems": systems, "R_gate": [k, n], "R_gate_pooled": pooled(k, n, systems)}
    if len(systems) < G4_MIN_SYSTEMS:
        return {"verdict": "not decided", **figure}
    met = n > 0 and Fraction(k, n) >= G4_BOUND
    return {"verdict": "met" if met else "not met", **figure}


def smallest_fall(n: int, k_ref: int, n_ref: int) -> int | None:
    """The smallest fall, in points, that would label "lower" at ``n`` against the reference."""
    lo = first_lower(n, k_ref, n_ref)
    return None if lo is None else round(100 * (k_ref / n_ref - lo / n))


def catch_words(l_rb: str, l_a: str, l_p: str, fall_points: int | None) -> str:
    """§6.3's reading table: what a pattern of labels may be called, fixed in advance."""
    if l_rb == "lower" and l_a == "lower":
        return "lower than the robot's, under the same protocol and against its published sets"
    if l_rb == "lower":
        return "lower than the robot's under the same protocol"
    if l_rb == "not resolved" and l_a == "lower":
        words = (
            "lower than the robot's published sets at the same gate; not distinguishable from "
            "the robot under this protocol at this size, so the fall is not attributed to the "
            "design"
        )
        if l_p == "lower":
            words += "; the protocol lowers the robot's own rate"
        return words
    if l_rb == "not resolved" and l_a == "not resolved":
        about = (
            "no fall" if fall_points is None else f"a fall smaller than about {fall_points} points"
        )
        return f"no difference shown at this size; {about} would not show"
    named = [w for w, lab in (("rb", l_rb), ("the anchor at G", l_a)) if lab == "higher"]
    return "higher than " + " and ".join(named) + ", with both figures"


def catch_reading(
    in_class: tuple[int, int],
    rb: tuple[int, int],
    anchor: tuple[int, int],
    systems: Iterable[str] = (),
) -> dict[str, Any]:
    """L_rb, L_a and L_p for one figure, and its words.

    With no in-class system measured (``in_class`` of 0 items) there is no pooled figure to set
    beside the references: the reading is "not measured", never "no difference shown".
    """
    l_p = compared(*rb, *anchor)
    beside = {"rb": proportion(*rb), "anchor": anchor_pooled(*anchor), "L_p": l_p}
    if in_class[1] == 0:
        return {"in_class_pooled": NOT_MEASURED, **beside, "words": NOT_MEASURED}
    l_rb = compared(*in_class, *rb)
    l_a = compared(*in_class, *anchor)
    fall = smallest_fall(in_class[1], *rb) if rb[1] else None
    return {
        "in_class_pooled": {
            **proportion(*in_class),
            "systems": list(systems),
            "note": INDEPENDENT_TWINS,
        },
        **beside,
        "L_rb": l_rb,
        "L_a": l_a,
        "words": catch_words(l_rb["label"], l_a["label"], l_p["label"], fall),
    }


# ---------------------------------------------------------------- one system


def read_records(path: Path) -> list[dict[str, Any]]:
    """A gate pass's record lines."""
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def system_items(
    corpus: Any,
    records: list[dict[str, Any]],
    draws: int,
    work: Path | None = None,  # noqa: ANN401
) -> dict[str, Any]:
    """Every §4 figure of one corpus from its gate records.

    ``records`` hold this corpus's lines: ``side`` ``base``, ``injected`` or ``twin``, with
    ``artefact`` and ``result``.
    """
    by = {(r["side"], r.get("artefact")): r["result"] for r in records}
    base_q = graph_quantities(corpus.base.nodes)
    items: list[dict[str, Any]] = []
    for a in corpus.artefacts:
        injected, twin = by.get(("injected", a.id)), by.get(("twin", a.id))
        if injected is None or twin is None:
            raise TallyError(f"{a.id}: the pass holds no record of the item or of its twin")
        edge = (a.edge.source, a.edge.target) if a.edge is not None else None
        changed = changed_nodes(a.clean.nodes, a.injected.nodes, edge)
        q_inj = graph_quantities(corpus.base.nodes, a.injected.nodes)
        q_twin = graph_quantities(corpus.base.nodes, a.clean.nodes)
        scored = score_item(injected, twin, changed, q_inj, q_twin, a.expected_check)
        scored["injected_vocabulary_relations"] = sorted(
            {
                m
                for r in outcomes(injected, "fail")
                for m in vocabulary_relations(r, record_names(r, q_inj))
            }
        )
        tw = score_twin(twin, continuous_limits(corpus, a.clean.nodes), q_twin)
        items.append(
            {
                "id": a.id,
                "class": a.error_class,
                "role": a.assigned_role,
                **scored,
                "TF": tw["TF"],
                "TF_without_stated_headroom": tw["TF_without_stated_headroom"],
                "twin_failing": tw["failing"],
                "twin_warn": tw["warn"],
            }
        )
    base_result = by.get(("base", None))
    out: dict[str, Any] = {"items": items, "n": len(items)}
    out["figures"] = figures(items, draws)
    out["checks"] = {
        "twins": check_table(by[("twin", a.id)] for a in corpus.artefacts),
        "injected": check_table(by[("injected", a.id)] for a in corpus.artefacts),
        "base": check_table([base_result] if base_result else []),
    }
    if base_result is not None:
        fails = outcomes(base_result, "fail")
        out["base_failing_keys"] = [list(record_key(r, base_q)) for r in fails]
        named = [(r, record_names(r, base_q)) for r in fails]
        out["base_matches"] = {
            "known_limits": dict(Counter(m for r, n in named for m in known_limits(r, n))),
            "vocabulary_relations": dict(
                Counter(m for r, n in named for m in vocabulary_relations(r, n))
            ),
        }
        out["base_warn"] = dict(Counter(warn_name(r) for r in outcomes(base_result, "warn")))
    out["twin_warn"] = dict(sum((Counter(i["twin_warn"]) for i in items), Counter()))
    out["vocabulary_relation_catches_on_injected"] = dict(
        Counter(m for i in items for m in i["injected_vocabulary_relations"])
    )
    if work is not None:
        out["coverage"] = coverage_of(corpus, work, draws)
    return out


def figures(items: list[dict[str, Any]], draws: int) -> dict[str, Any]:
    """R_gate, R_02, caught, TF and A per class, per role and in total; J_gate with its interval."""

    def count(rows: list[dict[str, Any]], key: str) -> tuple[int, int]:
        return sum(r[key] for r in rows), len(rows)

    out: dict[str, Any] = {}
    for key in ("R_gate", "R_02", "caught", "warned", "caught_or_warned", "caught_elsewhere"):
        out[key] = proportion(*count(items, key))
        out[f"{key}_per_class"] = {
            c: proportion(*count([i for i in items if i["class"] == c], key)) for c in CLASSES
        }
        out[f"{key}_non_propagation"] = proportion(
            *count([i for i in items if i["class"] in NON_PROPAGATION], key)
        )
    roles = sorted({i["role"] for i in items})
    out["R_gate_per_role"] = {
        role: proportion(*count([i for i in items if i["role"] == role], "R_gate"))
        for role in roles
    }
    caught = [i for i in items if i["caught"]]
    out["expected_check_among_caught"] = proportion(*count(caught, "expected_check_failed"))
    tf = count(items, "TF")
    out["TF"] = proportion(*tf)
    out["TF_without_stated_headroom"] = proportion(*count(items, "TF_without_stated_headroom"))
    out["A_gate"] = None if not items else round(1 - tf[0] / tf[1], 4)
    pairs = [(i["R_gate"], 1 - i["TF"]) for i in items]
    out["J_gate"] = None if not pairs else round(j_of(pairs), 4)
    out["J_gate_interval"] = j_interval(pairs, draws)
    out["known_limit_matches"] = dict(
        Counter(m for i in items for f in i["twin_failing"] for m in f["known_limits"])
    )
    out["vocabulary_relation_matches_on_twins"] = dict(
        Counter(m for i in items for f in i["twin_failing"] for m in f["vocabulary_relations"])
    )
    return out


def coverage_of(corpus: Any, work: Path, draws: int) -> dict[str, Any]:  # noqa: ANN401
    """§4.4 on a corpus's base and on the nodes its clean revisions change."""
    base_eval = evaluated_pairs(corpus.base, None, work / "coverage-base")
    out: dict[str, Any] = {"base": coverage(corpus.base.nodes, base_eval)}
    given = {n["id"]: json.dumps(n, sort_keys=True) for n in corpus.base.nodes}
    rows = []
    for a in corpus.artefacts:
        nodes = [n for n in a.clean.nodes if given.get(n["id"]) != json.dumps(n, sort_keys=True)]
        ev = evaluated_pairs(corpus.base, a.clean, work / f"coverage-{a.id}")
        rows.append(coverage(nodes, ev))
    out["changed_nodes"] = changed_coverage(rows, draws)
    return out


# ---------------------------------------------------------------- base returns (§4.3)


def base_returns(authoring: Path, system: str) -> dict[str, Any]:
    """§4.3 from checks.py's log: base designs written, and those the gate returned at least once.

    Each attempt's first ``base.json`` is one base design; it counts once, whatever its rounds.
    """
    root = authoring / system
    attempts = sorted(p for p in root.glob("attempt-*") if p.is_dir()) if root.is_dir() else []
    rows = []
    for a in attempts:
        log = a / "base_checks.jsonl"
        lines = read_records(log) if log.is_file() else []
        returned = [ln for ln in lines if ln.get("returned_by_gate")]
        rows.append(
            {
                "attempt": a.name,
                "rounds": len(lines),
                "returned_by_gate": bool(returned),
                "turn_1_guard_failures": sum(bool(ln.get("turn_1_guard_failure")) for ln in lines),
                "checks": dict(Counter(f["check"] for ln in lines for f in ln.get("facts", ()))),
                "gate_keys": [k for ln in returned for k in ln.get("gate_keys", ())],
            }
        )
    written = len(rows)
    k = sum(bool(r["returned_by_gate"]) for r in rows)
    return {"base_designs": written, "returned": k, "BR": proportion(k, written), "attempts": rows}


def base_round(path: Path) -> int | None:
    """The round of a ``base-round-<k>.json`` snapshot, or ``None`` for any other name."""
    m = re.fullmatch(r"base-round-([0-9]+)\.json", path.name)
    return None if m is None else int(m.group(1))


def first_base(authoring: Path, system: str, manifest: str) -> bytes | None:
    """The writer's first ``base.json`` of the attempt whose set passed (§4.4).

    The first is the snapshot of the lowest round ``checks.py`` logged (``commands.md`` counts
    rounds from 1).
    """
    for a in sorted((authoring / system).glob("attempt-*")):
        said = a / "set.json"
        if said.is_file() and json.loads(said.read_text()).get("manifest_sha256") == manifest:
            rounds = {k: p for p in a.glob("base-round-*.json") if (k := base_round(p)) is not None}
            return rounds[min(rounds)].read_bytes() if rounds else None
    return None


# ---------------------------------------------------------------- the sheet's size (§6.4 item 11)


def sheet_size(record: Mapping[str, Any], sheet: bytes, system: str) -> dict[str, Any]:
    """§6.4 item 11 from a "Sheets filled" record, held to the set's own sheet.

    Raises:
        TallyError: the record is another system's, was taken on another sheet, or lacks a count.
    """
    if record.get("system") != system:
        raise TallyError(f"{system}'s sheet record is not {system}'s")
    if record.get("sources_sha256") != sha256_bytes(sheet):
        raise TallyError(f"{system}'s sheet record was not taken on gen-v1-{system}'s sheet")
    counts = record.get("counts") or {}
    if not all(isinstance(counts.get(k), int) for k in SHEET_SIZE):
        raise TallyError(f"{system}'s sheet record lacks its counts")
    return {k: counts[k] for k in SHEET_SIZE}


def sizes_of(per: Mapping[str, Any], systems: Iterable[str]) -> dict[str, Any]:
    """The sheet sizes of ``systems``, set beside a figure that reads them."""
    return {s: (per.get(s) or {}).get("sheet_size") for s in systems}


# ---------------------------------------------------------------- the authoring record (item 10)


def _json_file(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise TallyError(f"{path.name} is not a JSON object")
    return data


def _hours(start: str, end: str) -> float:
    a, b = _instant(start), _instant(end)
    return round((b - a).total_seconds() / 3600, 4)


def session_turns(session: Path) -> list[dict[str, Any]]:
    """One session's turns, in order: each outcome with its audit's failures.

    Only ``turns/*.outcome.json`` and ``turns/*.audit.json`` are read.
    """
    out = []
    for path in (session / "turns").glob("*.outcome.json"):
        outcome = _json_file(path)
        audit = path.with_name(path.name.replace(".outcome.json", ".audit.json"))
        failed = _json_file(audit).get("failed", []) if audit.is_file() else None
        out.append({**outcome, "audit_failed": failed})
    return sorted(out, key=lambda t: int(t["turn"]))


def authoring_record(runs: Path, authoring: Path, system: str) -> dict[str, Any]:
    """§6.4 item 10 for one pair, from ``session.py``'s turn records and ``checks.py``'s log.

    - **sessions**: the writer's (``W-<k>``) and error sessions (``E-<k>``) of every attempt;
      **restarts** are the attempts after the first, **replacements** the error sessions after an
      attempt's first;
    - **turns**: the turns of work (one message each) and the model turns they report;
      **fact rounds**: the turns given a facts message;
    - **resumes by kind**: a turn given ``resume.txt``, by the cut of the turn before it in its
      session; **cuts by kind**; **audit failures by kind**, the turn-1 guard's (``checks.py``'s
      log) apart; **tokens**, summed over the turns that report them;
    - **restarts** by the route each restarted attempt's ``route.txt`` names; route 6's spend no
      restart and are counted apart, an attempt with no route is counted and listed;
    - **route 4's audit failures**: the pair's usage-limit cuts that :func:`route_4_repeat` reads
      as repeated, from ``session.py``'s cut record; counted under their own kind, never twice;
    - **the wall clock**: from the first turn's start to the end of the pair's last check (or of
      its last turn, if that is later), both times printed; and the hours the turns ran.
    """
    root = runs / system
    attempts = sorted(
        (p for p in root.glob("attempt-*") if p.is_dir() and attempt_number(p) is not None),
        key=lambda p: attempt_number(p) or 0,
    ) if root.is_dir() else []  # fmt: skip
    sessions = 0
    replacements = 0
    turns: list[dict[str, Any]] = []
    resumes: Counter[str] = Counter()
    for a in attempts:
        for kind in ("W", "E"):
            found = sorted(p for p in a.glob(f"{kind}-*") if (p / "turns").is_dir())
            sessions += len(found)
            if kind == "E":
                replacements += max(len(found) - 1, 0)
            for session in found:
                mine = session_turns(session)
                for before, turn in zip([None, *mine], mine, strict=False):
                    if turn.get("message") == RESUME_MESSAGE:
                        resumes[str((before or {}).get("cut"))] += 1
                turns += mine
    guard = sum(
        bool(line.get("turn_1_guard_failure"))
        for a in sorted((authoring / system).glob("attempt-*"))
        if (a / "base_checks.jsonl").is_file()
        for line in read_records(a / "base_checks.jsonl")
    )
    routes = restart_routes(attempts)
    cuts = read_records(root / CUTS_RECORD) if (root / CUTS_RECORD).is_file() else []
    repeated = [
        {k: c.get(k) for k in ("utc", "attempt", "session", "turn")} | {"why": why}
        for c in cuts
        if (why := route_4_repeat(c)) is not None
    ]
    failures = Counter(
        f for t in turns for f in (t.get("audit_failed") or ()) if f != ROUTE_4_FAILURE
    )
    if repeated:
        failures[ROUTE_4_FAILURE] = len(repeated)
    tokens = [t["tokens"] for t in turns if isinstance(t.get("tokens"), int)]
    model_turns = [t["num_turns"] for t in turns if isinstance(t.get("num_turns"), int)]
    return {
        "attempts": len(attempts),
        "restarts": sum(r != FREE_RESTART_ROUTE for r in routes.values()),
        "restarts_by_route": dict(Counter(routes.values())),
        "restarts_with_no_route": sorted(a for a, r in routes.items() if r == "unrecorded"),
        "sessions": sessions,
        "replacements": replacements,
        "turns": len(turns),
        "model_turns": sum(model_turns),
        "turns_reporting_no_model_turns": len(turns) - len(model_turns),
        "fact_rounds": sum(str(t.get("message", "")).startswith(FACTS_PREFIX) for t in turns),
        "resumes": sum(resumes.values()),
        "resumes_by_kind": dict(resumes),
        "cuts_by_kind": dict(Counter(t["cut"] for t in turns if t.get("cut"))),
        "audit_failures_by_kind": dict(failures),
        "usage_limit_cuts": len(cuts),
        "route_4_repeats": repeated,
        "turns_with_no_audit": sum(t.get("audit_failed") is None for t in turns),
        "turn_1_guard_failures": guard,
        "tokens": sum(tokens),
        "turns_reporting_no_tokens": len(turns) - len(tokens),
        "wall_clock": wall_clock(turns, check_times(authoring, system)),
    }


def attempt_number(path: Path) -> int | None:
    """The ``n`` of an ``attempt-<n>`` folder, or ``None`` for any other name."""
    m = re.fullmatch(r"attempt-([1-9][0-9]*)", path.name)
    return None if m is None else int(m.group(1))


def restart_routes(attempts: list[Path]) -> dict[str, str]:
    """Each restarted attempt's route (``route.txt``): ``2``, ``6``, or ``unrecorded``.

    The first attempt is no restart. A ``route.txt`` naming any other route reads as written.
    """
    out = {}
    for a in attempts:
        if attempt_number(a) == 1:
            continue
        given = a / ROUTE_FILE
        out[a.name] = given.read_text().strip() if given.is_file() else "unrecorded"
    return out


def route_4_repeat(cut: Mapping[str, Any]) -> str | None:
    """Route 4: whether a usage-limit cut is an audit failure of its turn, and why; else ``None``.

    It is when the cut turn resumed a turn the usage limit had cut (the resumed turn cut again),
    or when its session had already used its 2 usage-limit resumes (the session's third cut).
    ``cut`` is one line of ``session.py``'s cut record.
    """
    if cut.get("message") == RESUME_MESSAGE and cut.get("cut_before") == "usage_limit":
        return "the resumed turn was cut by a usage limit again"
    if int(cut.get("cut_in_session") or 0) > LIMIT_RESUMES:
        return "the session had used its 2 usage-limit resumes"
    return None


def check_times(authoring: Path, system: str) -> list[str]:
    """The time of every check ``checks.py`` logged for a pair, each written when it ended."""
    out = []
    for a in (authoring / system).glob("attempt-*"):
        for name in ("base_checks.jsonl", "revision_checks.jsonl", "injection_checks.jsonl"):
            if (a / name).is_file():
                out += [str(ln["utc"]) for ln in read_records(a / name) if ln.get("utc")]
    return out


def _instant(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def wall_clock(turns: list[dict[str, Any]], checks: list[str]) -> dict[str, Any] | None:
    """A pair's wall clock: from its first turn's start to the end of its last check.

    The last check is the procedure's last step; were a turn to end later (a pair cut before its
    checks), the end is that turn's. Both ends are printed, with which one closed it.
    """
    started = sorted((t["started_utc"] for t in turns if t.get("started_utc")), key=_instant)
    if not started:
        return None
    turn_ends = sorted((t["ended_utc"] for t in turns if t.get("ended_utc")), key=_instant)
    last_check = max(checks, key=_instant) if checks else None
    last_turn = turn_ends[-1] if turn_ends else None
    ends = [e for e in (last_check, last_turn) if e is not None]
    end = max(ends, key=_instant) if ends else started[0]
    return {
        "started_utc": started[0],
        "ended_utc": end,
        "ended_by": "the last check" if end == last_check else "the last turn",
        "last_check_utc": last_check,
        "last_turn_ended_utc": last_turn,
        "hours": _hours(started[0], end),
        "hours_turns_ran": round(
            sum(
                _hours(t["started_utc"], t["ended_utc"])
                for t in turns
                if t.get("started_utc") and t.get("ended_utc")
            ),
            4,
        ),
    }


def clock_reading(lines: list[dict[str, Any]]) -> dict[str, Any]:
    """§6.4 item 10's clock part: every host-check finding, stop and decision, with its time.

    The clock's record holds only these, and the facts it fixed when it read them; it is
    printed whole, with counts.
    """
    return {
        "lines": lines,
        "events": dict(Counter(str(line.get("event")) for line in lines)),
        "decisions": dict(
            Counter(str(line.get("decision")) for line in lines if line.get("event") == "decision")
        ),
        "host_findings": sum(line.get("event") == "host" for line in lines),
    }


# ---------------------------------------------------------------- the whole tally


def tally(
    pass_dir: Path,
    sets: Path,
    set_filled: Mapping[str, str],
    authoring: Path,
    anchor: Mapping[str, Any],
    draws: int = BOOTSTRAP_DRAWS,
    work: Path | None = None,
    sheet_records: Mapping[str, Mapping[str, Any]] | None = None,
    runs: Path | None = None,
    clock_lines: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Every figure of §4 and §6, or "registered, not run" when ``rb`` has no passed set.

    ``sheet_records`` are the "Sheets filled" records by system, ``runs`` the authoring's place
    and ``clock_lines`` the clock's record (§6.4 items 10 and 11); each left out reads "not
    given" (the command line gives all three).

    Raises:
        TallyError: this ``tally5.py`` is not the one the pass ran under (R1), a filled set's
            manifest is not on disk, or a measured system's sheet record is missing or not its
            set's.
    """
    from physgate.evaluation.inject.corpus import Base, load_corpus

    said = json.loads((pass_dir / "pass.json").read_text())
    scripts = admitted_self(said)
    out: dict[str, Any] = {
        "seed": BOOTSTRAP_SEED,
        "draws": draws,
        "scripts": scripts,
        "first_label_counts": first_label_counts(),
        RPG02_READING: {"unknown_names": RPG02_UNKNOWN_NAMES},
        "clock": "not given" if clock_lines is None else clock_reading(clock_lines),
    }
    per: dict[str, Any] = {}
    if "rb" not in set_filled:
        # §2.6 rule 8: no criterion scored, no figure claimed; the authoring record (every
        # system's base returns included) is published as a record only. Nothing of a set is
        # read, so no per-system figure is computed.
        for system in SYSTEMS:
            per[system] = {
                "base_returns": base_returns(authoring, system),
                "authoring_record": "not given"
                if runs is None
                else authoring_record(runs, authoring, system),
                "status": "record only",
            }
        out["systems"] = per
        out["measured"] = []
        out["outcome"] = "registered, not run"
        out["why"] = "rb has no passed set (§2.6 rule 8): no criterion is scored, no figure claimed"
        return out
    records = read_records(pass_dir / "records.jsonl")
    measured: set[str] = set()
    for system in SYSTEMS:
        out_s: dict[str, Any] = {
            "base_returns": base_returns(authoring, system),
            "authoring_record": "not given"
            if runs is None
            else authoring_record(runs, authoring, system),
        }
        manifest = set_filled.get(system)
        if manifest is None:
            out_s["status"] = "not measured"
            per[system] = out_s
            continue
        corpus = load_corpus(sets / f"gen-v1-{system}")
        if corpus.manifest_sha256 != manifest:
            raise TallyError(f"gen-v1-{system}'s manifest is not \"Set filled\"'s")
        if sheet_records is None:
            out_s["sheet_size"] = "not given"
        elif system not in sheet_records:
            raise TallyError(f'{system} is measured, and its "Sheets filled" record is not given')
        else:
            sheet = (sets / f"gen-v1-{system}" / SHEET_NAME).read_bytes()
            out_s["sheet_size"] = sheet_size(sheet_records[system], sheet, system)
        mine = [r for r in records if r.get("system") == system]
        out_s.update(system_items(corpus, mine, draws, None if work is None else work / system))
        first = first_base(authoring, system, manifest)
        if first is not None and work is not None:
            try:
                base = Base.model_validate_json(first, strict=False)
            except Exception:  # noqa: BLE001 - a first base that did not load is recorded so
                out_s.setdefault("coverage", {})["first_base"] = "did not load"
            else:
                ev = evaluated_pairs(base, None, work / system / "coverage-first-base")
                out_s.setdefault("coverage", {})["first_base"] = coverage(base.nodes, ev)
        out_s["status"] = "measured"
        measured.add(system)
        per[system] = out_s
    out["systems"] = {s: {k: v for k, v in d.items() if k != "items"} for s, d in per.items()}
    out["items"] = {s: d.get("items", []) for s, d in per.items()}
    out["measured"] = sorted(measured, key=SYSTEMS.index)
    out["sheet_sizes"] = sizes_of(per, out["measured"])
    out["outcome"] = "measured"
    items = {s: per[s]["items"] for s in measured}

    def k_n(system: str, key: str, cls: Iterable[str] = CLASSES) -> tuple[int, int]:
        rows = [i for i in items[system] if i["class"] in set(cls)]
        return sum(i[key] for i in rows), len(rows)

    tf = {s: k_n(s, "TF") for s in measured}
    prop = {s: k_n(s, "R_gate", ("propagation",)) for s in measured}
    out["criteria"] = {"G1": g1(tf, measured), "G2": g2(tf, measured), "G4": g4(prop, measured)}
    others = [s for s in OTHERS if s in measured]
    in_class = [s for s in IN_CLASS if s in measured]
    for name, systems in (
        ("G1", in_class),
        ("G2", [s for s in ("he",) if s in measured]),
        ("G4", ["rb", *others]),
    ):
        out["criteria"][name]["sheet_sizes"] = sizes_of(per, systems)
    prop_02 = [k_n(s, "R_02", ("propagation",)) for s in others]
    out["criteria"]["G4"]["beside"] = {
        "R_02": pooled(sum(k for k, _ in prop_02), sum(n for _, n in prop_02), others),
        "rb": proportion(*prop["rb"]),
        "anchor_at_G": anchor_pooled(*anchor_count(anchor, "propagation")),
        "note": "the propagation check changed by 8 lines since the anchors were measured",
    }
    out["coverage_reading"] = coverage_reading(per, anchor)
    out["coverage_reading"]["sheet_sizes"] = sizes_of(per, out["measured"])
    out["drift"] = drift(anchor)
    pooled_tf = (sum(tf[s][0] for s in in_class), sum(tf[s][1] for s in in_class))
    out["control_reading"] = {
        "rb_TF": proportion(*tf["rb"]),
        "pooled_in_class_TF": pooled(*pooled_tf, in_class),
        "pooled_in_class_against_rb": compared(*pooled_tf, *tf["rb"]) if in_class else None,
        "he_against_rb": compared(*tf["he"], *tf["rb"]) if "he" in measured else None,
        "sheet_sizes": sizes_of(per, [s for s in SYSTEMS if s in measured]),
    }
    readings: dict[str, Any] = {}
    for name, cls in (("non-propagation", NON_PROPAGATION), *((c, (c,)) for c in NON_PROPAGATION)):
        in_class_kn = (
            sum(k_n(s, "R_gate", cls)[0] for s in in_class),
            sum(k_n(s, "R_gate", cls)[1] for s in in_class),
        )
        anchor_kn = anchor_count(anchor, name)
        readings[name] = catch_reading(in_class_kn, k_n("rb", "R_gate", cls), anchor_kn, in_class)
        readings[name]["sheet_sizes"] = sizes_of(per, ["rb", *in_class])
    out["catch_reading"] = readings
    pairs = [(i["R_gate"], 1 - i["TF"]) for s in in_class for i in items[s]]
    out["J_gate_pooled_in_class"] = {
        "J": NOT_MEASURED if not pairs else round(j_of(pairs), 4),
        "interval": j_interval(pairs, draws),
        "rpg02_gate_J_beside": RPG02_GATE_J,
        "note": f"{INDEPENDENT_TWINS}; printed beside R-PG-02's and deciding nothing",
        "sheet_sizes": sizes_of(per, in_class),
    }
    return out


#: §6.3's published robot anchors, at older gate trees: printed beside the anchor at ``G``.
PUBLISHED = {
    "v1": {
        "source": "R-PG-01",
        "twins_failed": [0, 40],
        "caught": [17, 40],
        "caught_per_class": {"unit": 4, "magnitude": 1, "equilibrium": 2, "propagation": 10},
        "R-PG-02_old_right_reason": [16, 40],
        "R-PG-02_old_per_class": {"unit": 4, "magnitude": 0, "equilibrium": 2, "propagation": 10},
    },
    "fresh-v1": {
        "source": "R-PG-02 fresh",
        "twins_failed": [0, 40],
        "caught": [20, 40],
        "right_reason": [20, 40],
        "per_class": {"unit": 3, "magnitude": 0, "equilibrium": 7, "propagation": 10},
    },
}


def drift(anchor: Mapping[str, Any]) -> dict[str, Any]:
    """§6.4 item 9: the anchor at ``G`` beside its published counts; deciding nothing."""
    out: dict[str, Any] = {}
    for name, published in PUBLISHED.items():
        here = (anchor.get("corpora") or {}).get(name)
        keys = ("twin_failures", "caught", "R_02", "R_02_per_class", "R_gate")
        out[name] = {
            "published": published,
            "at_G": None if here is None else {k: here.get(k) for k in keys},
        }
    return out


def _first_base(per: Mapping[str, Any], system: str) -> Mapping[str, Any] | None:
    cov = (per.get(system) or {}).get("coverage") or {}
    value = cov.get("first_base")
    return value if isinstance(value, Mapping) else None


def coverage_reading(per: Mapping[str, Any], anchor: Mapping[str, Any]) -> dict[str, Any]:
    """§6.4 item 4: each first-draft K against the reference rule fixed in advance.

    An in-class system's against the lowest of the three robot bases (``rb``'s first base and
    the anchor's two bases at ``G``); ``he``'s against the lowest in-class system's. The passed
    bases' figures are printed beside.
    """
    out: dict[str, Any] = {}
    for measure in ("K_share", "K_kind", "K_eval"):
        robots = [
            c["coverage_base"][measure]
            for c in (anchor.get("corpora") or {}).values()
            if (c.get("coverage_base") or {}).get(measure) is not None
        ]
        rb = _first_base(per, "rb")
        if rb is not None and rb.get(measure) is not None:
            robots.append(rb[measure])
        low = min(robots) if robots else None
        row: dict[str, Any] = {"lowest_robot_base": low}
        firsts: dict[str, float] = {}
        for s in IN_CLASS:
            got = _first_base(per, s)
            if got is None or got.get(measure) is None:
                continue
            firsts[s] = got[measure]
            passed = ((per.get(s) or {}).get("coverage") or {}).get("base") or {}
            row[s] = {
                "first_base": got[measure],
                "against_lowest_robot": None if low is None else round(got[measure] - low, 4),
                "passed_base": passed.get(measure),
            }
        he = _first_base(per, "he")
        low_in = min(firsts.values()) if firsts else None
        if he is not None and he.get(measure) is not None:
            row["he"] = {
                "first_base": he[measure],
                "against_lowest_in_class": None
                if low_in is None
                else round(he[measure] - low_in, 4),
            }
        out[measure] = row
    out["expectations_never_scored"] = (
        "in-class within 0.15 of the robot reference; he at least 0.10 below the lowest in-class "
        "system (both JUDGEMENT)"
    )
    return out


def anchor_count(anchor: Mapping[str, Any], figure: str) -> tuple[int, int]:
    """The anchor's R_gate count for a figure, pooled over its corpora."""
    k = n = 0
    for corpus in (anchor.get("corpora") or {}).values():
        f = (
            corpus["R_gate_non_propagation"]
            if figure == "non-propagation"
            else corpus["R_gate_per_class"][figure]
        )
        k += f["k"]
        n += f["n"]
    return k, n


def anchor_counts(
    corpus: Any, records: list[dict[str, Any]], work: Path, draws: int
) -> dict[str, Any]:  # noqa: ANN401
    """§3.3's counts for one published corpus at ``G``: nothing per item."""
    found = system_items(corpus, records, draws, work)
    f = found["figures"]
    return {
        "items": found["n"],
        "twin_failures": f["TF"],
        "R_gate": f["R_gate"],
        "R_gate_per_class": f["R_gate_per_class"],
        "R_gate_non_propagation": f["R_gate_non_propagation"],
        "R_02": f["R_02"],
        "R_02_per_class": f["R_02_per_class"],
        "caught": f["caught"],
        "coverage_base": {
            k: v
            for k, v in found["coverage"]["base"].items()
            if k not in ("unknown_names", "suffix_names")
        },
    }


def main(argv: list[str] | None = None) -> int:
    """The tally; one JSON document."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--pass", dest="pass_dir", type=Path, required=True)
    parser.add_argument("--sets", type=Path, required=True)
    parser.add_argument("--set-filled", type=Path, required=True)
    parser.add_argument("--authoring", type=Path, required=True)
    parser.add_argument("--anchor", type=Path, required=True)
    parser.add_argument("--fills", type=Path, required=True)
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--clock-record", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--draws", type=int, default=BOOTSTRAP_DRAWS)
    args = parser.parse_args(argv)
    try:
        if args.work.exists():
            raise TallyError("the work directory exists: nothing is written over")
        found = tally(
            args.pass_dir,
            args.sets,
            json.loads(args.set_filled.read_text()),
            args.authoring,
            json.loads(args.anchor.read_text()),
            args.draws,
            args.work,
            sheet_records={
                p.stem: _json_file(p) for p in sorted((args.fills / SHEETS_DIR).glob("*.json"))
            },
            runs=args.runs,
            clock_lines=read_records(args.clock_record),
        )
    except (TallyError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"refused": str(exc)}))
        return 2
    print(json.dumps(found, indent=1, sort_keys=True, default=list))
    return 0


if __name__ == "__main__":
    sys.exit(main())
