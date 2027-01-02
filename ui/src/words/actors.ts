/**
 * Who did something, read from the record and nothing else.
 *
 * The harness's own steps are deterministic: the system (the code that runs the design tasks) and
 * the physics gate. An agent is named by its role, as an AI agent, and carries its model only when
 * the run records which model that role ran on. A writer
 * the record names that maps to none of these is shown as written, with no actor colour: it is
 * never assigned a kind it may not have.
 */
import type { RunEvent } from "../api/events";
import type { ActorBadgeProps } from "../design/components/actor/ActorBadge";

/** An actor the record maps to a kind, or one shown as written. */
export type Actor = ActorBadgeProps | { readonly kind: "unmapped"; readonly name: string };

/** What a run records about its agents' models. */
export interface Models {
  readonly roleModels: Readonly<Record<string, string>>;
  readonly decompositionModel: string | null;
  readonly reviewerModels: Readonly<Record<string, string>>;
}

/** The code that plans and runs the design tasks: "System" to a person, not its internal name. */
export const ORCHESTRATOR: Actor = { kind: "deterministic", name: "System" };
export const GATE: Actor = { kind: "deterministic", name: "Physics gate" };

/** The name the harness's fixed rules sign a decision with. A Python test holds it to theirs. */
export const RULE_SIGNS_AS = "no person signed (level 5)";

/** Who decided a queue item: a rule, where the record holds the rules' name, or the person named. */
export function deciderActor(resolvedBy: string): Actor {
  return resolvedBy === RULE_SIGNS_AS
    ? { kind: "deterministic", name: "A rule" }
    : { kind: "human", name: resolvedBy };
}

function capital(text: string): string {
  return `${(text[0] ?? "").toUpperCase()}${text.slice(1)}`;
}

/** An agent of ``role``, with the model the run recorded for it; without one, as written. */
export function agentOf(role: string, model: string | null | undefined): Actor {
  const name = `${capital(role)} agent`;
  if (model === null || model === undefined || model.trim() === "")
    return { kind: "unmapped", name };
  return { kind: "agent", name, role, model };
}

/** An AI agent of ``role`` on the run's timeline: "Sizing AI agent", with its model as recorded. */
export function aiAgentOf(role: string, model: string | null | undefined): Actor {
  const name = `${capital(role.replaceAll("_", " "))} AI agent`;
  if (model === null || model === undefined || model.trim() === "")
    return { kind: "unmapped", name };
  return { kind: "agent", name, role, model };
}

/**
 * A quantity's or a node's writer as recorded: a role the run names a model for, the
 * decomposition, or something else, which is shown as written.
 */
export function writerActor(writtenBy: string | null, models: Models | null): Actor | null {
  if (writtenBy === null) return null;
  if (writtenBy === "decomposition")
    return models?.decompositionModel === null || models === null
      ? { kind: "unmapped", name: writtenBy }
      : {
          kind: "agent",
          name: "Decomposition agent",
          role: "decomposition",
          model: models.decompositionModel,
        };
  const model = models?.roleModels[writtenBy];
  return model === undefined ? { kind: "unmapped", name: writtenBy } : agentOf(writtenBy, model);
}

/**
 * Who wrote an event line: by its kind, and for an agent's line, by its role and model. Every
 * kind is listed; a kind this table does not list gets no actor, never a default one, and a kind
 * the log gains turns this into a type error until it is placed.
 */
export function eventActor(
  event: RunEvent,
  roles: Readonly<Record<string, string>>,
  models: Models,
): Actor | null {
  switch (event.kind) {
    case "run_started":
    case "subtask_planned":
    case "attempt_rejected":
    case "escalated":
    case "merged":
    case "stage_entered":
    case "integration_gate_skipped":
    case "module_completed":
    case "contract_pairs_planned":
    case "contract_tested":
    case "integration_state_issued":
    case "arbitration_decided":
    case "contract_ruled":
    case "contract_item_raised":
    case "attempt_returned":
    case "subtask_reopened":
    case "follow_up_ended":
    case "sign_offs_raised":
    case "sign_off_raised_again":
    case "no_follow_up_owed":
    case "sign_off_fix_ended":
    case "subtask_rejected":
    case "dispatch_held":
    case "dispatch_released":
    case "design_pairs_planned":
    case "builder_held":
    case "builder_released":
    case "parts_released":
    case "parts_raised_again":
    case "rule_applied":
    case "decision_taken":
    case "subtask_restarted":
    case "halted":
    case "resumed":
    case "incident":
    case "design_review_ran":
      return ORCHESTRATOR;
    case "decomposed":
      return {
        kind: "agent",
        name: "Planning AI agent",
        role: "decomposition",
        model: event.model,
      };
    case "session_ended":
    case "completion_declared":
    case "dispute_recorded": {
      const role = roles[event.subtask];
      return role === undefined
        ? { kind: "unmapped", name: "an AI session" }
        : aiAgentOf(role, models.roleModels[role]);
    }
    case "review_ran":
    case "review_unavailable": {
      const role = roles[event.subtask];
      const name =
        role === undefined ? "AI reviewer" : `${capital(role.replaceAll("_", " "))} AI reviewer`;
      return event.reviewerModel === null
        ? { kind: "unmapped", name }
        : { kind: "agent", name, role: "reviewer", model: event.reviewerModel };
    }
    case "gate_ran":
    case "gate_skipped":
    case "integration_gate_ran":
      return GATE;
    case "other":
      return null;
  }
}
