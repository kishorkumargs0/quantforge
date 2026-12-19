import type { StrategyInfo } from "../api";

interface StrategyPickerProps {
  strategies: StrategyInfo[];
  value: string | null;
  onChange: (name: string | null) => void;
}

export function StrategyPicker({ strategies, value, onChange }: StrategyPickerProps) {
  if (strategies.length === 0) return null;
  const chosen = strategies.find((s) => s.name === value);
  return (
    <label className="strategy-picker">
      <span>Signals</span>
      <select value={value ?? ""} title={chosen?.description} onChange={(e) => onChange(e.target.value || null)}>
        <option value="">Off</option>
        {strategies.map((s) => (
          <option key={s.name} value={s.name}>
            {s.title}
          </option>
        ))}
      </select>
    </label>
  );
}
