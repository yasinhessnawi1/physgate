/**
 * The guide's 3D view in the page: the stage, its few buttons, and what is said while it is made
 * ready or when it cannot be. It is a picture of what the words beside it say, so nothing is lost
 * without it.
 */
import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";

import { Button } from "../../../design/components/actions/Button";
import type { Show, Stage } from "../../../guide3d/engine";
import { useThemeNow, useWorld } from "./parts";
import { GUIDE_COPY as COPY } from "./words";

const TURN = 15;
const ZOOM = 1.2;

/** Whether the person asked their system for less motion. */
export function wantsStill(): boolean {
  try {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  } catch {
    return true;
  }
}

export function StageView({
  show,
  children,
  plays,
  onTaken,
}: {
  readonly show: Show;
  /** More controls beside the view's own. */
  readonly children?: ReactNode;
  /** Whether what is shown plays over and over, with a button to stop it at a frame. */
  readonly plays?: boolean;
  /** A person has turned or zoomed the view themselves, so it no longer turns by itself. */
  readonly onTaken?: () => void;
}) {
  const { shop, noShop } = useWorld();
  const theme = useThemeNow();
  const host = useRef<HTMLDivElement>(null);
  const stage = useRef<Stage | null>(null);
  const asked = useRef(show);
  const taken = useRef(onTaken);
  useEffect(() => {
    taken.current = onTaken;
  });
  const [failed, setFailed] = useState<string | null>(null);
  const key = JSON.stringify(show);
  // Stopping holds for the step it was pressed in: the next one plays by itself again.
  const [chosen, setChosen] = useState<{ readonly key: string; readonly playing: boolean }>();
  const playing = chosen?.key === key ? chosen.playing : !wantsStill();
  const plan = useRef(playing);
  useEffect(() => {
    plan.current = playing;
  });

  useEffect(() => {
    if (shop === null || host.current === null) return;
    let why: string | null = null;
    try {
      stage.current = shop.open(host.current, {
        theme,
        still: wantsStill(),
        taken: () => taken.current?.(),
      });
      stage.current.show(asked.current);
      stage.current.play(plan.current);
    } catch (error) {
      why = error instanceof Error ? error.message : String(error);
    }
    // An earlier try may have failed, in the other theme say, and this one not.
    setFailed(why);
    return () => {
      stage.current?.destroy();
      stage.current = null;
    };
  }, [shop, theme]);
  useEffect(() => {
    asked.current = show;
    stage.current?.show(show);
    // The key says what is shown; the object is made again on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const why = noShop ?? failed;
  const ready = shop !== null && why === null;
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const view = stage.current;
    if (view === null || event.ctrlKey || event.metaKey || event.altKey) return;
    const moves: Readonly<Record<string, () => void>> = {
      ArrowLeft: () => {
        view.turn(-TURN, 0);
      },
      ArrowRight: () => {
        view.turn(TURN, 0);
      },
      ArrowUp: () => {
        view.turn(0, TURN);
      },
      ArrowDown: () => {
        view.turn(0, -TURN);
      },
      "+": () => {
        view.zoom(ZOOM);
      },
      "=": () => {
        view.zoom(ZOOM);
      },
      "-": () => {
        view.zoom(1 / ZOOM);
      },
      Home: () => {
        view.reset();
      },
    };
    const move = moves[event.key];
    if (move === undefined) return;
    event.preventDefault();
    move();
  };
  return (
    <div className="pg-guide-stage" data-state={why !== null ? "failed" : ready ? "ready" : "wait"}>
      <div className="pg-guide-frame">
        <div
          ref={host}
          className="pg-guide-host"
          role="application"
          aria-roledescription="3D view"
          aria-label={COPY.view}
          tabIndex={0}
          onKeyDown={onKeyDown}
        />
        <p className="pg-guide-wait" role="status">
          {why !== null
            ? `${COPY.failed}: ${why}. ${COPY.failedBody}`
            : shop === null
              ? COPY.loading
              : ""}
        </p>
        <div className="pg-guide-view-buttons">
          {plays === true && (
            <Button
              variant="browse"
              icon={playing ? "pause" : "play"}
              disabled={!ready}
              onClick={() => {
                setChosen({ key, playing: !playing });
                stage.current?.play(!playing);
              }}
            >
              {playing ? COPY.pause : COPY.play}
            </Button>
          )}
          <Button
            icon="rotate-cw"
            title={COPY.otherSide}
            disabled={!ready}
            onClick={() => {
              stage.current?.turn(180, 0);
            }}
          />
          <Button
            icon="plus"
            title={COPY.zoomIn}
            disabled={!ready}
            onClick={() => {
              stage.current?.zoom(ZOOM);
            }}
          />
          <Button
            icon="minus"
            title={COPY.zoomOut}
            disabled={!ready}
            onClick={() => {
              stage.current?.zoom(1 / ZOOM);
            }}
          />
          <Button
            icon="scan"
            title={COPY.resetView}
            disabled={!ready}
            onClick={() => {
              stage.current?.reset();
            }}
          />
        </div>
      </div>
      {children}
    </div>
  );
}
