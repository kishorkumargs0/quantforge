import { useEffect, useRef, useState } from "react";

import type { RiskStatus } from "../api";
import { formatMoney, formatRatio, trend } from "../format";

const MARKET_TZ = "America/New_York";
const CONFIRM_MS = 5_000;
const MIN_CONFIRM_MS = 400;
const clock = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const limitPct = new Intl.NumberFormat("en-US", { style: "percent", minimumFractionDigits: 0, maximumFractionDigits: 2 });
const limit = (value: string) => limitPct.format(Number(value));

interface RiskPanelProps {
  status: RiskStatus | null;
  error: string | null;
  symbol: string | null;
  onEmergencyStop: (active: boolean) => void;
  pending?: boolean;
  online?: boolean;
}

export function RiskPanel({ status, error, symbol, onEmergencyStop, pending = false, online = true }: RiskPanelProps) {
  if (!status) {
    return (
      <section className="risk-panel" aria-label="Account and risk">
        <p className="risk-message">{error ?? "Loading the account and risk limits."}</p>
      </section>
    );
  }

  const { account, limits } = status;
  const lossUsed = account ? Math.max(0, -Number(account.day_change_pct)) : 0;
  const buy = symbol ? status.max_buy[symbol] : undefined;
  const blocks = status.buy_blocks.filter((b) => b.reason !== "emergency_stop");
  const blocked = status.buy_blocks.length > 0;

  return (
    <section className={status.emergency_stop.active ? "risk-panel stopped" : "risk-panel"} aria-label="Account and risk">
      <div className="risk-head">
        <h2>Account</h2>
        <StopButton active={status.emergency_stop.active} pending={pending} onConfirm={onEmergencyStop} />
      </div>

      {!online && (
        <p className="risk-message error">
          The server is offline. These numbers are from {account ? `${clock.format(new Date(account.updated_at))} ET` : "before it went down"}.
        </p>
      )}

      {status.emergency_stop.active && (
        <p className="risk-alert" role="alert">
          Emergency stop is on{status.emergency_stop.since ? ` since ${clock.format(new Date(status.emergency_stop.since))} ET` : ""}. No new orders
          go out.
        </p>
      )}
      {(error || status.account_error) && <p className="risk-message error">{error ?? status.account_error}</p>}

      {account ? (
        <>
          <dl className="risk-stats">
            <div>
              <dt>Equity</dt>
              <dd>{formatMoney(account.equity)}</dd>
            </div>
            <div>
              <dt>Cash</dt>
              <dd>{formatMoney(account.cash)}</dd>
            </div>
            <div>
              <dt>Today</dt>
              <dd className={trend(account.day_change)}>
                {formatMoney(account.day_change)} ({formatRatio(account.day_change_pct)})
              </dd>
            </div>
          </dl>
          <div className="meters">
            <Meter label="Invested" used={Number(account.exposure_pct)} limit={Number(limits.max_exposure_pct)} detail={`${formatRatio(account.exposure_pct, false)} of ${limit(limits.max_exposure_pct)}`} />
            <Meter label="Daily loss" used={lossUsed} limit={Number(limits.daily_loss_pct)} detail={`${(lossUsed * 100).toFixed(2)}% of ${limit(limits.daily_loss_pct)} stop`} />
            <Meter label="Stocks held" used={account.positions} limit={limits.max_positions} detail={`${account.positions} of ${limits.max_positions}`} />
          </div>
        </>
      ) : (
        !status.account_error && <p className="risk-message">Loading the account from Alpaca.</p>
      )}

      {blocked ? (
        blocks.length > 0 && (
          <ul className="risk-blocks">
            {blocks.map((b) => (
              <li key={b.reason}>{b.message}</li>
            ))}
          </ul>
        )
      ) : (
        symbol && (
          <p className="risk-message">
            {buy
              ? `Largest buy the risk limits allow for ${symbol} right now: ${buy.shares} ${buy.shares === 1 ? "share" : "shares"} (${formatMoney(buy.value)}).`
              : `No fresh price for ${symbol}, so the robot won't trade it right now.`}
          </p>
        )
      )}

      <p className="risk-limits">
        Limits: {formatMoney(limits.max_order_value)} per order, {limit(limits.max_position_pct)} of equity per stock, {limit(limits.max_exposure_pct)}{" "}
        invested at most, {limit(limits.daily_loss_pct)} daily loss stop, {limits.max_positions}{" "}
        stocks at once. The robot never borrows.
      </p>
    </section>
  );
}

function Meter({ label, used, limit, detail }: { label: string; used: number; limit: number; detail: string }) {
  const known = Number.isFinite(used) && Number.isFinite(limit) && limit > 0;
  const share = known ? Math.min(Math.max(used / limit, 0), 1) : 0;
  const level = !known ? "unknown" : share >= 1 ? "full" : share >= 0.8 ? "near" : "ok";
  const text = known ? detail : "unknown";
  return (
    <div className="meter">
      <div className="meter-label">
        <span>{label}</span>
        <span>{text}</span>
      </div>
      <div
        className={`meter-track ${level}`}
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(share * 100)}
        aria-valuetext={text}
      >
        <span style={{ width: `${share * 100}%` }} />
      </div>
    </div>
  );
}

function StopButton({ active, pending, onConfirm }: { active: boolean; pending: boolean; onConfirm: (active: boolean) => void }) {
  const [armed, setArmed] = useState(false);
  const armedAt = useRef(0);

  useEffect(() => {
    if (!armed) return;
    const timer = setTimeout(() => setArmed(false), CONFIRM_MS);
    return () => clearTimeout(timer);
  }, [armed]);

  useEffect(() => setArmed(false), [active]);

  const label = pending
    ? "Sending"
    : active
      ? armed
        ? "Confirm: resume trading"
        : "Turn off emergency stop"
      : armed
        ? "Confirm emergency stop"
        : "Emergency stop";
  return (
    <button
      type="button"
      className={active ? "stop-button resume" : "stop-button"}
      aria-pressed={active}
      disabled={pending}
      onClick={(e) => {
        if (!armed) {
          armedAt.current = performance.now();
          return setArmed(true);
        }
        if (e.detail > 1 || performance.now() - armedAt.current < MIN_CONFIRM_MS) return;
        setArmed(false);
        onConfirm(!active);
      }}
    >
      {label}
    </button>
  );
}
