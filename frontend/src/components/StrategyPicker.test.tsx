import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StrategyPicker } from "./StrategyPicker";

const strategies = [
  { name: "sma_cross", title: "MA crossover", description: "Buys on a golden cross.", params: {} },
  { name: "zscore", title: "Mean reversion", description: "Buys a sharp dip.", params: {} },
];

describe("StrategyPicker", () => {
  afterEach(cleanup);

  it("offers every strategy plus off and reports the choice", () => {
    const onChange = vi.fn();
    render(<StrategyPicker strategies={strategies} value={null} onChange={onChange} />);

    const select = screen.getByLabelText("Signals") as HTMLSelectElement;
    expect([...select.options].map((o) => o.text)).toEqual(["Off", "MA crossover", "Mean reversion"]);

    fireEvent.change(select, { target: { value: "zscore" } });
    expect(onChange).toHaveBeenLastCalledWith("zscore");

    fireEvent.change(select, { target: { value: "" } });
    expect(onChange).toHaveBeenLastCalledWith(null);
  });

  it("describes the chosen strategy on hover", () => {
    render(<StrategyPicker strategies={strategies} value="zscore" onChange={() => {}} />);
    expect(screen.getByLabelText("Signals").getAttribute("title")).toBe("Buys a sharp dip.");
  });
});
