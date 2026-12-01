"""The register of ablation flags: every switch a run can be measured with or without.

The architecture makes each major component switchable on its own, so that a
component's effect can be measured by running without it (ARCH-140). A flag
exists here or it does not exist: this register names each one, the values it
may take and what each value means.

**No flag has a default, and none is read from the environment.** Each run's
value is a required parameter of the run, recorded in its configuration file
before the first action. A value the run did not record is a condition nobody
chose and no reader can see, and an ablation that silently took a default would
report a number measured under a different arm than the one it names.

One flag may be left out of a run's parameters: ``research``, which is then ``off``. An ``off``
run records nothing of it, so leaving it out and naming ``off`` are one recorded condition, and
every parameters file written before the flag gives the run it gave. Any other value is named.

A flag is added here when the switch it names is built, and not before: an
entry that nothing reads is a switch that does nothing.

One flag is not an arm a run is measured under. ``os_layer_absent: allow`` is
for development only, and it can never appear in a measured run: the evaluation
refuses every reportable run that names it, whatever the OS layer where it runs.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

_Text = Annotated[str, StringConstraints(min_length=1)]


class Flag(BaseModel):
    """One ablation switch: its name, the values it may take, and what each means."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    name: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
    values: tuple[_Text, ...]
    meanings: dict[_Text, _Text]
    architecture: Annotated[str, StringConstraints(pattern=r"^ARCH-[0-9]{3}$")]

    @model_validator(mode="after")
    def _every_value_has_one_meaning(self) -> Flag:
        if len(self.values) < 2 or len(set(self.values)) != len(self.values):
            msg = "a flag has at least two distinct values"
            raise ValueError(msg)
        if set(self.meanings) != set(self.values):
            msg = "every value of a flag, and nothing else, has a meaning"
            raise ValueError(msg)
        return self


#: The physics gate's three positions. The type is spelled out so the type
#: checker can use it; a test holds it equal to the register's entry.
GateMode = Literal["on", "off", "observe"]

GATE_MODE = Flag(
    name="gate_mode",
    values=("on", "off", "observe"),
    meanings={
        "on": "every check runs, and a blocking failure refuses the work before review",
        "off": "no check runs; the run records that the gate stage was skipped, and why",
        "observe": (
            "every check runs and every result is recorded, stamped as observed, and nothing "
            "is refused; the run that makes the gate's catches interpretable"
        ),
    },
    architecture="ARCH-140",
)

#: Whether a run acts on a person's queue decisions. Spelled out for the type checker, as
#: the gate mode is; a test holds it equal to the register's entry.
QueueDecisions = Literal["act", "record"]

QUEUE_DECISIONS = Flag(
    name="queue_decisions",
    values=("act", "record"),
    meanings={
        "act": (
            "a person's bound decision on a queue item is taken into the run where no attempt "
            "is in progress and acted on in code: an approve merges, a reject retries, fixes "
            "once or ends the subtask"
        ),
        "record": (
            "decisions are recorded in the queue's decisions file and nothing in the run acts "
            "on them; every run recorded before the switch existed reads as this, and every "
            "evaluation run uses it, so no measured outcome depends on a decision"
        ),
    },
    architecture="ARCH-133",
)

#: Whether a run's role sessions may run where the OS layer is absent. A development switch,
#: not an ablation arm: ``allow`` can never appear in a measured run, because the evaluation
#: refuses a reportable run that names it. Spelled out for the type checker, as the others are;
#: a test holds it equal to the register's entry.
OsLayerAbsent = Literal["refuse", "allow"]

OS_LAYER_ABSENT = Flag(
    name="os_layer_absent",
    values=("refuse", "allow"),
    meanings={
        "refuse": (
            "role sessions run only inside the OS layer: a run whose layer is absent is refused "
            "at its configuration, and at every run and resume, before any session starts; every "
            "run recorded before the switch existed reads as this"
        ),
        "allow": (
            "for development only: where the layer is absent, role sessions run with the text "
            "hooks alone, said on standard error and on every run's and resume's OS-layer line; "
            "a run that acts on queue decisions is refused all the same; never in a measured "
            "run, since the evaluation refuses a reportable run that names it"
        ),
    },
    architecture="ARCH-091",
)

#: Whether the plan is reviewed before anything is dispatched. Spelled out for the type checker, as
#: the others are; a test holds it equal to the register's entry.
DesignReview = Literal["off", "observe", "on", "repair:1", "repair:2", "repair:3"]


def _repair_meaning(n: int) -> str:
    times = "once" if n == 1 else f"at most {n} times"
    return (
        f"an experiment arm, named only by a reportable run: as under on, but a verdict other than "
        f"a pass is followed by a re-plan, {times}, each a decomposition call told the brief's "
        "prompt, the plan and the review's findings, and each reviewed again; a review that is no "
        "verdict, a canary in the findings or the last re-plan's review holds the run as under on, "
        "a round with no plan records a failed decomposition with no re-plan, and a round the "
        "instrument failed (its call, the library, or a review that could not run) ends "
        "decompose with no run, the rounds before it kept"
    )


DESIGN_REVIEW = Flag(
    name="design_review",
    values=("off", "observe", "on", "repair:1", "repair:2", "repair:3"),
    meanings={
        "off": (
            "the plan is not reviewed: nothing is asked of a design reviewer and nothing about a "
            "review is recorded; every run recorded before the switch existed reads as this"
        ),
        "observe": (
            "the design reviewer, on a model other than the decomposition's, judges the plan "
            "after the one call and before anything is dispatched; what it came to is recorded "
            "in the run's opening and the run proceeds whatever it says, so the verdict is "
            "measured without changing the run; every reportable run uses it unless its "
            "criteria name another value as an arm"
        ),
        "on": (
            "the design reviewer judges the plan as under observe; a verdict other than a pass, "
            "or a review that is no verdict, opens one plan_review item and holds every dispatch "
            "until a person decides it: an approve releases the run, a reject ends it with "
            "plan_rejected and no dispatch; under queue_decisions: record the item stays open "
            "and the run ends escalated. A plan refused for its own content records a failed "
            "decomposition; a failure of the instrument (the call's, the library's, or a review "
            "that could not run or be prepared) ends decompose with no run"
        ),
        **{f"repair:{n}": _repair_meaning(n) for n in (1, 2, 3)},
    },
    architecture="ARCH-060",
)


def replans(value: DesignReview) -> int:
    """How many re-plans ``value`` allows a rejected plan: N under ``repair:N``, none otherwise."""
    return int(value.removeprefix("repair:")) if value.startswith("repair:") else 0


#: Whether a run asks which parts a person has or can make. Spelled out for the type checker, as
#: the others are; a test holds it equal to the register's entry.
PartsOnHand = Literal["on", "off"]

PARTS_ON_HAND = Flag(
    name="parts_on_hand",
    values=("on", "off"),
    meanings={
        "on": (
            "the decomposition's one answer also lists the design's components, and before "
            "anything is dispatched a person decides for each whether they have it, will make "
            "it, or it is to be found; what they state of a part is written as declared "
            "quantities that no role changes and the physics gate still checks. The run holds "
            "until every part is decided, so it acts on decisions: refused without "
            "queue_decisions: act, and with it wherever the OS layer is absent"
        ),
        "off": (
            "nothing is asked and every part is found as before: the prompt, the schema and "
            "everything the run records are those of a run before the switch existed, and "
            "every run recorded before the switch existed reads as this; every evaluation run "
            "uses it, since a reportable run acts on no decision"
        ),
    },
    architecture="ARCH-122",
)

#: Whether a paired reviewer's session may compact its conversation. Spelled out for the type
#: checker, as the others are; a test holds it equal to the register's entry.
ReviewCompaction = Literal["on", "off"]

REVIEW_COMPACTION = Flag(
    name="review_compaction",
    values=("on", "off"),
    meanings={
        "on": (
            "a review session that nears its model's context window compacts its conversation "
            "and carries on: its verdict is a verdict, recorded with the number of compactions "
            "before it and the context size before each; after each compaction the reviewer is "
            "told again where its material is and which markers it must judge, and its verdict "
            "is refused until it has read the rubric again in full. A review that still "
            "outgrows the window reaches no verdict"
        ),
        "off": (
            "every review session runs with the binary's compaction switched off, and a review "
            "that meets its window reaches no verdict: everything the run records is that of a "
            "run before the switch existed, and every run recorded before the switch existed "
            "reads as this"
        ),
    },
    architecture="ARCH-060",
)

#: Who reviews a role's work. Spelled out for the type checker, as the others are; a test holds
#: it equal to the register's entry.
Reviewers = Literal["paired", "generalist", "off"]

REVIEWERS = Flag(
    name="reviewers",
    values=("paired", "generalist", "off"),
    meanings={
        "paired": (
            "each role's work is reviewed by its paired specialist, on a model other than the "
            "role's, with the role's rubric and library files; every run recorded before the "
            "switch existed reads as this"
        ),
        "generalist": (
            "an ablation run's arm: each role's work is reviewed on the same reviewer pin with "
            "its paired rubric less the domain sections and without the role's library files, "
            "and each review line names that rubric's kind and digest; only an ablation run "
            "takes it"
        ),
        "off": (
            "an ablation run's arm: no role reviewer is invoked, each attempt the gate lets "
            "reach review records that its review was skipped and merges on the gate's result "
            "alone, and every role still names a pinned reviewer; the gate's order is "
            "unchanged, so an attempt the gate refuses under gate_mode on never merges; only an "
            "ablation run takes it"
        ),
    },
    architecture="ARCH-140",
)

#: Whether a role session is given its role's skill file. Spelled out for the type checker, as
#: the others are; a test holds it equal to the register's entry.
Skills = Literal["on", "off"]

SKILLS = Flag(
    name="skills",
    values=("on", "off"),
    meanings={
        "on": (
            "a role session reads its role's skill file with the standards files before it "
            "acts; every run recorded before the switch existed reads as this"
        ),
        "off": (
            "an ablation run's arm: no role's skill file is put into the run's target, so no "
            "worktree of the run holds one; decomposition refuses a target whose store or working "
            "trees already hold one a session could read: a skill file (knowledge/*/skill.md in "
            "any letter case, of any bytes) in any commit a ref, a tag, a reflog entry or a stash "
            "reaches; a tree or a file's content a ref names directly, whatever it holds, since it "
            "has no path to judge it by; any object none of those reaches; the library's own skill "
            "bytes under any path; or, in any working tree of the target (its own and every linked "
            "one), a file at knowledge/*/skill.md in any letter case, tracked, untracked or "
            "ignored, or a link at that path, at knowledge or at knowledge/<x>; the target must be "
            "a complete repository with a working tree, so a bare, shallow or partial one is "
            "refused, and nothing is fetched to judge it; the run starts from a fresh clone of the "
            "target made without sharing its object files (git clone --no-local), since a target "
            "an earlier run used holds unreachable objects once a merge of that run was aborted; a "
            "target of any number of refs is judged whole, at the cost of reading every commit and "
            "tree it holds; the skill file leaves what every role session must read and its "
            "always-loaded set, the standards files stay, and the session is still held to reading "
            "them before it acts; no session's file tool reads the harness checkout, and reads "
            "through hard links in the worktree are refused. Not covered: skill content of other "
            "bytes under another path or name in the target, its store or its working trees (a "
            "knowledge/<x>/skill.md.bak among them); a submodule's own store; a file put into a "
            "working tree of the target after the run started, which a role session can read, "
            "since sessions can read the target's working directory; a partial-clone key held only "
            "in a file the target's config includes, which is not read (nothing is fetched all the "
            "same); a linked worktree whose record the target repointed at a path that does not "
            "exist, since the working trees' paths are taken from the target's own worktree "
            "records and such a record makes the walk skip the real worktree; the paired reviewers "
            "read the role's skill and standards under both arms, so a reviewer's finding can "
            "carry skill content to the builder; only an ablation run takes it"
        ),
    },
    architecture="ARCH-140",
)

#: Whether the hooks hold a role session to the harness's design discipline. Spelled out for the
#: type checker, as the others are; a test holds it equal to the register's entry.
Hooks = Literal["on", "off"]

HOOKS = Flag(
    name="hooks",
    values=("on", "off"),
    meanings={
        "on": (
            "a role session's hooks enforce the design discipline (required reading, the "
            "always-loaded ceiling, the checks on a proposal) beside every protection; every "
            "run recorded before the switch existed reads as this"
        ),
        "off": (
            "an ablation run's arm: a role session runs without the design discipline (no "
            "required reading, no always-loaded ceiling, no check of a proposal before it is "
            "written, its worktree's own gate, hook and knowledge sources writable), and keeps "
            "every protection of what the run is measured by and of its own records; only an "
            "ablation run takes it"
        ),
    },
    architecture="ARCH-140",
)

#: Whether a run researches what its plan names and the knowledge layer does not cover. Spelled
#: out for the type checker, as the others are; a test holds it equal to the register's entry.
Research = Literal["off", "observe", "on"]

RESEARCH = Flag(
    name="research",
    values=("off", "observe", "on"),
    meanings={
        "off": (
            "nothing is researched and no session of the run has a web tool: the prompt, the "
            "schema and everything the run records are those of a run before the switch "
            "existed, and every run recorded before the switch existed reads as this; every "
            "measured run and every run that names held-out roots uses it, since the evaluation "
            "refuses such a run at any other value"
        ),
        "observe": (
            "the plan lists, for each module, the parts and standards it names, and each name "
            "the knowledge index does not cover is recorded as an item research would have run "
            "on; no research session runs, no session has a web tool, and nothing else the run "
            "does changes, so what research would cost is counted without changing the run"
        ),
        "on": (
            "as under observe, and for each such item a researcher session, the only session "
            "of the run with web search and fetch, writes a sourced document before the "
            "module is first dispatched: it is sealed in the run's records, required reading "
            "for the module's builder and in its reviewer's packet, and never enters the "
            "knowledge layer but by a person's promotion; a research step that fails asks a "
            "person in the approval queue"
        ),
    },
    architecture="ARCH-021",
)

#: The backend that answers whether a subtask goes to the approval queue: the backend register's
#: names, in its order. Spelled out for the type checker, as the others are; a test holds it
#: equal to this entry and to that register.
EscalationBackend = Literal["rules", "llm", "tsetlin", "laya"]

ESCALATION_BACKEND = Flag(
    name="escalation_backend",
    values=("rules", "llm", "tsetlin", "laya"),
    meanings={
        "rules": (
            "ships: the deterministic conditions of the loop, answered at confidence 1.0; the "
            "queue receives exactly what it receives with no interface at all"
        ),
        "llm": (
            "listed, off and refused: it spends a model call on each decision, which the "
            "interface's admission rule forbids"
        ),
        "tsetlin": "parked, and refused: its experiment's accuracy and legibility did not pass",
        "laya": "parked, and refused: it did not become less confident off distribution",
    },
    architecture="ARCH-132",
)


#: Every ablation flag, in the order the architecture lists the switches.
REGISTER: tuple[Flag, ...] = (
    GATE_MODE,
    QUEUE_DECISIONS,
    OS_LAYER_ABSENT,
    DESIGN_REVIEW,
    PARTS_ON_HAND,
    REVIEW_COMPACTION,
    REVIEWERS,
    SKILLS,
    HOOKS,
    RESEARCH,
    ESCALATION_BACKEND,
)
