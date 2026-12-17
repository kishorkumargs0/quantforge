export function RangeBar({ low, high, last }: { low: string | null; high: string | null; last: string | null }) {
  if (low == null || high == null || last == null) return null;
  const lo = Number(low);
  const hi = Number(high);
  const span = hi - lo;
  if (!(span > 0)) return null;
  const position = Math.min(1, Math.max(0, (Number(last) - lo) / span));
  return (
    <span className="range" role="img" aria-label={`${Math.round(position * 100)}% of today's range`}>
      <span className="range-track" />
      <span className="range-mark" style={{ left: `${position * 100}%` }} />
    </span>
  );
}
