/**
 * The parts a 3D view lists, in plain words: one small table of the names the kit's and a run's
 * STEP files give, and a rule for any other name. A STEP file's product names are a CAD tool's
 * (``bal01a01`` is Pololu's code for the Balboa's control board); the screen shows the words.
 */

/** A part's name in the file, and its words: one, and more than one. */
export const PART_WORDS: Readonly<Record<string, readonly [string, string]>> = {
  chassis: ["Chassis", "Chassis"],
  "battery-cover": ["Battery cover", "Battery covers"],
  wheel_black: ["Wheel", "Wheels"],
  bal01a01: ["Control board", "Control boards"],
  sensor_bracket: ["Sensor bracket", "Sensor brackets"],
};

/** A name the table does not hold, as words: separators as spaces, the first letter capital. */
function worded(name: string): string {
  const spaced = name.replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
  return spaced === "" ? name : spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

/** The words for ``name`` placed ``instances`` times: "Wheels (2)", "Chassis", "Sensor bracket". */
export function partWords(name: string, instances = 1): string {
  const known = PART_WORDS[name];
  if (instances <= 1) return known?.[0] ?? worded(name);
  return `${known?.[1] ?? worded(name)} (${String(instances)})`;
}
