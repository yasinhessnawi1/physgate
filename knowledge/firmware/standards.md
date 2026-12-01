# Firmware — standards

> Researched and drafted by an agent and approved by a person before use. Read
> `knowledge/cross/standards.md` first. Almost every rule here is **judgement-only**: the gate
> compares declared quantities (here, rule 10's timing numbers), never the code or how it schedules;
> the on-target test and the reviewer judge the rules (rule 11).

## 1. Control flow stays simple and statically boundable

Avoid `goto`, `setjmp`/`longjmp`, and recursion (direct or indirect); give every loop meant to
terminate a fixed, statically determinable upper bound, and make every loop meant never to terminate
(Holzmann's example: a process scheduler; in firmware, a task body or main loop) statically provable
not to terminate: rules 1 and 2 of JPL's ten rules for safety-critical code, adopted as Flight
Software's own institutional coding standard two years after publication [G. J. Holzmann, "The
Power of 10: Rules for Developing Safety-Critical Code," *IEEE Computer*, vol. 39, no. 6,
pp. 95–99, June 2006]. The reason given is verifiability: a human or a tool must
bound a loop's behaviour by reading it, not by running it.

**Judgement-only** — the gate runs no static analysis; the on-target test and the reviewer are
the check.

## 2. No dynamic memory allocation after initialization

Do not call `malloc`/`calloc`/`realloc`/`free` (or C++ equivalents) after system startup; pre-allocate
what a component needs during initialization. This is Holzmann's rule 3, and Rule 21.3 of MISRA
C:2012, the safety-critical C coding standard ("the memory allocation and deallocation functions of
`<stdlib.h>` shall not be used"), in its **Required** tier, the second of three (Mandatory,
Required, Advisory), which permits a documented, justified deviation where **Mandatory** would not
[MISRA C:2012, Rule 21.3, verified against secondary rule references since the standard itself is
paywalled]. MISRA C is not itself a certification requirement here: ISO 26262 (automotive
functional safety) recommends it as one way to meet its own coding-guideline requirements, and
IEC 61508-based software commonly uses it against systematic faults, but neither makes compliance a
strict certification gate [IEC 61508, "Functional Safety of Electrical/Electronic/Programmable
Electronic Safety-related Systems," International Electrotechnical Commission]. The rationale is
timing determinism as much as safety: allocation and deallocation take time that depends on heap
state and fragmentation, which breaks a real-time budget even when it never fails outright.

**Judgement-only.**

## 3. Every function has a bound on its size, and a stated minimum of self-checks

No function should be too large to read and verify as a unit (Holzmann's rule of thumb: printable on
a single sheet, roughly 60 lines) [Holzmann, 2006, rule 4]; functions check the return values and
parameters they are given rather than assuming success (rule 7; where the response to an error would
be no different from success, an explicit cast to `(void)` can be acceptable, with a comment in
dubious cases), and carry runtime assertions on their own preconditions and invariants (rule 5: an
average of at least two per function across the code, not a per-function floor; an assertion a
static checker can prove never fails or never holds does not count, and violates this rule).

**Judgement-only.**

## 4. Data objects are declared at the smallest scope that works

Do not widen a variable's scope beyond what it needs: a local over a file-scope static, a
file-scope static over a global, and no one variable for two unrelated purposes. Holzmann's rule 6
gives fault diagnosis as much as data-hiding as the reason: the fewer statements that could have
assigned an object's value, the fewer places a wrong value could have come from [Holzmann, 2006,
rule 6].

**Judgement-only.**

## 5. The preprocessor is used only for header inclusion and simple, complete macros

No token pasting, no variable-argument macros, no recursive macro expansion, and no macro that
expands to less than a complete syntactic unit. Conditional compilation beyond the standard
include-guard boilerplate needs a justification in the code, not just a `#ifdef`, and rarely more
than one or two such directives even in a large code base: ten independent ones multiply into up to
2¹⁰ versions of the code, each in principle needing its own test [Holzmann, 2006, rule 8].

**Judgement-only.**

## 6. Pointer use is restricted, and a function-pointer HAL is a stated, intended exception to that

Holzmann's rule 9: "no more than one level of dereferencing is allowed... Function pointers are not
permitted" [Holzmann, 2006, rule 9], yet its own text allows them "only... if there is a strong
justification for their use, and ideally alternate means are provided to assist tool-based checkers
determine flow of control and function call hierarchies." **This project's own skill file
recommends a function-pointer interface for HAL and driver portability and testability**
(`knowledge/firmware/skill.md`, "HAL conventions"): a real, named conflict with rule 9, resolved as
that exception asks. A fixed, init-time-populated, never-reassigned vtable is a statically
enumerable, unchanging call-target set: the "alternate means" the rule names, not the unconstrained
pointer arithmetic it defends against. Rule 9 also forbids hiding pointer dereferences in macro
definitions or typedef declarations, and warns that with function pointers "it can become
impossible for a tool to prove absence of recursion, so alternate guarantees would have to be
provided": with every target known, the call graph can be checked for cycles. State which choice a
module made and why, never one convention silently.

**Judgement-only.**

## 7. All code compiles warning-free at the compiler's strictest setting, and is checked daily by static analysis

From day one, not as a pre-release cleanup: compile with every warning the toolchain offers, at its
most pedantic setting, and fix any warning rather than suppress it, even one believed to be the
compiler's own mistake, by rewriting the code so the confusion cannot recur. Run at least one static
analyzer daily and treat a non-zero warning count from it the same way [Holzmann, 2006, rule 10]
(§12 says what is owed where the run environment provides none).

**Judgement-only** for this project's own gate (it runs no compiler and no static analyzer over
firmware code); the firmware toolchain can enforce it mechanically: the cheapest rule on
this page to satisfy.

## 8. An interrupt service routine does the least possible work, and never blocks

Keep interrupt handlers short: no busy-waits, no blocking I/O, no calls into functions whose
execution time is not bounded and known. Delegate the substantive work to a lower-priority task or
the main loop (set a flag, copy into a buffer, or post to a queue, and return)
[summarized consistently across embedded practitioner guidance, e.g. Embedded.com, "5 best practices
for writing interrupt service routines"]. A slow or blocking ISR is a direct, common cause of missed
deadlines elsewhere, whatever that elsewhere schedules.

**Judgement-only.**

## 9. A watchdog timer is kicked by evidence that the system is alive, not by a timer of its own

Do not kick a watchdog from a hardware timer interrupt on a fixed schedule: that proves the timer
fired, not that the application progresses. Kick it only when every task expected to be alive has
shown forward progress since the last kick, so that one task dying still results in a reset
[pattern documented consistently in embedded watchdog practice, e.g. Interrupt (Memfault), "A Guide
to Watchdog Timers for Embedded Systems," and the "Better Embedded System SW" series on proper
watchdog use]. A watchdog is also what bounds a hung loop (§13).

**Judgement-only.**

## 10. A periodic task set's schedulability is checked against its own bound, not assumed

For independent periodic tasks, deadlines equal to periods, scheduled rate-monotonically (fixed
priority, shortest period highest; an interrupt, above every task, can break that order), a
sufficient (not necessary) condition for every deadline to be met is
`Σ (Cᵢ/Tᵢ) ≤ n(2^(1/n) − 1)`, where `Cᵢ` is task `i`'s worst-case execution time, `Tᵢ` its period,
and `n` the number of tasks — a bound falling toward `ln 2 ≈ 0.693` as `n` grows
[C. L. Liu and J. W. Layland, "Scheduling Algorithms for Multiprogramming in a Hard-Real-Time
Environment," *Journal of the ACM*, vol. 20, no. 1, pp. 46–61, Jan. 1973]. A task set at or below
this **sufficient** bound, its conditions met, is provably schedulable; one above it is not
thereby unschedulable, and needs an exact test (e.g. response-time analysis), not an assumption
either way.

Practitioner guidance is more conservative: staying near or under roughly 70% steady-state CPU
utilisation is commonly recommended so that timing stays predictable under worst-case interrupt load
[J. G. Ganssle, cited consistently across practitioner sources, e.g. Embedded Artistry, "Embedded
Rules of Thumb"]. State the worst-case utilisation and which bound (the provable one, or the
practitioner margin) it is compared against: they are different claims.

Declare the budget on one node of the module by these exact names, each sourced:
`update_execution_time` (the control update's `Cᵢ`), `update_rate` (its `1/Tᵢ`),
`cpu_utilisation` (the whole `Σ Cᵢ/Tᵢ`), `periodic_task_count` (its `n`), `computation_delay`
(sample taken to command applied). No other name: one with `_max` or `_measured` added is not
compared. `cpu_utilisation_limit` and `computation_delay_budget` are the plan's, carried as given,
never set or raised by the module. A simulator maximum covers only the paths run, not a worst
case.

**Enforced:** only as a warning on declared numbers, by gate check 9: in exact fractions, no
allowance, it compares `update_execution_time × update_rate` with 1 and with `cpu_utilisation`,
`cpu_utilisation` with its limit and with the bound above in exact form for `n` (above 1: fails;
above the bound and at most 1: unchecked), and `computation_delay` with its budget. A comparison
missing an input is never passed: it is unchecked, or, without the name it starts from, not made at all. A
pass means the declared numbers fit the declared budget, nothing more: not that they are measured,
worst cases or complete, nor that the bound's conditions hold; those stay judgement-only.

## 11. State plainly which rules above are gate-enforced and which are not

The gate compares rule 10's declared numbers, as a warning only, and enforces nothing else in rules
1–10: say so, rather than let a role or a reviewer assume it covers scheduling and code-style
discipline. Rule 7 is enforceable by the firmware toolchain, not by anything this
project runs. The gate (cross-domain standards §1–6, and
rule 10's check) covers declared quantities only. Firmware's own discipline (rules 1–10,
schedulability included) is judged by the on-target test, the firmware toolchain and the reviewer
reading the trajectory; a quiet check 9 is no evidence for it.

**Judgement-only** — this rule names what rules 1–10 are each marked as, and adds no enforcement.

## 12. Without a board, on-target evidence comes from the provided simulator, or is stated as not shown

Where no board is connected to the run environment, on-target evidence comes from a simulator of
the target microcontroller only where the run environment provides one (design standards §6): the
one the specification names, or, where it names none, the provided one (`avrsim`),
and the omission is said. A session finds out by running it (`avrsim --version`); one that does not
run is no simulator. The program built for the board by the target's compiler runs on it, with its
output kept, and its cycle counts, register states and pin timings are the measurements of timing,
peripheral settings and trip paths. Each is labelled as what it is: simulated on the target's
instruction set with a model of the board, not measured on a board, with the rig's versions
(the summary's `rig` fields, or the `--version` line) and the digests of the program and the
scenario. What its summary lists as not shown, or as
not evaluable, is stated as such, never as met or as failed. A criterion whose whole the simulator
can show (the update period and its lateness, the PWM frequency and full scale at the pin, the
encoder counting, the stop's timing and the motors' off instant, the watchdog's period and
reset) is shown on it: "by analysis" or "by a model of the code" for such a criterion is not
evidence, and is owed. The size and the stack's depth come from the build (skill, size and stack
procedure); the simulator's stack figure covers the paths run and is stated as that. A device the simulator lacks
is modelled by the work from its datasheet, each behaviour citing the section it follows; the model
is part of the work. Where the run environment provides no simulator, the evidence is what the run
can measure: the strict build with no warning in the module's own files (§7), its size, a static
analyser's run where the run environment provides one, and host-side tests of the logic and of the
control law against the designer's coefficients where it records a host compiler. Where it records
none, the control law's arithmetic is shown by a model of the code in the environment's own
interpreter (the same integer widths, scaling, saturation and order of operations), run against the
designer's coefficients and labelled as a model of the code, not the compiled code; that the
compiled logic ran, and on-target behaviour (a loop's timing, a fault's timing), are then stated as
not shown. What the run cannot show (without a simulator, that; with one, a sensor's physical noise,
the driver's electrical behaviour, an off state set by the board's wiring, the loop closed) is
stated as not shown, with the reason, never as met. A "not shown" for what a provided instrument measures is not
a reason: that evidence is owed.

**Judgement-only** — no check reads where evidence came from; the reviewer does.

## 13. Every way control can be lost has a motor-off path, and its value comes from the plan

A program that drives motors has five ways to lose control, each needing a path that puts the motor
outputs off and a value that says when. The path is the module's whether or not the specification
gives the value; the value is the plan's (design standards §13).

1. *A stale command.* A loop that hangs holds the last command, and a check that runs only inside
   that loop never sees it: the detection is independent of the loop. The ATmega32U4's watchdog in
   System Reset mode, with a time-out from 16 ms to 8 s, "is typically used to prevent system
   hang-up in case of runaway code" [Microchip, *ATmega16U4/ATmega32U4 datasheet*, Atmel-7766J,
   2016, §8.9], kicked only on evidence of progress (§9). Where a bound under 16 ms is given, a
   timer interrupt that turns the outputs off is another route, named.
2. *A sensor fault during operation.* The count N or time T (the plan's, or the work's own value,
   named as such, below) turns the motors off at the first occurrence, and the fault at power-up is
   a separate path.
3. *Reset.* The outputs are written off before the PWM timer or the driver enable starts, and
   nothing enables them before the loop has run once. While a reset is active the port pins are
   tri-stated [ibid., §10.2.1], so what the driver sees then is the board's, not the firmware's to
   source: the work cites the plan's statement of it, or records it as not given.
4. *The bus.* Every wait has a bound and a failure path (§1; Holzmann, 2006, rule 2), with the
   time-out from the specification, or the work's own value, named as such (below).
5. *The sensor's filter.* The plan owns the filter's bandwidth and delay (design standards §13) and
   control uses them; firmware checks that the configured setting gives the value the plan and
   control used, from the sensor's document, and records any difference with the figure's source.
   Where the maker gives the digital filter no setting apart from the output data rate and the power
   mode, as for the LSM6DS33 gyroscope (60.2 Hz at 208 Hz in normal mode, 66.7 Hz in
   high-performance mode, which the reset state of G_HM_MODE selects [STMicroelectronics, *AN4682*,
   DocID027736 Rev 1, §2.7, Tables 13 and 14]; the output data rate itself resets to power-down and
   must be set, register CTRL2_G of the LSM6DS33 datasheet), the work says it is not settable,
   states the mode its code leaves selected, and compares the figure with half the rate the samples
   are used at and with ten times the plant's unstable pole.

Where the specification gives a value, the program uses exactly it. Where it gives none, the program
still has the path, with the strictest value the work can meet (off at the first occurrence, the
shortest bound the timing allows); the work names it as its own choice, not a sourced one, and
reports the value as an input the specification did not give (the board's state in reset is not
the work's to choose: item 3). It does not leave the path out for want of a value.

**Judgement-only** — no check reads a motor-off path; the reviewer reads the code.
