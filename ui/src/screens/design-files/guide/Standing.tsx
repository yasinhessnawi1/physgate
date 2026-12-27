/** How the writing of a run's guide stands: being written, failed, waiting, or not begun. */
import type { GuideProgress } from "../../../api/buildGuide";
import { Icon } from "../../../design/components/icons/Icon";
import { GUIDE_COPY as COPY } from "./words";

/**
 * What the writer's own record says, over the guide that is there, if one is. A guide that is
 * ready and shown needs no word of it.
 */
export function Standing({
  of,
  found,
}: {
  readonly of: GuideProgress;
  /** Whether the run has a guide: none, one that is not shown for what is wrong in it, or one shown. */
  readonly found: "none" | "refused" | "shown";
}) {
  if (of.state === "ready") return null;
  const shown = found === "shown";
  // What failed may stand over the guide from before: then nothing below is of this attempt.
  const old = shown && of.kept;
  const failed = old ? "kept" : found === "none" ? "notMade" : "failed";
  const title = COPY.writing[of.state === "failed" ? failed : of.state];
  return (
    <section
      className="pg-card pg-panel pg-guide-standing"
      aria-label={title}
      data-state={of.state}
      role={of.state === "failed" ? "alert" : "status"}
    >
      <h2 className="pg-panel-title">
        <Icon name={of.state === "failed" ? "octagon-x" : "clock"} size={18} /> {title}
      </h2>
      {of.state === "writing" && (
        <>
          <p>{COPY.stage[of.stage ?? "reading"]}</p>
          <p>{COPY.since(of.started, Math.round(of.limit / 60))}</p>
        </>
      )}
      {of.state === "waiting" && (
        <>
          <p>{of.resets === null ? COPY.waitingUnknown : COPY.waitingUntil(of.resets)}</p>
          <p>{COPY.again}</p>
        </>
      )}
      {of.state === "failed" && (
        <>
          {of.failed.map((one) => (
            <div key={one.section}>
              <h3>{COPY.section[one.section]}</h3>
              <ul>
                {one.why.map((why) => (
                  <li key={why}>{why}</li>
                ))}
              </ul>
            </div>
          ))}
          <p>{COPY.again}</p>
        </>
      )}
      {shown && (
        <p>{of.state !== "failed" ? COPY.beforeShown : of.kept ? COPY.oldShown : COPY.restShown}</p>
      )}
    </section>
  );
}
