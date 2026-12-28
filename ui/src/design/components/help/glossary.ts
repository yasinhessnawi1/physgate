/**
 * The harness terms a screen uses, each with one plain sentence. One table: the inline
 * explanations read it, and the Glossary screen lists it, group by group. Written for a
 * mechanical engineer: the control, firmware and electronics terms the screens use are explained
 * first, then the harness's own words.
 */
import { DECISION_COPY } from "../../../words/queue";

export const GLOSSARY_GROUPS = [
  "For mechanical engineers",
  "The gate and its verdicts",
  "How a run works",
  "The queue",
  "Who did what",
  "Drafts and records",
  "The library",
] as const;
export type GlossaryGroup = (typeof GLOSSARY_GROUPS)[number];

export interface GlossaryEntry {
  readonly term: string;
  readonly means: string;
  readonly group: GlossaryGroup;
}

export const GLOSSARY = {
  // The control, firmware and electronics words a mechanical engineer meets on these screens,
  // and the app's own words for the steps of a run, each in one plain line. Listed first.
  "physics-gate": {
    term: "Physics gate",
    means:
      "The automatic physics check every design must pass before a reviewer reads it: units, loads, power, heat and sizing.",
    group: "For mechanical engineers",
  },
  "design-task": {
    term: "Design task",
    means:
      "One piece of the design given to one AI agent, such as sizing the motors or drawing the sensor bracket.",
    group: "For mechanical engineers",
  },
  try: {
    term: "Try",
    means:
      "One go at a design task: the agent's work, the physics gate's checks and the review. A failed try may be followed by another.",
    group: "For mechanical engineers",
  },
  "ai-agent": {
    term: "AI agent",
    means:
      "A language model given one design task and the tools for it (CAD script, circuit tools, simulation).",
    group: "For mechanical engineers",
  },
  reviewer: {
    term: "Reviewer",
    means:
      "A second AI, of a different model, that reads a try after it passes the physics gate and accepts or rejects it.",
    group: "For mechanical engineers",
  },
  "design-area": {
    term: "Design area",
    means:
      "One discipline of the design: sizing, mechanical, electrical, control, firmware, or the whole robot (integration).",
    group: "For mechanical engineers",
  },
  "design-graph": {
    term: "Design graph",
    means:
      "Every part and every agreed value of the design, with arrows from a value to the parts it limits.",
    group: "For mechanical engineers",
  },
  interface: {
    term: "Interface",
    means:
      "Values two design areas agree on, such as the drive's gear ratio that both control and firmware use.",
    group: "For mechanical engineers",
  },
  sizing: {
    term: "Sizing",
    means:
      "The first design task: it picks the motors, gears and supply and fixes the values the others build on.",
    group: "For mechanical engineers",
  },
  integration: {
    term: "Integration",
    means: "The whole robot put together from every design area's work, checked as one.",
    group: "For mechanical engineers",
  },
  "control-loop": {
    term: "Control loop",
    means:
      "The software that keeps the robot upright: it measures the tilt and drives the motors, many times a second.",
    group: "For mechanical engineers",
  },
  "feedback-gain": {
    term: "Feedback gain",
    means:
      "How hard the control loop pushes back for each unit of error, for example of tilt or of tilt rate.",
    group: "For mechanical engineers",
  },
  bode: {
    term: "Bode plot (loop gain and phase)",
    means: "How strongly and how late the control loop reacts to a disturbance at each frequency.",
    group: "For mechanical engineers",
  },
  "stability-margins": {
    term: "Gain and phase margin",
    means:
      "How far the control loop is from oscillating: the extra gain, or the extra lag, it could take before it shakes.",
    group: "For mechanical engineers",
  },
  crossover: {
    term: "Crossover frequency",
    means:
      "The frequency at which the control loop's gain drops to one: roughly how fast it can correct a disturbance.",
    group: "For mechanical engineers",
  },
  "delay-margin": {
    term: "Delay margin",
    means:
      "How much extra time delay, in the sensor or the program, the control loop could take before it becomes unstable.",
    group: "For mechanical engineers",
  },
  firmware: {
    term: "Firmware",
    means: "The program that runs on the robot's own small computer, the microcontroller board.",
    group: "For mechanical engineers",
  },
  "update-rate": {
    term: "Update rate",
    means: "How many times a second the firmware reads the sensors and sets the motors, in Hz.",
    group: "For mechanical engineers",
  },
  imu: {
    term: "IMU (gyro and accelerometer)",
    means:
      "The motion sensor that measures the robot's tilt and tilt rate; its output data rate is how often it gives a new reading.",
    group: "For mechanical engineers",
  },
  encoder: {
    term: "Encoder",
    means:
      "A sensor on the motor shaft that counts its turns; counts per revolution is its resolution.",
    group: "For mechanical engineers",
  },
  duty: {
    term: "Duty (duty cycle)",
    means:
      "The fraction of the full supply voltage the motor driver applies, from 0 (off) to 1 (full).",
    group: "For mechanical engineers",
  },
  gearmotor: {
    term: "Gearmotor",
    means: "A small DC motor with its gearbox; the gear ratio is motor turns per output turn.",
    group: "For mechanical engineers",
  },
  "stall-current": {
    term: "Stall current and stall torque",
    means:
      "The current a motor draws, and the torque it gives, when it is held still at full voltage: its worst-case load.",
    group: "For mechanical engineers",
  },
  "no-load-speed": {
    term: "No-load speed",
    means: "How fast a motor turns at full voltage with nothing to drive.",
    group: "For mechanical engineers",
  },
  "back-emf": {
    term: "Back-EMF constant",
    means:
      "The voltage a turning motor generates per unit of speed; the same number links its current to its torque.",
    group: "For mechanical engineers",
  },
  "armature-inductance": {
    term: "Armature inductance",
    means:
      "The motor winding's resistance to a fast change of current; it slows how quickly the torque can change.",
    group: "For mechanical engineers",
  },
  "bypass-capacitor": {
    term: "Bypass capacitor",
    means:
      "A capacitor next to a sensor's supply pins that smooths short dips and spikes in its voltage.",
    group: "For mechanical engineers",
  },
  schematic: {
    term: "Schematic",
    means: "The wiring diagram of the electronics: which parts there are and how they connect.",
    group: "For mechanical engineers",
  },
  netlist: {
    term: "Netlist",
    means: "The list of which pins are wired together, read from the schematic.",
    group: "For mechanical engineers",
  },
  erc: {
    term: "ERC (electrical rules check)",
    means:
      "KiCad's automatic check of the schematic for wiring mistakes, such as an unconnected pin.",
    group: "For mechanical engineers",
  },
  i2c: {
    term: "I²C",
    means: "The two-wire bus the microcontroller uses to read the motion sensor.",
    group: "For mechanical engineers",
  },
  bom: {
    term: "Bill of materials (BOM)",
    means: "The list of parts to make or buy, with quantities, part numbers and prices.",
    group: "For mechanical engineers",
  },
  ap242: {
    term: "STEP AP242",
    means:
      "The STEP format that carries dimensions and tolerances inside the 3D model, so CAM or inspection software can read them.",
    group: "For mechanical engineers",
  },
  pmi: {
    term: "PMI",
    means:
      "Product and manufacturing information: the dimensions and tolerances carried in the 3D model.",
    group: "For mechanical engineers",
  },
  "drawing-sign-off": {
    term: "Drawing sign-off",
    means:
      "A person's approval of one drawing, exactly as shown, before it may go to a workshop. Until then it is marked not for manufacture.",
    group: "For mechanical engineers",
  },
  gate: {
    term: "Gate",
    means:
      "The physics checks a design must pass before any reviewer sees it: units, power, sizing and the like. It is fixed code, not an AI.",
    group: "The gate and its verdicts",
  },
  "gate-on": {
    term: "Gate on",
    means: "The gate checked the work and a failing check stopped it.",
    group: "The gate and its verdicts",
  },
  observe: {
    term: "Observe",
    means:
      "The gate checked this but was not allowed to stop it. A failure here would have stopped the work, but did not.",
    group: "The gate and its verdicts",
  },
  "gate-off": {
    term: "Gate off",
    means: "The gate did not run, so nothing here was checked by it.",
    group: "The gate and its verdicts",
  },
  verdicts: {
    term: "Pass · Fail · Warn",
    means:
      "The only three verdicts. Warn is a check that failed where its failure does not block the attempt. Each is always shown as glyph, word and colour.",
    group: "The gate and its verdicts",
  },
  unchecked: {
    term: "Unchecked",
    means:
      "The check did not run. It is never counted as a pass, and never among the checks that were evaluated.",
    group: "The gate and its verdicts",
  },
  "not-run": {
    term: "Not run",
    means: "A whole stage, such as a review, that did not happen for this attempt.",
    group: "The gate and its verdicts",
  },
  partial: {
    term: "Partial",
    means: "The run is still going, so these figures can still change. Running totals say so far.",
    group: "The gate and its verdicts",
  },
  subtask: {
    term: "Subtask",
    means: "One piece of the design, built by one agent's sessions.",
    group: "How a run works",
  },
  attempt: {
    term: "Attempt",
    means: "One try at a subtask: the agent's work, the gate's checks and the reviews of that try.",
    group: "How a run works",
  },
  repair: {
    term: "Repair",
    means:
      "After a failed check or review the agent gets a further attempt that reads why it failed. The run allows a fixed number of attempts per subtask.",
    group: "How a run works",
  },
  "safe-point": {
    term: "Safe point",
    means:
      "A moment between attempts when the harness can take a change without disturbing work in progress.",
    group: "How a run works",
  },
  merged: {
    term: "Merged",
    means:
      "An attempt whose values entered the design. It passed the gate and the review, except where a person or a fixed rule of the run accepted it over its review; a module a rule accepted so is called unapproved.",
    group: "How a run works",
  },
  blocked: {
    term: "Blocked",
    means: "Stopped before it could happen, by a rule the harness enforces.",
    group: "How a run works",
  },
  "queue-item": {
    term: "Queue item",
    means: DECISION_COPY.queueItem,
    group: "The queue",
  },
  decision: {
    term: "Approve · Reject",
    means:
      "Your answer to a queue item. It is written as one line in the run's decisions file, under your name; a rejection says why.",
    group: "The queue",
  },
  actor: {
    term: "Actor",
    means:
      "Who did something: the harness itself, an agent (with its model), the collaborator, or a named person.",
    group: "Who did what",
  },
  deterministic: {
    term: "Deterministic",
    means:
      "A step the harness's own code took, such as the orchestrator or the gate: no model was involved.",
    group: "Who did what",
  },
  agent: {
    term: "Agent",
    means:
      "A model working in a role, such as the electrical agent. Its model is shown when the run records it.",
    group: "Who did what",
  },
  verdict: {
    term: "Reviewer verdict",
    means:
      "What a reviewer, running on a different model from the one that did the work, decided about it.",
    group: "Who did what",
  },
  "os-layer": {
    term: "OS layer",
    means:
      "The operating system's own sandbox, which keeps an agent's commands inside the run's folders.",
    group: "Who did what",
  },
  "what-if": {
    term: "What-if",
    means:
      "A value from a draft re-run with a changed parameter. It was never checked, so it has no verdict.",
    group: "Drafts and records",
  },
  sealed: {
    term: "Sealed",
    means: "A record whose digest was taken when it was written, so any later change to it shows.",
    group: "Drafts and records",
  },
  digest: {
    term: "Digest",
    means:
      "A fingerprint of a file's exact bytes. Two files with the same digest are the same file.",
    group: "Drafts and records",
  },
  seed: {
    term: "Seed",
    means:
      "A number a run's task and session names are made from. Two runs of one brief and seed can still differ: in their settings, and in what the AI answers.",
    group: "Drafts and records",
  },
  manifest: {
    term: "Manifest",
    means:
      "The digest of a run's whole configuration: models, gate mode, limits. Runs with the same manifest were set up the same way.",
    group: "Drafts and records",
  },
  "simulation-record": {
    term: "Simulation record",
    means:
      "A file of columns a role's script wrote each time it ran a simulation, sealed when the session that wrote it ended. It shows what the committed code recorded; the harness does not re-run the code.",
    group: "Drafts and records",
  },
  "read-off": {
    term: "Read off a record",
    means:
      "A design-graph value a role took from one of its simulation records by a named rule, such as a trace's final value or a loop's phase margin. It is checked against that record before the gate.",
    group: "Drafts and records",
  },
  agreement: {
    term: "Agreement",
    means:
      "Whether a value read off a record is the value the record gives, within the harness's fixed relative tolerance. A value that differs, or cannot be read off, refuses the attempt before the gate.",
    group: "Drafts and records",
  },
  "set-aside": {
    term: "Set aside",
    means:
      "A file a session left beside its records that its end did not seal: not a record, or written by code from outside its module. It is listed with the reason and never shown as a record.",
    group: "Drafts and records",
  },
  superseded: {
    term: "Superseded",
    means:
      "A record an earlier session of an attempt sealed and a later session of the same attempt recorded again. The later one is the attempt's record.",
    group: "Drafts and records",
  },
  "tool-view": {
    term: "Tool view",
    means:
      "A view of the design in another tool, such as a CAD viewer or a circuit-board viewer, shown inside the app. None is added yet.",
    group: "Drafts and records",
  },
  "list-price": {
    term: "List-price estimate",
    means:
      "What the run's tokens would cost at the provider's published prices on a dated price sheet. It is not a bill.",
    group: "Drafts and records",
  },
  "lower-bound": {
    term: "Lower bound",
    means:
      "A figure that is at least this much: some of what it adds up could not be read whole, so the true figure may be higher.",
    group: "Drafts and records",
  },
  "reportable-run": {
    term: "Reportable run",
    means:
      "A run whose numbers may be reported as results. It starts only from a clean commit of the harness, so every number it produces names the code.",
    group: "Drafts and records",
  },
  "development-run": {
    term: "Development run",
    means:
      "A run that is neither reportable nor an ablation run: made while building or checking the harness. Its numbers are shown, marked not reportable.",
    group: "Drafts and records",
  },
  "ablation-run": {
    term: "Ablation run",
    means:
      "A run with one part of the harness switched off, to measure what removing that part changes. It is held to the rules a reportable run is held to, and is never reportable.",
    group: "Drafts and records",
  },
  library: {
    term: "Library",
    means:
      "The standards, skills, reviewer rubrics and bounds tables in this checkout, which a run started from it reads. Standards, skills and rubrics enter it only by a person's promotion.",
    group: "The library",
  },
  promotion: {
    term: "Promotion",
    means:
      "A person's act, at a terminal, that writes a proposed change into the library and one line to the promotion log naming them. No agent session can promote, and this app cannot either.",
    group: "The library",
  },
  "proposed-change": {
    term: "Proposed change",
    means:
      "A change to the library that an agent staged after a run. It changes nothing until a person promotes it.",
    group: "The library",
  },
  "standards-file": {
    term: "Standards file",
    means:
      "One role's rules for its work. A run that plans the role gives them to its sessions. A promotion replaces the file whole.",
    group: "The library",
  },
  "skill-file": {
    term: "Skill file",
    means:
      "One role's patterns that worked. A promotion adds to the end of it, or replaces it whole when the change says so.",
    group: "The library",
  },
  antipattern: {
    term: "Antipattern",
    means: "A pattern that failed. Promoting one adds it to the end of its role's skill file.",
    group: "The library",
  },
  "reviewer-rubric": {
    term: "Reviewer rubric",
    means:
      "What a role's reviewer judges the work by. Only reviewers read it, so this app shows when it was promoted and never its text.",
    group: "The library",
  },
  "bounds-table": {
    term: "Bounds table",
    means:
      "A file of sourced ratings the gate checks values against: for a class of component, the lowest and highest value it is rated for. It is curated by hand and not promoted.",
    group: "The library",
  },
  "data-sheet-rating": {
    term: "Data-sheet rating",
    means:
      "A range or a limit taken from a maker's data sheet or a standard, with the source it was taken from and the date it was confirmed.",
    group: "The library",
  },
  // How physgate is set up: the Settings screen's terms.
  engine: {
    term: "Engine",
    means:
      "What the agents' sessions run on: Claude Code with a subscription, or the Claude API with a key. A run's parameters name how its sessions reach it.",
    group: "How a run works",
  },
  "engine-catalogue": {
    term: "Engine catalogue",
    means:
      "The list of engines the desktop app's engine step offers, kept in the checkout. Engines marked Not yet are listed so the choice can be switched on later; nothing runs on them.",
    group: "How a run works",
  },
  "builder-model": {
    term: "Builder model",
    means:
      "The model a role's sessions build the work on, named for each role in the run's parameters.",
    group: "How a run works",
  },
  "reviewer-model": {
    term: "Reviewer model (pairing)",
    means:
      "The model a role's reviewer runs on. It must differ from the model whose work it reviews: the harness refuses to start a reviewer on its builder's model, however the model is spelled.",
    group: "How a run works",
  },
  "plan-reviewer": {
    term: "Plan reviewer",
    means:
      "A reviewer that judges the plan the brief was split into, before anything is dispatched. It runs on a model other than the one that split the brief.",
    group: "How a run works",
  },
  endpoint: {
    term: "Endpoint",
    means:
      "The address the engine's requests go to. Most runs use the engine's own; a run may name another, and records it.",
    group: "How a run works",
  },
  effort: {
    term: "Effort",
    means:
      "How much reasoning each request may spend before it answers, from low to maximum, passed to every session of the run, except the plan review where the run records an effort of its own for it.",
    group: "How a run works",
  },
  "token-ceiling": {
    term: "Token ceiling",
    means:
      "The most a role session may load before it starts work: its standards, its spec and its skill file. It is counted generously, one token for every byte, so a set can be refused while really under it. It is not a budget for the run.",
    group: "How a run works",
  },
  "session-limits": {
    term: "Session limits",
    means:
      "The bounds each session of a run works within: how long it may run, how many turns it may take, how many times the engine's binary may try again, and how long the harness waits before trying a failed start again.",
    group: "How a run works",
  },
  "default-for-new-runs": {
    term: "Default for new runs",
    means:
      "A value a new run would take when its parameters name none. physgate keeps none yet: every run names its own values in its parameters, and records them.",
    group: "Drafts and records",
  },
  "recorded-value": {
    term: "Recorded value",
    means:
      "What a run wrote in its record when it was set up. A run recorded before a field existed did not write it; the harness reads such a run as having run under that field's documented setting, and Settings shows what the harness reads.",
    group: "Drafts and records",
  },
} as const satisfies Record<string, GlossaryEntry>;

export type TermKey = keyof typeof GLOSSARY;
