import { describe, expect, it } from "vitest";

import { GLOSSARY } from "../design/components/help/glossary";
import { termForNode, termForQuantity } from "./terms";

describe("a design value's name finds the glossary line that explains it", () => {
  it.each([
    ["gain_margin_lower", "stability-margins"],
    ["phase_margin", "stability-margins"],
    ["gain_crossover_frequency", "crossover"],
    ["delay_margin", "delay-margin"],
    ["duty_peak_cruise", "duty"],
    ["duty_cycle", "duty"],
    ["counts_per_wheel_revolution", "encoder"],
    ["output_data_rate", "imu"],
    ["update_rate", "update-rate"],
    ["stall_current", "stall-current"],
    ["rated_stall_current", "stall-current"],
    ["stall_torque", "stall-current"],
    ["no_load_speed_wheel", "no-load-speed"],
    ["back_emf_constant", "back-emf"],
    ["armature_inductance_bound", "armature-inductance"],
    ["k_tilt_rate", "feedback-gain"],
    ["i2c_wait_bound", "i2c"],
  ] as const)("%s is explained by %s", (name, key) => {
    expect(termForQuantity(name)).toBe(key);
    expect(GLOSSARY[key].group).toBe("For mechanical engineers");
  });

  it("finds no line for a name a mechanical engineer already reads", () => {
    for (const name of ["mass", "length", "thickness", "gear_ratio", "supply_voltage"])
      expect(termForQuantity(name)).toBeNull();
  });

  it("finds the line for a part by its id, and none for a part named plainly", () => {
    expect(termForNode("electrical.bypass_capacitor")).toBe("bypass-capacitor");
    expect(termForNode("sizing.gearmotor")).toBe("gearmotor");
    expect(termForNode("control.controller")).toBe("control-loop");
    expect(termForNode("firmware.balance_program")).toBe("firmware");
    expect(termForNode("mechanical.sensor_bracket")).toBeNull();
  });
});
