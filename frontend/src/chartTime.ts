import { TickMarkType, type Time } from "lightweight-charts";

const MARKET_TZ = "America/New_York";

const clock = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, hour: "numeric", minute: "2-digit" });
const day = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, month: "short", day: "numeric" });
const month = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, month: "short" });
const year = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, year: "numeric" });
const intradayLabel = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const dailyLabel = new Intl.DateTimeFormat("en-US", { timeZone: MARKET_TZ, weekday: "short", month: "short", day: "numeric", year: "numeric" });

export function tickLabel(time: Time, type: TickMarkType): string {
  const at = (time as number) * 1000;
  switch (type) {
    case TickMarkType.Year:
      return year.format(at);
    case TickMarkType.Month:
      return month.format(at);
    case TickMarkType.DayOfMonth:
      return day.format(at);
    default:
      return clock.format(at);
  }
}

export function timeLabel(timeframe: string | undefined): (time: Time) => string {
  const label = timeframe === "1Day" ? dailyLabel : intradayLabel;
  return (time: Time) => label.format((time as number) * 1000);
}
