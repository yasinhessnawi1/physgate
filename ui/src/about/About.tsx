/**
 * About physgate: what the operator UI is, and the licences of what it bundles. The texts are
 * part of the app's own code, so nothing is fetched and no file of another kind is served.
 */
import lucide from "../design/icons/LICENSE.txt?raw";
import instrumentSans from "../design/licences/instrument-sans-OFL.txt?raw";
import chevrotain from "../models3d/licences/chevrotain-Apache-2.0.txt?raw";
import fflate from "../models3d/licences/fflate-MIT.txt?raw";
import jetbrainsMono from "../design/licences/jetbrains-mono-OFL.txt?raw";
import onlineViewer from "../models3d/licences/online-3d-viewer-MIT.txt?raw";
import regexpToAst from "../models3d/licences/regexp-to-ast-MIT.txt?raw";
import three from "../models3d/licences/three-MIT.txt?raw";
import tokens from "../design/tokens.json" with { type: "json" };
import kicanvas from "../vendor/kicanvas/LICENSE.md?raw";
import kicanvasParts from "../vendor/kicanvas/THIRD_PARTY_NOTICES.txt?raw";
import "./about.css";

/** What the app bundles, under which licence, with the licence's text. */
export const BUNDLED = [
  {
    name: tokens.font.family.sans,
    what: "the interface typeface",
    licence: "SIL Open Font License 1.1",
    text: instrumentSans,
  },
  {
    name: tokens.font.family.mono,
    what: "the typeface of every number, id, hash and unit",
    licence: "SIL Open Font License 1.1",
    text: jetbrainsMono,
  },
  {
    name: "Lucide icons, version 0.460",
    what: "the interface icons",
    licence: "ISC License",
    text: lucide,
  },
  {
    name: "Online 3D Viewer's engine, version 0.18.0",
    what: "the 3D views of a run's parts and of the kit",
    licence: "MIT License",
    text: onlineViewer,
  },
  {
    name: "three.js, version 0.176.0",
    what: "what the 3D views draw with",
    licence: "MIT License",
    text: three,
  },
  {
    name: "fflate, version 0.8.2",
    what: "the 3D engine's decompression",
    licence: "MIT License",
    text: fflate,
  },
  {
    name: "Chevrotain, version 9.0.1",
    what: "a parser three.js bundles in its VRML loader, which the 3D engine carries",
    licence: "Apache License 2.0",
    text: chevrotain,
  },
  {
    name: "regexp-to-ast, version 0.5.0",
    what: "a part of Chevrotain",
    licence: "MIT License",
    text: regexpToAst,
  },
  {
    name: "KiCanvas, at commit b031159 with the changes kept beside it",
    what: "the viewer that draws a schematic in the Design files view",
    licence: "MIT License, with the notices of the works it carries",
    text: `${kicanvas}\n${kicanvasParts}`,
  },
] as const;

export default function About() {
  return (
    <div className="pg-about">
      <section className="pg-card pg-about-card" aria-labelledby="about-what">
        <h2 id="about-what" className="pg-about-title">
          The physgate operator
        </h2>
        <p>
          A local view of the runs physgate recorded: what was designed, what the gate checked, what
          the reviewers decided, and the decisions waiting for a person. It reads the records on
          this machine and makes no request to anywhere else.
        </p>
      </section>
      <section className="pg-card pg-about-card" aria-labelledby="about-licences">
        <h2 id="about-licences" className="pg-about-title">
          What this app bundles, and its licences
        </h2>
        {BUNDLED.map((item) => (
          <details key={item.name} className="pg-details pg-about-licence">
            <summary>
              {item.name}, {item.what}: {item.licence}
            </summary>
            <pre className="pg-about-text" tabIndex={0}>
              {item.text}
            </pre>
          </details>
        ))}
      </section>
    </div>
  );
}
