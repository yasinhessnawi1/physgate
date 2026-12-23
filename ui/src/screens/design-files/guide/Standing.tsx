/** How the writing of a run's guide stands: being written, failed, waiting, or not begun. */
import type { GuideProgress } from "../../../api/buildGuide";
import { Icon } from "../../../design/components/icons/Icon";
import { GUIDE_COPY as COPY } from "./words";

/** How to have a guide written, for a person to type: the run's folder is theirs to name. */
export function HowTo({ children }: { readonly children: string }) {
  return (
    <>
      <p>{children}</p>
      <pre className="pg-guide-command">
        <code>{COPY.command}</code>
      </pre>
    </>
  );
}

/**
 * What the writer's own record says, over the guide that is there, if one is. A guide that is
 * ready and shown needs no word of it.
 */
export function Standing({ of, shown }: { readonly of: GuideProgress; readonly shown: boolean }) {
  if (of.state === "ready") return null;
  const title = COPY.writing[of.state];
  return (
    <section
      className="pg-card pg-panel pg-guide-standing"
      aria-label={title}
      data-state={of.state}
      role={of.state === "writing" ? "status" : undefined}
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
          <HowTo>{COPY.again}</HowTo>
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
          <HowTo>{COPY.again}</HowTo>
        </>
      )}
      {shown && <p>{of.state === "failed" ? COPY.restShown : COPY.beforeShown}</p>}
    </section>
  );
}
